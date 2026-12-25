/*
 * Xiaomi 10 Ultra (cas) QUPv3 GENI I2C controller driver for XNU 12377.
 *
 * Drives two serial engines in FIFO (programmed I/O) mode so that I2C
 * devices can be probed without a Linux-side GENI stack:
 *   - SE13 (i2c@a94000): ST FTS touch controller (0x49)
 *   - SE15 (i2c@884000): TI bq28z610 battery gauge (0x55)
 * Each SE is clocked from its own GCC_QUPV3_WRAP*_S*_CLK branch, whose
 * RCG we pin to the 19.2 MHz bi_tcxo parent before raising the vote.
 *
 * Register map follows mainline v6.1 (include/linux/soc/qcom/geni-se.h,
 * drivers/soc/qcom/qcom-geni-se.c, drivers/i2c/busses/i2c-qcom-geni.c)
 * cross-checked against LA.UM qcom-geni-se.h for the I2C-only registers.
 *
 * Protocol: I2C_WRITE / I2C_READ opcodes with 8-bit packing, 4 bytes per
 * FIFO word. All transfers are polled; no M_IRQ is wired to the GIC.
 */
#include <kern/clock.h>
#include <kern/thread.h>
#include <mach/mach_types.h>
#include <machine/machine_routines.h>
#include <pexpert/pexpert.h>
#include <string.h>
#include <sys/types.h>

#include "lmi-touch-timing.h"

extern void annibale_tl(const char *, ...) __printflike(1, 2);
extern vm_offset_t ml_io_map(vm_offset_t, vm_size_t);
extern void delay_for_interval(uint64_t, uint64_t);

/* GCC base (0x100000, span 0x1f0000); SE bases come from the descriptors. */
#define LMI_GCC_BASE 0x100000UL
#define LMI_GCC_SIZE 0x1f0000UL
#define LMI_QUP_I2C_SE_SIZE 0x4000UL

/*
 * Per-SE clock wiring (absolute addresses), from gcc-sm8250.c:
 *  - SE13 (touch):   gcc_qupv3_wrap1_s5_clk, enable 0x152008 bit 27,
 *                    halt 0x1185fc, RCG cmd 0x118600.
 *  - SE15 (battery): gcc_qupv3_wrap2_s1_clk, enable 0x1052010 bit 5,
 *                    halt 0x101e13c, RCG cmd 0x101e140.
 */
struct lmi_qup_i2c_desc {
	const char *name;        /* "SE13" / "SE15" for logs */
	vm_offset_t se_base;
	vm_offset_t clk_enable;  /* branch enable register (absolute) */
	uint32_t    clk_enable_bit;
	vm_offset_t clk_halt;    /* branch halt register (absolute) */
	vm_offset_t rcg_cfg;     /* RCG CFG register (absolute) */
	vm_offset_t rcg_cmd;     /* RCG CMD register (absolute) */
	vm_offset_t rcg_status;  /* RCG status register (absolute) */
};

static const struct lmi_qup_i2c_desc lmi_qup_i2c_se13_desc = {
	.name = "SE13",
	.se_base = 0xa94000UL,
	.clk_enable = 0x152008UL,
	.clk_enable_bit = 27u,
	.clk_halt = 0x1185fcUL,
	.rcg_cfg = 0x118604UL,
	.rcg_cmd = 0x118600UL,
	.rcg_status = 0x11861cUL,
};

static const struct lmi_qup_i2c_desc lmi_qup_i2c_se15_desc = {
	.name = "SE15",
	.se_base = 0x884000UL,
	.clk_enable = 0x1052010UL,
	.clk_enable_bit = 5u,
	.clk_halt = 0x101e13cUL,
	.rcg_cfg = 0x101e144UL,
	.rcg_cmd = 0x101e140UL,
	.rcg_status = 0x101e15cUL,
};

