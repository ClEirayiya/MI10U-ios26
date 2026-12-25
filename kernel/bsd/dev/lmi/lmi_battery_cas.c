/*
 * Xiaomi 10 Ultra (cas) battery gauge adapter for XNU 12377.
 *
 * cas has no PM8150B FG-Gen4 (pm8150b_fg is disabled in the device tree)
 * and instead reports state of charge through an external TI bq28z610
 * 2S gauge on qupv3_se15_i2c (i2c@884000), address 0x55.  This module
 * drives that gauge through the lmi_qup_i2c SE15 instance and feeds the
 * same lmi_battery_sample struct published by the K30 Pro path.
 *
 * Register map follows mainline bq27xxx_battery.c (bq28z610 entry):
 *   REG_VOLT 0x08, 16-bit, 1 LSB = 1 mV (pack voltage)
 *   REG_AI   0x14, 16-bit signed, 1 LSB = 1 mA, positive while charging
 *   REG_SOC  0x2c, 16-bit, 0..100 %
 * Reads are a one-byte register address write followed by the payload,
 * which matches the bq27xxx I2C block protocol.
 */
#include <mach/mach_types.h>
#include <sys/types.h>

#include "lmi_battery.h"

extern void annibale_tl(const char *, ...) __printflike(1, 2);
extern void lmi_qup_i2c_se15_init(void);
extern bool lmi_qup_i2c_se15_is_ready(void);
extern bool lmi_qup_i2c_se15_write_then_read(uint8_t address,
    const uint8_t *write_data, size_t write_length,
    uint8_t *read_data, size_t read_length);

#define BQ28Z610_I2C_ADDR 0x55u
#define BQ28Z610_REG_VOLT 0x08u
#define BQ28Z610_REG_AI 0x14u
#define BQ28Z610_REG_SOC 0x2cu

static bool g_cas_ready;

static bool
bq28z610_read_u16(uint8_t reg, uint16_t *value)
{
	uint8_t data[2];

	if (!lmi_qup_i2c_se15_write_then_read(BQ28Z610_I2C_ADDR, &reg, 1,
	    data, sizeof(data))) {
		return false;
	}
	*value = (uint16_t)data[0] | ((uint16_t)data[1] << 8);
	return true;
}

bool
lmi_battery_cas_start(void)
{
	uint16_t volt, soc;

	if (g_cas_ready) {
		return true;
	}
	lmi_qup_i2c_se15_init();
	if (!lmi_qup_i2c_se15_is_ready()) {
		return false;
	}
	/* Self-check: the gauge must answer with plausible readings. */
	if (!bq28z610_read_u16(BQ28Z610_REG_VOLT, &volt) ||
	    !bq28z610_read_u16(BQ28Z610_REG_SOC, &soc) ||
	    volt == 0xffffu || soc == 0xffffu) {
		annibale_tl("LMI battery cas: bq28z610 not answering\n");
		return false;
	}
	g_cas_ready = true;
	annibale_tl("LMI battery cas: bq28z610 ready (volt=%u mV soc=%u%%)\n",
	    (unsigned)volt, (unsigned)soc);
	return true;
}

bool
lmi_battery_cas_poll(struct lmi_battery_sample *sample)
{
	uint16_t volt, ai_raw, soc;

	if (!g_cas_ready) {
		return false;
	}
	if (!bq28z610_read_u16(BQ28Z610_REG_VOLT, &volt) ||
	    !bq28z610_read_u16(BQ28Z610_REG_AI, &ai_raw) ||
	    !bq28z610_read_u16(BQ28Z610_REG_SOC, &soc)) {
		return false;
	}
	sample->voltage_mv = volt;
	/* Signed 16-bit; positive while charging, matching the PM8150B path. */
	sample->current_ma = (int32_t)(int16_t)ai_raw;
	sample->percent = soc > 100u ? 100u : soc;
	sample->present = true;
	return true;
}
