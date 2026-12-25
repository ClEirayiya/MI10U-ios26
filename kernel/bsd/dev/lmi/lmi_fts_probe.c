/*
 * Xiaomi Mi 10 Ultra (cas) ST FTS521 touch driver for XNU 26 (12377).
 *
 * Ported from the Mi 10 (umi) iOS 16.5 bring-up that the user validated on
 * this exact cas hardware (cas-ios165-src, xnu-8796.121.2/bsd/dev/umi_touch.c
 * 16913 B, and the golden source package): GPIO bit-bang I2C on the TLMM
 * south block, ST FTS521/FTS3639 firmware protocol with event classes in the
 * high nibble of event[0], 12-bit packed coordinates, FIFO command 0x86 and
 * chip id 0x3639.
 *
 * ios26 host-side glue:
 *   - hk_touch_post  -> annibale_touch_post (ANNIBALE_TOUCH_* = 0/1/2,
 *     HK_TOUCH_* = 1/2/3; mapped explicitly, never passed by value)
 *   - hk_tl          -> annibale_tl
 *   - umi_rpmh_vreg_enable("ldoc1", 1800) -> fts_supply_vote() (same RPMh
 *     ACTIVE TCS write, this file's existing implementation)
 *   - umi_touch_boost_enable() is NOT called: cas has no PM8150B GPIO5 boost
 *     rail; its AVDD is the GPIO 69 fixed rail (touch_vddio_vreg) and its
 *     VDD is pm8150a_l1 (rpmh-regulator-ldoc1, 1.8 V), both verified in the
 *     cas device tree.
 *   - gate: lmi_touch=1 boot arg + lmi_fts_handoff_matches() (cas framebuffer)
 *   - diagnostic mode when loader_stub_slot[2] == LMI_FTS_CHECKPOINT:
 *     no touch events are posted, the loop runs ~180 ticks and ends with
 *     loader_checkpoint(LMI_FTS_CHECKPOINT).
 */
#include <kern/clock.h>
#include <kern/sched_prim.h>
#include <kern/thread.h>
#include <mach/mach_types.h>
#include <machine/machine_routines.h>
#include <pexpert/pexpert.h>
#include <sys/annibale_input.h>
#include <sys/types.h>

extern void annibale_tl(const char *, ...) __printflike(1, 2);
extern void loader_checkpoint(uint64_t);
extern uint64_t loader_stub_slot[4];
extern kern_return_t thread_terminate(thread_t);
extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern vm_offset_t ml_io_map_wcomb(vm_offset_t, vm_size_t);

#define LMI_FTS_CHECKPOINT 61u

/*
 * TLMM south block GPIO bit-bang (umi-validated on this panel):
 *   SDA=36, SCL=37, RESET=38, IRQ=39, POWER(AVDD)=69.
 * CFG(n) = base + n*0x1000, IO(n) = CFG(n)+4.
 */
#define LMI_TLMM_SOUTH 0x0f500000UL
#define LMI_TLMM_SIZE 0x80000UL
#define LMI_GPIO_CFG_OFF(n) ((n) * 0x1000UL)
#define LMI_GPIO_IO_OFF(n) (LMI_GPIO_CFG_OFF(n) + 4UL)

#define LMI_GPIO_SDA 36
#define LMI_GPIO_SCL 37
#define LMI_GPIO_RESET 38
#define LMI_GPIO_IRQ 39
#define LMI_GPIO_POWER 69

/*
 * ST FTS521 / FTS3639 protocol constants, validated on the Mi 10 (umi) iOS
 * bring-up (umi_touch.c) and on this cas unit (selftest: Chip Id 0x3639).
 * These are NOT the LineageOS fts.c software event ids (0x03/0x04/0x05):
 * this firmware reports event classes 0x13/0x23/0x33 with the touch id in
 * the high nibble of event[1] and 12-bit packed coordinates.
 */
#define LMI_FTS_I2C_ADDR 0x49u
#define LMI_FTS_FIFO_EVENT_SIZE 8u
#define LMI_FTS_MAX_BATCH 31u
#define LMI_FTS_CMD_FIFO 0x86u
#define LMI_FTS_CMD_CHIP_ID 0xFAu
#define LMI_FTS_CMD_SENSE_ON 0xA0u
#define LMI_FTS_CMD_FEATURES 0xA2u
#define LMI_FTS_DCHIP_ID_0 0x36u
#define LMI_FTS_DCHIP_ID_1 0x39u