/* GENI serial engine registers (offsets into the SE block). */
enum {
	GENI_CGC_CTRL = 0x28 / 4,
	GENI_SER_M_CLK_CFG = 0x48 / 4,
	GENI_FW_REVISION_RO = 0x68 / 4,
	SE_GENI_CLK_SEL = 0x7c / 4,
	SE_GENI_DMA_MODE_EN = 0x258 / 4,
	SE_GENI_TX_PACKING_CFG0 = 0x260 / 4,
	SE_GENI_TX_PACKING_CFG1 = 0x264 / 4,
	SE_I2C_TX_TRANS_LEN = 0x26c / 4,
	SE_I2C_RX_TRANS_LEN = 0x270 / 4,
	SE_I2C_SCL_COUNTERS = 0x278 / 4,
	SE_GENI_RX_PACKING_CFG0 = 0x284 / 4,
	SE_GENI_RX_PACKING_CFG1 = 0x288 / 4,
	SE_GENI_M_CMD0 = 0x600 / 4,
	SE_GENI_M_CMD_CTRL_REG = 0x604 / 4,
	SE_GENI_M_IRQ_STATUS = 0x610 / 4,
	SE_GENI_M_IRQ_EN = 0x614 / 4,
	SE_GENI_M_IRQ_CLEAR = 0x618 / 4,
	SE_GENI_S_CMD0 = 0x630 / 4,
	SE_GENI_S_IRQ_STATUS = 0x640 / 4,
	SE_GENI_S_IRQ_EN = 0x644 / 4,
	SE_GENI_S_IRQ_CLEAR = 0x648 / 4,
	SE_GENI_TX_FIFO = 0x700 / 4,
	SE_GENI_RX_FIFO = 0x780 / 4,
	SE_GENI_TX_FIFO_STATUS = 0x800 / 4,
	SE_GENI_RX_FIFO_STATUS = 0x804 / 4,
	SE_GENI_TX_WATERMARK = 0x80c / 4,
	SE_GENI_RX_WATERMARK = 0x810 / 4,
	SE_GENI_RX_RFR_WATERMARK = 0x814 / 4,
	SE_GENI_IOS = 0x908 / 4,
	SE_IRQ_EN = 0xe1c / 4,
	SE_HW_PARAM_0 = 0xe24 / 4,
	SE_DMA_GENERAL_CFG = 0xe30 / 4,
	SE_DMA_TX_IRQ_CLR = 0xc44 / 4,
	SE_DMA_RX_IRQ_CLR = 0xd44 / 4,
};

/* GENI_CGC_CTRL bits (LA.UM). */
#define GENI_CGC_CTRL_PROTO_CGC_EN (1u << 0)
#define GENI_CGC_CTRL_TX_CLK_CGC_ON (1u << 1)
#define GENI_CGC_CTRL_RX_CLK_CGC_ON (1u << 2)
#define GENI_CGC_CTRL_S_CLK_CGC_ON (1u << 3)
#define GENI_CGC_CTRL_M_CLK_CGC_ON (1u << 4)
#define GENI_CGC_CTRL_DEFAULT_CGC_EN (GENI_CGC_CTRL_PROTO_CGC_EN | \
    GENI_CGC_CTRL_TX_CLK_CGC_ON | GENI_CGC_CTRL_RX_CLK_CGC_ON | \
    GENI_CGC_CTRL_S_CLK_CGC_ON | GENI_CGC_CTRL_M_CLK_CGC_ON)

/* M_CMD0 fields. */
#define M_OPCODE_SHIFT 27
#define M_SLV_ADDR_SHIFT 9
#define M_STOP_STRETCH (1u << 2)

/* I2C opcodes. */
#define I2C_WRITE 0x1u
#define I2C_READ 0x2u

/* M_IRQ_STATUS / M_IRQ_EN bits. */
#define M_CMD_DONE_EN (1u << 0)
#define M_CMD_OVERRUN_EN (1u << 1)
#define M_ILLEGAL_CMD_EN (1u << 2)
#define M_CMD_FAILURE_EN (1u << 3)
#define M_CMD_CANCEL_EN (1u << 4)
#define M_CMD_ABORT_EN (1u << 5)
#define M_GP_IRQ_1 (1u << 10) /* NACK */
#define M_GP_IRQ_3 (1u << 12) /* BUS_PROTO */
#define M_GP_IRQ_4 (1u << 13) /* ARB_LOST */
#define M_RX_FIFO_WATERMARK_EN (1u << 26)
#define M_RX_FIFO_LAST_EN (1u << 27)
#define M_TX_FIFO_WATERMARK_EN (1u << 30)

#define M_COMMON_GENI_M_IRQ_EN (M_CMD_DONE_EN | M_ILLEGAL_CMD_EN | \
    M_CMD_OVERRUN_EN | M_CMD_FAILURE_EN | M_CMD_CANCEL_EN | M_CMD_ABORT_EN)

#define S_CMD_DONE_EN (1u << 0)

/* SE_IRQ_EN bits. */
#define M_IRQ_EN (1u << 0)
#define S_IRQ_EN (1u << 1)

/* SE_DMA_GENERAL_CFG bits. */
#define DMA_AHB_SLV_CFG_ON (1u << 0)
#define DMA_TX_CLK_CGC_ON (1u << 1)
#define DMA_RX_CLK_CGC_ON (1u << 2)

/* M_CMD_CTRL_REG. */
#define M_GENI_CMD_ABORT (1u << 1)

/* RX FIFO status bits. */
#define RX_LAST_BYTE_VALID_MSK (7u << 28)
#define RX_FIFO_WC_MSK (0x1ffffffu)

/* FIFO depth/width in SE_HW_PARAM_0. */
#define TX_FIFO_DEPTH_MSK (0x3fu << 16)
#define RX_FIFO_DEPTH_MSK (0x3fu << 16)

/* FW revision. */
#define FW_REV_PROTOCOL_MSK (0xffu << 8)
#define FW_REV_PROTOCOL_I2C (3u)

/* SCL timing for a 19.2 MHz serial engine clock (mainline map). */
#define LMI_QUP_I2C_CLK_DIV 2u
#define LMI_QUP_I2C_T_HIGH 5u
#define LMI_QUP_I2C_T_LOW 12u
#define LMI_QUP_I2C_T_CYCLE 24u

/* One FIFO word holds four bytes with 8-bit packing. */
#define LMI_QUP_I2C_FIFO_WORD 4u

#define LMI_QUP_I2C_POLL_NS 2000UL /* 2 us per poll */
#define LMI_QUP_I2C_TIMEOUT_MS 50UL

#define LMI_QUP_I2C_TRACE 0

struct lmi_qup_i2c {
	volatile uint32_t *se;
	volatile uint32_t *gcc;
	uint32_t tx_depth; /* FIFO words, from SE_HW_PARAM_0 */
	bool ready;
	const struct lmi_qup_i2c_desc *desc;
};

static struct lmi_qup_i2c g_qup_i2c;      /* SE13, touch */
static struct lmi_qup_i2c g_qup_i2c_se15; /* SE15, battery gauge */

static inline uint32_t
qup_read(const struct lmi_qup_i2c *bus, unsigned index)
{
	return bus->se[index];
}

static inline void
qup_write(const struct lmi_qup_i2c *bus, unsigned index, uint32_t value)
{
	bus->se[index] = value;
	__asm__ volatile("dsb sy" ::: "memory");
}

static inline void
qup_set(const struct lmi_qup_i2c *bus, unsigned index, uint32_t mask)
{
	qup_write(bus, index, qup_read(bus, index) | mask);
}

static inline void
qup_clear(const struct lmi_qup_i2c *bus, unsigned index, uint32_t mask)
{
	qup_write(bus, index, qup_read(bus, index) & ~mask);
}

static void
qup_irq_clear(const struct lmi_qup_i2c *bus)
{
	qup_write(bus, SE_IRQ_EN, 0);
	qup_write(bus, SE_GENI_M_IRQ_CLEAR, 0xffffffffu);
	qup_write(bus, SE_GENI_S_IRQ_CLEAR, 0xffffffffu);
	qup_write(bus, SE_DMA_TX_IRQ_CLR, 0xffffffffu);
	qup_write(bus, SE_DMA_RX_IRQ_CLR, 0xffffffffu);
}