/* Event classes (event[0] >> 4); the low nibble is a sub-type. */
#define LMI_FTS_EVT_CONTROL_READY 0x03u
#define LMI_FTS_CLASS_ENTER 1u
#define LMI_FTS_CLASS_MOTION 2u
#define LMI_FTS_CLASS_LEAVE 3u
#define LMI_FTS_CLASS_STATUS 4u

/* Panel geometry: this cas unit reports max out at 1079x2339. */
#define LMI_FTS_PANEL_MAX_X 1079u
#define LMI_FTS_PANEL_MAX_Y 2339u
#define LMI_FTS_TOUCH_ID_MAX 10u

/* RPMh CMD_DB: pm8150a_l1 (the touch vdd 1.8 V rail) is "ldoc1". */
#define LMI_CMD_DB_BASE 0x80860000UL
#define LMI_CMD_DB_SIZE 0x20000UL
#define LMI_RPMH_BASE 0x18220000UL
#define LMI_RPMH_SIZE 0x10000UL
#define LMI_ACTIVE_TCS 0xd00

enum {
	TCS_IRQ_ENABLE = 0x00 / 4,
	TCS_IRQ_STATUS = 0x04 / 4,
	TCS_IRQ_CLEAR = 0x08 / 4,
	TCS_WAIT = 0x10 / 4,
	TCS_CONTROL = 0x14 / 4,
	TCS_STATUS = 0x18 / 4,
	TCS_COMMAND_ENABLE = 0x1c / 4,
	TCS_FIRST_COMMAND = 0x30 / 4,
	TCS_COMMAND_STRIDE = 20 / 4,
	TCS_ENABLE_BIT = 1u << 16,
	TCS_TRIGGER_BIT = 1u << 24,
};

/* ------------------------------------------------------------------ *
 * RPMh ldoc1 (pm8150a_l1, 1.8 V) vote -- unchanged from the GENI build.
 * ------------------------------------------------------------------ */

static uint32_t
fts_supply_address(void)
{
	const uint8_t *db = (const uint8_t *)ml_io_map_wcomb(
	    LMI_CMD_DB_BASE, LMI_CMD_DB_SIZE);
	const uint8_t resource[8] = { 'l', 'd', 'o', 'c', '1' };

	if (db == NULL || memcmp(db + 4, "\xdb\x30\x03\x0c", 4) != 0) {
		return 0;
	}
	for (unsigned i = 0; i < 8; i++) {
		const uint8_t *slave = db + 8 + 16 * i;
		uint16_t id, offset, count;
		memcpy(&id, slave, sizeof(id));
		memcpy(&offset, slave + 2, sizeof(offset));
		memcpy(&count, slave + 6, sizeof(count));
		if (id == 0 || count > 512 ||
		    144u + offset + 24u * count > LMI_CMD_DB_SIZE) {
			continue;
		}
		for (unsigned j = 0; j < count; j++) {
			const uint8_t *entry = db + 144u + offset + 24u * j;
			uint32_t address;
			if (memcmp(entry, resource, sizeof(resource)) == 0) {
				memcpy(&address, entry + 16, sizeof(address));
				return ((address >> 16) & 15u) == 4 ? address : 0;
			}
		}
	}
	return 0;
}