static bool
qup_clock_on(struct lmi_qup_i2c *bus)
{
	const struct lmi_qup_i2c_desc *d = bus->desc;

	/* Pin the RCG to bi_tcxo (parent 0) at div 1 = 19.2 MHz. */
	bus->gcc[(d->rcg_cfg - LMI_GCC_BASE) / 4] = 0;
	__asm__ volatile("dsb sy" ::: "memory");
	bus->gcc[(d->rcg_cmd - LMI_GCC_BASE) / 4] = 1u;
	__asm__ volatile("dsb sy" ::: "memory");
	uint64_t deadline = mach_absolute_time() +
	    (uint64_t)LMI_QUP_I2C_TIMEOUT_MS * NSEC_PER_MSEC;
	while ((bus->gcc[(d->rcg_status - LMI_GCC_BASE) / 4] & 1u) == 0) {
		if (mach_absolute_time() >= deadline) {
			annibale_tl("LMI QUP I2C %s: RCG update timed out\n", d->name);
			return false;
		}
		delay_for_interval(LMI_QUP_I2C_POLL_NS, NSEC_PER_USEC);
	}
	/* Raise the branch vote. */
	bus->gcc[(d->clk_enable - LMI_GCC_BASE) / 4] |=
	    1u << d->clk_enable_bit;
	__asm__ volatile("dsb sy" ::: "memory");
	deadline = mach_absolute_time() +
	    (uint64_t)LMI_QUP_I2C_TIMEOUT_MS * NSEC_PER_MSEC;
	while ((bus->gcc[(d->clk_halt - LMI_GCC_BASE) / 4] & 1u) != 0) {
		if (mach_absolute_time() >= deadline) {
			annibale_tl("LMI QUP I2C %s: branch halt not released\n",
			    d->name);
			return false;
		}
		delay_for_interval(LMI_QUP_I2C_POLL_NS, NSEC_PER_USEC);
	}
	return true;
}

static void
qup_configure_timing(struct lmi_qup_i2c *bus)
{
	qup_write(bus, SE_GENI_CLK_SEL, 0);
	qup_write(bus, GENI_SER_M_CLK_CFG,
	    (LMI_QUP_I2C_CLK_DIV << 4) | 1u);
	qup_write(bus, SE_I2C_SCL_COUNTERS,
	    (LMI_QUP_I2C_T_HIGH << 20) | (LMI_QUP_I2C_T_LOW << 10) |
	    LMI_QUP_I2C_T_CYCLE);
}

static void
qup_configure_packing(struct lmi_qup_i2c *bus)
{
	/* 8-bit words, four per FIFO word, MSB first: vectors 7/15/23/31. */
	const uint32_t vector = (7u << 0) | (1u << 8) | (7u << 9);
	qup_write(bus, SE_GENI_TX_PACKING_CFG0,
	    (vector << 0) | (vector << 10) | (vector << 20) | (vector << 30));
	qup_write(bus, SE_GENI_TX_PACKING_CFG1, vector >> 2);
	qup_write(bus, SE_GENI_RX_PACKING_CFG0,
	    (vector << 0) | (vector << 10) | (vector << 20) | (vector << 30));
	qup_write(bus, SE_GENI_RX_PACKING_CFG1, vector >> 2);
}