static bool
fts_supply_vote(void)
{
	const uint32_t address = fts_supply_address();
	if (address == 0) {
		annibale_tl("LMI FTS: RPMh ldoc1 resource unavailable\n");
		return false;
	}
	const vm_offset_t rsc = ml_io_map(LMI_RPMH_BASE, LMI_RPMH_SIZE);
	if (rsc == 0) {
		return false;
	}
	volatile uint32_t *tcs = (volatile uint32_t *)(rsc + LMI_ACTIVE_TCS);
	if (tcs[TCS_STATUS] != 1) {
		annibale_tl("LMI FTS: active TCS busy (status=%x)\n", tcs[TCS_STATUS]);
		return false;
	}

	const uint32_t control = tcs[TCS_CONTROL] & ~(TCS_ENABLE_BIT | TCS_TRIGGER_BIT);
	const uint32_t irq = tcs[TCS_IRQ_ENABLE], wait = tcs[TCS_WAIT];
	const uint32_t enable = tcs[TCS_COMMAND_ENABLE];
	const uint32_t demand[] = { 1800, 1, 7 };
	uint32_t saved[3][3];

	tcs[TCS_CONTROL] &= ~TCS_TRIGGER_BIT;
	__asm__ volatile("dsb sy" ::: "memory");
	tcs[TCS_CONTROL] = control;
	tcs[TCS_COMMAND_ENABLE] = 0;
	tcs[TCS_IRQ_CLEAR] = 1;
	for (unsigned i = 0; i < 3; i++) {
		volatile uint32_t *slot = tcs + TCS_FIRST_COMMAND + i * TCS_COMMAND_STRIDE;
		for (unsigned j = 0; j < 3; j++) {
			saved[i][j] = slot[j];
		}
		slot[0] = 0x10108;
		slot[1] = address + 4 * i;
		slot[2] = demand[i];
	}
	tcs[TCS_WAIT] = 7;
	tcs[TCS_COMMAND_ENABLE] = 7;
	tcs[TCS_IRQ_ENABLE] = irq | 1u;
	__asm__ volatile("dsb sy" ::: "memory");
	tcs[TCS_CONTROL] = TCS_ENABLE_BIT;
	__asm__ volatile("dsb sy" ::: "memory");
	tcs[TCS_CONTROL] = TCS_ENABLE_BIT | TCS_TRIGGER_BIT;
	unsigned retry = 0;
	while ((tcs[TCS_IRQ_STATUS] & 1u) == 0 && retry < 2000) {
		delay_for_interval(100, NSEC_PER_USEC);
		retry++;
	}
	if ((tcs[TCS_IRQ_STATUS] & 1u) == 0) {
		annibale_tl("LMI FTS: ldoc1 vote timed out\n");
		return false;
	}

	bool complete = true;
	tcs[TCS_CONTROL] = TCS_ENABLE_BIT;
	__asm__ volatile("dsb sy" ::: "memory");
	tcs[TCS_CONTROL] = 0;
	tcs[TCS_COMMAND_ENABLE] = 0;
	tcs[TCS_WAIT] = 0;
	tcs[TCS_IRQ_CLEAR] = 1;
	for (unsigned i = 0; i < 3; i++) {
		volatile uint32_t *slot = tcs + TCS_FIRST_COMMAND + i * TCS_COMMAND_STRIDE;
		complete &= (slot[3] & 0x10100u) == 0x10100u;
		for (unsigned j = 0; j < 3; j++) {
			slot[j] = saved[i][j];
		}
	}
	tcs[TCS_WAIT] = wait;
	tcs[TCS_COMMAND_ENABLE] = enable;
	tcs[TCS_IRQ_ENABLE] = irq;
	tcs[TCS_CONTROL] = control;
	__asm__ volatile("dsb sy" ::: "memory");
	return complete;
}

/* ------------------------------------------------------------------ *
 * Boot gate (unchanged interface: the kernel patch calls these).
 * ------------------------------------------------------------------ */

bool
lmi_fts_handoff_matches(void)
{
	/* cas is 1080x2340; the K30 Pro FT3518 probe matches 1080x2400. */
	return PE_state.video.v_baseAddr == 0x9c000000ULL &&
	       PE_state.video.v_width == 1080 && PE_state.video.v_height == 2340 &&
	       PE_state.video.v_rowBytes == 4320 && PE_state.video.v_depth == 32;
}

/* ------------------------------------------------------------------ *
 * TLMM GPIO control (bit-bang transport, umi_touch.c logic).
 * ------------------------------------------------------------------ */

static volatile uint32_t *g_gpio; /* ml_io_map(LMI_TLMM_SOUTH, LMI_TLMM_SIZE) */

static inline volatile uint32_t *
gpio_cfg(unsigned pin)
{
	return g_gpio + (LMI_GPIO_CFG_OFF(pin) / sizeof(uint32_t));
}

static inline volatile uint32_t *
gpio_io(unsigned pin)
{
	return g_gpio + (LMI_GPIO_IO_OFF(pin) / sizeof(uint32_t));
}

static void
touch_gpio(unsigned pin, unsigned mux, unsigned pull, unsigned drive,
    bool output, bool high)
{
	volatile uint32_t *cfg = gpio_cfg(pin);
	volatile uint32_t *io = gpio_io(pin);
	const uint32_t old = *cfg;
	uint32_t c = (mux << 2) | (pull & 3u) | ((drive & 3u) << 6) |
	    (output ? 0x200u : 0u);
	if (old & (1u << 11)) {
		c |= (1u << 11) | (1u << 12); /* egpio present -> enable */
	}
	if (output) {
		/* Latch the output value before switching the pin to output. */
		*io = high ? 2u : 0u;
		__asm__ volatile("dsb sy" ::: "memory");
	}
	*cfg = c;
	__asm__ volatile("dsb sy" ::: "memory");
}