static void
qup_init_fifo_mode(struct lmi_qup_i2c *bus)
{
	qup_irq_clear(bus);
	qup_set(bus, GENI_CGC_CTRL, GENI_CGC_CTRL_DEFAULT_CGC_EN);
	qup_set(bus, SE_DMA_GENERAL_CFG,
	    DMA_AHB_SLV_CFG_ON | DMA_TX_CLK_CGC_ON | DMA_RX_CLK_CGC_ON);
	qup_set(bus, SE_IRQ_EN, M_IRQ_EN | S_IRQ_EN);
	qup_write(bus, SE_GENI_TX_WATERMARK, 1);
	qup_write(bus, SE_GENI_RX_WATERMARK, 1);
	qup_write(bus, SE_GENI_RX_RFR_WATERMARK, 1);
	qup_clear(bus, SE_GENI_DMA_MODE_EN, 1u);
	qup_set(bus, SE_GENI_M_IRQ_EN, M_COMMON_GENI_M_IRQ_EN |
	    M_TX_FIFO_WATERMARK_EN | M_RX_FIFO_WATERMARK_EN | M_RX_FIFO_LAST_EN);
	qup_set(bus, SE_GENI_S_IRQ_EN, S_CMD_DONE_EN);
	qup_configure_packing(bus);
	qup_configure_timing(bus);
}

static void
qup_setup_m_cmd(struct lmi_qup_i2c *bus, uint32_t opcode, uint8_t address,
    bool stop)
{
	uint32_t params = ((uint32_t)address << M_SLV_ADDR_SHIFT);
	if (!stop) {
		params |= M_STOP_STRETCH;
	}
	qup_write(bus, SE_GENI_M_CMD0, (opcode << M_OPCODE_SHIFT) | params);
}

static uint64_t
qup_deadline(void)
{
	return mach_absolute_time() +
	    (uint64_t)LMI_QUP_I2C_TIMEOUT_MS * NSEC_PER_MSEC;
}

static bool
qup_poll_slow(uint64_t deadline)
{
	if (mach_absolute_time() >= deadline) {
		return false;
	}
	delay_for_interval(LMI_QUP_I2C_POLL_NS, NSEC_PER_USEC);
	return true;
}

static bool
qup_transfer_tx(struct lmi_qup_i2c *bus, uint8_t address, const uint8_t *data,
    size_t length, bool stop)
{
	if (length == 0 || length > bus->tx_depth * LMI_QUP_I2C_FIFO_WORD) {
		return false;
	}
	qup_irq_clear(bus);
	qup_write(bus, SE_I2C_TX_TRANS_LEN, (uint32_t)length);

	/* Push as much as the FIFO can hold; refill on watermark. */
	size_t pushed = 0;
	const uint64_t deadline = qup_deadline();
	uint32_t status = 0;
	bool done = false;
	for (;;) {
		if (pushed < length) {
			uint32_t words = (uint32_t)((pushed + LMI_QUP_I2C_FIFO_WORD - 1) /
			    LMI_QUP_I2C_FIFO_WORD);
			uint32_t space = bus->tx_depth - words;
			if (space > 0) {
				uint32_t word = 0;
				size_t left = length - pushed;
				size_t take = left > LMI_QUP_I2C_FIFO_WORD ?
				    LMI_QUP_I2C_FIFO_WORD : left;
				memcpy(&word, data + pushed, take);
				qup_write(bus, SE_GENI_TX_FIFO + pushed / LMI_QUP_I2C_FIFO_WORD,
				    word);
				pushed += take;
				continue;
			}
		}
		status = qup_read(bus, SE_GENI_M_IRQ_STATUS);
		if ((status & M_CMD_DONE_EN) != 0) {
			done = true;
			break;
		}
		if ((status & (M_GP_IRQ_1 | M_GP_IRQ_3 | M_GP_IRQ_4 |
		    M_ILLEGAL_CMD_EN | M_CMD_OVERRUN_EN | M_CMD_FAILURE_EN)) != 0) {
			annibale_tl("LMI QUP I2C %s: tx error status=%#x\n",
			    bus->desc->name, status);
			break;
		}
		if ((status & M_TX_FIFO_WATERMARK_EN) != 0) {
			qup_write(bus, SE_GENI_M_IRQ_CLEAR, M_TX_FIFO_WATERMARK_EN);
		}
		if (!qup_poll_slow(deadline)) {
			annibale_tl("LMI QUP I2C %s: tx poll timed out (status=%#x)\n",
			    bus->desc->name, status);
			break;
		}
	}
	qup_write(bus, SE_GENI_M_IRQ_CLEAR, 0xffffffffu);
	if (LMI_QUP_I2C_TRACE) {
		annibale_tl("LMI QUP I2C %s: tx addr=%#x len=%lu stop=%d done=%d\n",
		    bus->desc->name, address, (unsigned long)length, stop, done);
	}
	return done && pushed == length;
}