static inline void
i2c_delay(void)
{
	delay(5); /* ~100 kHz bit-bang */
}

static inline void
scl_high(void)
{
	touch_gpio(LMI_GPIO_SCL, 0, 3, 3, true, true);
}

static inline void
scl_low(void)
{
	touch_gpio(LMI_GPIO_SCL, 0, 3, 3, true, false);
}

static inline void
sda_release(void)
{
	touch_gpio(LMI_GPIO_SDA, 0, 3, 3, false, false); /* input, pull-up */
}

static inline void
sda_pull_low(void)
{
	touch_gpio(LMI_GPIO_SDA, 0, 3, 3, true, false); /* output low */
}

static inline bool
sda_read(void)
{
	return (*gpio_io(LMI_GPIO_SDA) & 1u) != 0;
}

static bool
i2c_start(void)
{
	sda_release();
	scl_high();
	i2c_delay();
	sda_pull_low(); /* SDA low while SCL high = START */
	i2c_delay();
	scl_low();
	i2c_delay();
	return true;
}

static void
i2c_stop(void)
{
	sda_pull_low();
	scl_high();
	i2c_delay();
	sda_release(); /* SDA rises while SCL high = STOP */
	i2c_delay();
}

static bool
i2c_write_byte(uint8_t byte)
{
	for (unsigned bit = 0; bit < 8; bit++) {
		if (byte & 0x80u) {
			sda_release();
		} else {
			sda_pull_low();
		}
		byte <<= 1;
		i2c_delay();
		scl_high();
		/* Clock stretching: the slave may hold SCL low; wait for it. */
		unsigned spins = 0;
		while (((*gpio_io(LMI_GPIO_SCL) & 1u) == 0) && spins < 1000) {
			spins++;
			i2c_delay();
		}
		i2c_delay();
		scl_low();
		i2c_delay();
	}
	/* ACK bit: release SDA, clock it, read. */
	sda_release();
	i2c_delay();
	scl_high();
	i2c_delay();
	const bool ack = !sda_read();
	scl_low();
	i2c_delay();
	return ack;
}

static uint8_t
i2c_read_byte(bool ack)
{
	uint8_t byte = 0;
	sda_release();
	for (unsigned bit = 0; bit < 8; bit++) {
		scl_high();
		i2c_delay();
		byte = (uint8_t)((byte << 1) | (sda_read() ? 1u : 0u));
		scl_low();
		i2c_delay();
	}
	if (ack) {
		sda_pull_low();
	} else {
		sda_release();
	}
	i2c_delay();
	scl_high();
	i2c_delay();
	scl_low();
	i2c_delay();
	sda_release();
	return byte;
}

static bool
fts_xfer(const uint8_t *tx, unsigned ntx, uint8_t *rx, unsigned nrx)
{
	i2c_start();
	if (!i2c_write_byte((uint8_t)((LMI_FTS_I2C_ADDR << 1) | 0u))) {
		i2c_stop();
		return false;
	}
	for (unsigned i = 0; i < ntx; i++) {
		if (!i2c_write_byte(tx[i])) {
			i2c_stop();
			return false;
		}
	}
	if (nrx > 0) {
		if (!i2c_write_byte((uint8_t)((LMI_FTS_I2C_ADDR << 1) | 1u))) {
			i2c_stop();
			return false;
		}
		for (unsigned i = 0; i < nrx; i++) {
			rx[i] = i2c_read_byte(i + 1 < nrx);
		}
	}
	i2c_stop();
	return true;
}

/* ------------------------------------------------------------------ *
 * ST FTS521 controller bring-up (umi_fts_initialize sequence).
 * ------------------------------------------------------------------ */

static void
fts_drain(void)
{
	uint8_t event[LMI_FTS_FIFO_EVENT_SIZE];
	unsigned guard = 0;
	while (guard++ < 32) {
		if (!fts_xfer((const uint8_t[]){ LMI_FTS_CMD_FIFO }, 1, event,
		    LMI_FTS_FIFO_EVENT_SIZE)) {
			break;
		}
		const unsigned count = event[7] & 0x1fu;
		if (event[0] == 0 && count == 0) {
			break;
		}
		if (count > 0) {
			uint8_t batch[LMI_FTS_MAX_BATCH * LMI_FTS_FIFO_EVENT_SIZE];
			unsigned n = count > LMI_FTS_MAX_BATCH ? LMI_FTS_MAX_BATCH : count;
			if (!fts_xfer((const uint8_t[]){ LMI_FTS_CMD_FIFO }, 1, batch,
			    n * LMI_FTS_FIFO_EVENT_SIZE)) {
				break;
			}
		}
	}
}

static bool
fts_wait_ready(void)
{
	uint8_t event[LMI_FTS_FIFO_EVENT_SIZE];
	for (unsigned i = 0; i < 60; i++) {
		if (fts_xfer((const uint8_t[]){ LMI_FTS_CMD_FIFO }, 1, event,
		    LMI_FTS_FIFO_EVENT_SIZE) && event[0] == LMI_FTS_EVT_CONTROL_READY) {
			return true;
		}
		delay_for_interval(2, NSEC_PER_MSEC);
	}
	return false;
}

static bool
fts_probe_chip_id(uint8_t *id0, uint8_t *id1)
{
	const uint8_t cmd[5] = { LMI_FTS_CMD_CHIP_ID, 0x20, 0x00, 0x00, 0x00 };
	uint8_t buf[4];
	if (!fts_xfer(cmd, sizeof(cmd), buf, sizeof(buf))) {
		return false;
	}
	*id0 = buf[0];
	*id1 = buf[1];
	return true;
}

static bool
fts_sense_on(uint8_t scan)
{
	const uint8_t cmd[3] = { LMI_FTS_CMD_SENSE_ON, 0x00, scan };
	return fts_xfer(cmd, sizeof(cmd), NULL, 0);
}

static bool
fts_features(uint8_t feature, uint8_t value)
{
	const uint8_t cmd[3] = { LMI_FTS_CMD_FEATURES, feature, value };
	return fts_xfer(cmd, sizeof(cmd), NULL, 0);
}

static bool
fts_gestures(void)
{
	const uint8_t cmd[6] = { LMI_FTS_CMD_FEATURES, 0x03, 0x00, 0x00, 0x00, 0x03 };
	return fts_xfer(cmd, sizeof(cmd), NULL, 0);
}

/* ------------------------------------------------------------------ *
 * Event handling (umi-validated decode + annibale posting).
 * ------------------------------------------------------------------ */

struct fts_state {
	uint32_t active;
	uint32_t x[LMI_FTS_TOUCH_ID_MAX];
	uint32_t y[LMI_FTS_TOUCH_ID_MAX];
	unsigned trace;
};

static void
fts_report_contact(struct fts_state *st, unsigned id, int type, bool diagnostic)
{
	if (st->trace < 40) {
		annibale_tl("LMI FTS touch: type=%d finger=%u x=%u y=%u\n",
		    type, id, st->x[id], st->y[id]);
		st->trace++;
	}
	if (!diagnostic) {
		annibale_touch_post(type, id, st->x[id], st->y[id]);
	}
}

static void
fts_handle_event(struct fts_state *st, const uint8_t *e, bool diagnostic)
{
	const unsigned cls = e[0] >> 4;
	const unsigned id = (e[1] >> 4) & 0x0fu;
	if (id >= LMI_FTS_TOUCH_ID_MAX) {
		return;
	}
	if (cls == LMI_FTS_CLASS_LEAVE) {
		if ((st->active & (1u << id)) != 0) {
			st->active &= ~(1u << id);
			fts_report_contact(st, id, ANNIBALE_TOUCH_UP, diagnostic);
		}
		return;
	}
	if (cls != LMI_FTS_CLASS_ENTER && cls != LMI_FTS_CLASS_MOTION) {
		return; /* status and unknown classes: ignore */
	}
	unsigned raw_x = ((unsigned)(e[3] & 0x0fu) << 8) | e[2];
	unsigned raw_y = ((unsigned)e[4] << 4) | (e[3] >> 4);
	if (raw_x > LMI_FTS_PANEL_MAX_X) {
		raw_x = LMI_FTS_PANEL_MAX_X;
	}
	if (raw_y > LMI_FTS_PANEL_MAX_Y) {
		raw_y = LMI_FTS_PANEL_MAX_Y;
	}
	st->x[id] = (uint32_t)((uint64_t)raw_x * 65535u / LMI_FTS_PANEL_MAX_X);
	st->y[id] = (uint32_t)((uint64_t)raw_y * 65535u / LMI_FTS_PANEL_MAX_Y);
	const bool was = (st->active & (1u << id)) != 0;
	if (!was || cls == LMI_FTS_CLASS_MOTION) {
		st->active |= 1u << id;
		fts_report_contact(st, id,
		    was ? ANNIBALE_TOUCH_MOVE : ANNIBALE_TOUCH_DOWN, diagnostic);
	}
}