static bool
qup_transfer_rx(struct lmi_qup_i2c *bus, uint8_t address, uint8_t *data,
    size_t length, bool stop)
{
	if (length == 0 || length > bus->tx_depth * LMI_QUP_I2C_FIFO_WORD) {
		return false;
	}
	qup_irq_clear(bus);
	qup_write(bus, SE_I2C_RX_TRANS_LEN, (uint32_t)length);
	qup_setup_m_cmd(bus, I2C_READ, address, stop);

	size_t drained = 0;
	uint32_t status = 0;
	bool done = false;
	const uint64_t deadline = qup_deadline();
	for (;;) {
		if (drained < length) {
			uint32_t fifo = qup_read(bus, SE_GENI_RX_FIFO_STATUS);
			uint32_t words = fifo & RX_FIFO_WC_MSK;
			if (words > 0) {
				uint32_t word = qup_read(bus, SE_GENI_RX_FIFO);
				size_t left = length - drained;
				size_t take = left > LMI_QUP_I2C_FIFO_WORD ?
				    LMI_QUP_I2C_FIFO_WORD : left;
				if (left <= LMI_QUP_I2C_FIFO_WORD) {
					/* Final word: honour the valid-byte count. */
					uint32_t valid = (fifo & RX_LAST_BYTE_VALID_MSK) >> 28;
					if (valid + 1 < take) {
						take = valid + 1;
					}
				}
				memcpy(data + drained, &word, take);
				drained += take;
				continue;
			}
		}
		status = qup_read(bus, SE_GENI_M_IRQ_STATUS);
		if ((status & M_CMD_DONE_EN) != 0) {
			done = true;
			break;
		}
		if ((status & (M_GP_IRQ_1 | M_GP_IRQ_3 | M_GP_IRQ_4 |
		    M_ILLEGAL_CMD_EN | M_CMD_OVERRUN_EN | M_CMD_FAILURE_EN)) != 0) {
			annibale_tl("LMI QUP I2C %s: rx error status=%#x\n",
			    bus->desc->name, status);
			break;
		}
		if (!qup_poll_slow(deadline)) {
			annibale_tl("LMI QUP I2C %s: rx poll timed out (status=%#x)\n",
			    bus->desc->name, status);
			break;
		}
	}
	qup_write(bus, SE_GENI_M_IRQ_CLEAR, 0xffffffffu);
	if (LMI_QUP_I2C_TRACE) {
		annibale_tl("LMI QUP I2C %s: rx addr=%#x len=%lu done=%d drained=%lu\n",
		    bus->desc->name, address, (unsigned long)length, done,
		    (unsigned long)drained);
	}
	return done && drained == length;
}

/*
 * Public interface.
 *
 * The plain lmi_qup_i2c_* names address the SE13 instance (touch); the
 * lmi_qup_i2c_se15_* names address the SE15 instance (battery gauge).
 */

bool
lmi_qup_i2c_write(uint8_t address, const uint8_t *data, size_t length,
    bool stop)
{
	if (!g_qup_i2c.ready) {
		return false;
	}
	return qup_transfer_tx(&g_qup_i2c, address, data, length, stop);
}

bool
lmi_qup_i2c_read(uint8_t address, uint8_t *data, size_t length, bool stop)
{
	if (!g_qup_i2c.ready) {
		return false;
	}
	return qup_transfer_rx(&g_qup_i2c, address, data, length, stop);
}

/*
 * Write a command/address frame, then read its payload as one combined
 * transaction.  The write keeps the bus stretched (no STOP) and the read
 * issues a RESTART, matching how the ST FTS firmware frames command reads
 * (i2c_transfer with two messages, e.g. FIFO_CMD_READONE then the event).
 */