static unsigned
fts_poll(struct fts_state *st, bool diagnostic)
{
	uint8_t event[LMI_FTS_FIFO_EVENT_SIZE];
	if (!fts_xfer((const uint8_t[]){ LMI_FTS_CMD_FIFO }, 1, event,
	    LMI_FTS_FIFO_EVENT_SIZE)) {
		return 0;
	}
	const unsigned count = event[7] & 0x1fu;
	if (count == 0) {
		fts_handle_event(st, event, diagnostic);
		return 1;
	}
	uint8_t batch[LMI_FTS_MAX_BATCH * LMI_FTS_FIFO_EVENT_SIZE];
	unsigned n = count > LMI_FTS_MAX_BATCH ? LMI_FTS_MAX_BATCH : count;
	if (!fts_xfer((const uint8_t[]){ LMI_FTS_CMD_FIFO }, 1, batch,
	    n * LMI_FTS_FIFO_EVENT_SIZE)) {
		return 0;
	}
	/* The first probe read also holds an event; process it too. */
	fts_handle_event(st, event, diagnostic);
	for (unsigned i = 0; i < n; i++) {
		fts_handle_event(st, batch + i * LMI_FTS_FIFO_EVENT_SIZE, diagnostic);
	}
	return n + 1;
}

/* ------------------------------------------------------------------ *
 * Probe thread.
 * ------------------------------------------------------------------ */

static uint64_t g_fts_sleep_chan;

static void
touch_wait_us(unsigned us)
{
	uint64_t deadline;
	clock_interval_to_deadline(us, 1000, &deadline);
	assert_wait_deadline(&g_fts_sleep_chan, THREAD_UNINT, deadline);
	thread_block(THREAD_CONTINUE_NULL);
}

static void
lmi_fts_probe_thread(__unused void *context, __unused wait_result_t result)
{
	const bool diagnostic = loader_stub_slot[2] == LMI_FTS_CHECKPOINT;
	uint32_t scan = 1, poll_us = 2000;
	uint8_t id0 = 0, id1 = 0;
	bool id_ok = false, ready_ok = false;
	bool supply_ok = false;
	uint32_t reset_cfg = 0, reset_io = 0, power_cfg = 0, power_io = 0;

	if (!PE_parse_boot_argn("umifts_scan", &scan, sizeof(scan))) {
		scan = 1;
	}
	if (scan > 0xff) {
		scan = 1;
	}
	if (!PE_parse_boot_argn("touch_poll_us", &poll_us, sizeof(poll_us))) {
		poll_us = 2000;
	}
	if (poll_us < 250 || poll_us > 50000) {
		poll_us = 2000;
	}

	g_gpio = (volatile uint32_t *)ml_io_map(LMI_TLMM_SOUTH, LMI_TLMM_SIZE);
	if (g_gpio == NULL) {
		annibale_tl("LMI FTS: cannot map TLMM\n");
		goto done;
	}

	/* Power sequence (umi_fts_run order, boost omitted for cas):
	 * IRQ input -> RESET low -> VDD vote -> 15 ms -> AVDD high ->
	 * 10 ms -> RESET high -> 100 ms -> bus idle -> initialize. */
	reset_cfg = *gpio_cfg(LMI_GPIO_RESET);
	reset_io = *gpio_io(LMI_GPIO_RESET) & 2u;
	power_cfg = *gpio_cfg(LMI_GPIO_POWER);
	power_io = *gpio_io(LMI_GPIO_POWER) & 2u;

	touch_gpio(LMI_GPIO_IRQ, 0, 3, 3, false, false);
	touch_gpio(LMI_GPIO_RESET, 0, 3, 3, true, false);
	supply_ok = fts_supply_vote();
	annibale_tl("LMI FTS: ldoc1 vote confirmed=%d\n", supply_ok);
	delay_for_interval(15, NSEC_PER_MSEC);
	touch_gpio(LMI_GPIO_POWER, 0, 0, 0, true, true);
	delay_for_interval(10, NSEC_PER_MSEC);
	touch_gpio(LMI_GPIO_RESET, 0, 3, 3, true, true);
	delay_for_interval(100, NSEC_PER_MSEC);

	/* Bus idle: both lines released, then clock out any stuck SDA. */
	sda_release();
	scl_high();
	i2c_delay();
	unsigned clock_out = 0;
	while (sda_read() == false && clock_out < 9) {
		scl_low();
		i2c_delay();
		scl_high();
		i2c_delay();
		clock_out++;
	}
	i2c_stop();

	fts_drain();
	ready_ok = fts_wait_ready();
	annibale_tl("LMI FTS: controller ready=%d\n", ready_ok);
	id_ok = fts_probe_chip_id(&id0, &id1);
	annibale_tl("LMI FTS: chip id ack=%d id=0x%02x%02x\n", id_ok, id0, id1);
	if (id_ok && id0 == LMI_FTS_DCHIP_ID_0 && id1 == LMI_FTS_DCHIP_ID_1) {
		/* Vendor bring-up sequence (umi_fts_initialize): sense on,
		 * feature restore, sense on again, gesture mask. */
		(void)fts_sense_on((uint8_t)scan);
		(void)fts_features(0x00, 0x00);
		(void)fts_features(0x01, 0x00);
		(void)fts_features(0x02, 0x00);
		(void)fts_sense_on((uint8_t)scan);
		(void)fts_gestures();
		delay_for_interval(100, NSEC_PER_MSEC);
	}

	struct fts_state st = { 0 };
	unsigned long long poll_events = 0, poll_errors = 0, poll_irq = 0;
	const unsigned idle_looks = 10000u / poll_us < 1u ? 1u : 10000u / poll_us;
	const unsigned stats_ticks = 1000000u / poll_us;
	const unsigned diag_ticks = (180u * 8000u) / poll_us; /* ~1.44 s window */
	for (unsigned tick = 0; ; tick++) {
		const bool irq = (*gpio_io(LMI_GPIO_IRQ) & 1u) == 0;
		if (irq) {
			poll_irq++;
		}
		if (irq || (tick % idle_looks) == 0) {
			const unsigned n = fts_poll(&st, diagnostic);
			poll_events += n;
			if (n == 0) {
				poll_errors++;
			}
		}
		if (diagnostic && tick >= diag_ticks) {
			break;
		}
		if (stats_ticks > 0 && (tick % stats_ticks) == 0) {
			annibale_tl("LMI FTS: poll=%llu events=%llu errors=%llu irq=%llu\n",
			    tick / stats_ticks * (unsigned long long)idle_looks,
			    poll_events, poll_errors, poll_irq);
		}
		touch_wait_us(poll_us);
	}

	annibale_tl("LMI FTS probe: id-ack=%d id=0x%02x%02x ready=%d supply=%d\n",
	    id_ok, id0, id1, ready_ok, supply_ok);

done:
	if (g_gpio != NULL) {
		/* Restore the pins we drove. */
		*gpio_io(LMI_GPIO_RESET) = reset_io;
		*gpio_cfg(LMI_GPIO_RESET) = reset_cfg;
		*gpio_io(LMI_GPIO_POWER) = power_io;
		*gpio_cfg(LMI_GPIO_POWER) = power_cfg;
		__asm__ volatile("dsb sy" ::: "memory");
	}
	if (diagnostic) {
		loader_checkpoint(LMI_FTS_CHECKPOINT);
	}
	thread_terminate(current_thread());
}

void
lmi_fts_probe_init(void)
{
	thread_t thread;
	uint32_t enabled = 0;
	const bool diagnostic = loader_stub_slot[2] == LMI_FTS_CHECKPOINT;
	if (!lmi_fts_handoff_matches() ||
	    (!diagnostic && (!PE_parse_boot_argn("lmi_touch", &enabled, sizeof(enabled)) || enabled != 1))) {
		return;
	}
	if (kernel_thread_start(lmi_fts_probe_thread, NULL, &thread) == KERN_SUCCESS) {
		thread_deallocate(thread);
	} else {
		annibale_tl("LMI FTS probe: could not start the probe thread\n");
		if (diagnostic) {
			loader_checkpoint(LMI_FTS_CHECKPOINT);
		}
	}
}