bool
lmi_qup_i2c_write_then_read(uint8_t address, const uint8_t *write_data,
    size_t write_length, uint8_t *read_data, size_t read_length)
{
	if (!g_qup_i2c.ready) {
		return false;
	}
	return qup_transfer_tx(&g_qup_i2c, address, write_data, write_length, false) &&
	    qup_transfer_rx(&g_qup_i2c, address, read_data, read_length, true);
}

bool
lmi_qup_i2c_is_ready(void)
{
	return g_qup_i2c.ready;
}

bool
lmi_qup_i2c_se15_write(uint8_t address, const uint8_t *data, size_t length,
    bool stop)
{
	if (!g_qup_i2c_se15.ready) {
		return false;
	}
	return qup_transfer_tx(&g_qup_i2c_se15, address, data, length, stop);
}

bool
lmi_qup_i2c_se15_read(uint8_t address, uint8_t *data, size_t length, bool stop)
{
	if (!g_qup_i2c_se15.ready) {
		return false;
	}
	return qup_transfer_rx(&g_qup_i2c_se15, address, data, length, stop);
}

bool
lmi_qup_i2c_se15_write_then_read(uint8_t address, const uint8_t *write_data,
    size_t write_length, uint8_t *read_data, size_t read_length)
{
	if (!g_qup_i2c_se15.ready) {
		return false;
	}
	return qup_transfer_tx(&g_qup_i2c_se15, address, write_data,
	    write_length, false) &&
	    qup_transfer_rx(&g_qup_i2c_se15, address, read_data,
	    read_length, true);
}

bool
lmi_qup_i2c_se15_is_ready(void)
{
	return g_qup_i2c_se15.ready;
}

static void
lmi_qup_i2c_bus_init(struct lmi_qup_i2c *bus, const struct lmi_qup_i2c_desc *desc)
{
	if (bus->ready) {
		return;
	}
	bus->desc = desc;
	bus->se = (volatile uint32_t *)ml_io_map(desc->se_base,
	    LMI_QUP_I2C_SE_SIZE);
	bus->gcc = (volatile uint32_t *)ml_io_map(LMI_GCC_BASE, LMI_GCC_SIZE);
	if (bus->se == NULL || bus->gcc == NULL) {
		annibale_tl("LMI QUP I2C %s: register mapping failed\n", desc->name);
		return;
	}
	if (!qup_clock_on(bus)) {
		return;
	}
	qup_init_fifo_mode(bus);

	/* Self-check: the SE must report the I2C firmware revision. */
	uint32_t revision = qup_read(bus, GENI_FW_REVISION_RO);
	uint32_t protocol = (revision & FW_REV_PROTOCOL_MSK) >> 8;
	if (protocol != FW_REV_PROTOCOL_I2C) {
		annibale_tl("LMI QUP I2C %s: unexpected protocol %u (revision=%#x)\n",
		    desc->name, protocol, revision);
		return;
	}
	uint32_t params = qup_read(bus, SE_HW_PARAM_0);
	bus->tx_depth = (params & TX_FIFO_DEPTH_MSK) >> 16;
	if (bus->tx_depth == 0) {
		annibale_tl("LMI QUP I2C %s: invalid TX FIFO depth from HW_PARAM_0=%#x\n",
		    desc->name, params);
		return;
	}
	bus->ready = true;
	annibale_tl("LMI QUP I2C %s: ready, proto=%u fw=%#x tx-depth=%u\n",
	    desc->name, protocol, revision & 0xffu, bus->tx_depth);
}

void
lmi_qup_i2c_init(void)
{
	lmi_qup_i2c_bus_init(&g_qup_i2c, &lmi_qup_i2c_se13_desc);
}

void
lmi_qup_i2c_se15_init(void)
{
	lmi_qup_i2c_bus_init(&g_qup_i2c_se15, &lmi_qup_i2c_se15_desc);
}
