#!/usr/bin/env python3
"""Bring the 16.5 A650/Kona (Mi 10 Ultra) GPU path into the 26 adreno driver + cas DTS."""
import pathlib, re, sys

ROOT = pathlib.Path('/root/xnu-src/hakios-xnu-kernel')
ADR = ROOT / 'drivers/board/adreno.c'
BD = ROOT / 'arch/arm64/boot/dts/cas/board.dts'
SOC = ROOT / 'arch/arm64/boot/dts/cas/soc.dtsi'

def sub(text, old, new, count=None):
    n = text.count(old)
    if n == 0 or (count is not None and n != count):
        raise SystemExit('count %d (want %s) for:\n%s' % (n, count, old[:400]))
    return text.replace(old, new)

s = ADR.read_text()
bak = ROOT / 'drivers/board/adreno.c.pre-a650'
if not bak.exists():
    bak.write_text(s)

# ---- helpers -----------------------------------------------------------------
s = sub(s, 'static const struct adreno_board_profile *gpu_profile;\n',
'''static const struct adreno_board_profile *gpu_profile;

/* A650 / Kona: the 2020 flagship's GPU (Mi 10 Ultra). The 26 driver carries 642/642L only. */
static bool
gpu_is_a650(void)
{
\treturn gpu_profile != NULL && gpu_profile->chip_id == 0x06050002u;
}
''', 1)

s = sub(s, '#define GPUCC_GX_DOMAIN_MISC    0x158c          /* dt: gpu_gx_domain_addr */\n',
'''#define GPUCC_GX_DOMAIN_MISC    0x158c          /* dt: gpu_gx_domain_addr */
static uint32_t
gpucc_gx_domain_misc(void)
{
\treturn gpu_is_a650() ? 0x1508u : GPUCC_GX_DOMAIN_MISC;\t/* Kona's is at 0x3d91508 */
}
''', 1)
s = sub(s, 'get(&gpucc, "gx_domain_misc", GPUCC_GX_DOMAIN_MISC);', 'get(&gpucc, "gx_domain_misc", gpucc_gx_domain_misc());', 2)

s = sub(s, '#define GMU_CHIP                (gpu_profile ? adreno642_gmu_chip_id(gpu_profile->chip_id) : 0x06035000)',
'''#define GMU_CHIP                (gpu_profile ? (gpu_is_a650() ? 0x06050200u : adreno642_gmu_chip_id(gpu_profile->chip_id)) : 0x06035000)''', 1)

# ---- step 2: fuses -----------------------------------------------------------
s = sub(s, '''\tbin = get8(&qfprom, "speed bin, low", QFPROM_CORRECTED + QFPROM_GPU_SPEED_BIN);
\tbin |= get8(&qfprom, "speed bin, high", QFPROM_CORRECTED + QFPROM_GPU_SPEED_BIN + 1) << 8;
\tbin = bin >> 5 & 0xff;
\tspeed_bin = bin;
\tgaming = get8(&qfprom, "gaming bin", QFPROM_CORRECTED + QFPROM_GPU_GAMING_BIN) >> 5 & 1;
''', '''\tif (gpu_is_a650()) {
\t\tbin = get8(&qfprom, "corrected speed bin", 0x419b) >> 5 & 7;
\t\tgaming = 0;\t/* 16.5's A650 path reads no gaming bin */
\t} else {
\t\tbin = get8(&qfprom, "speed bin, low", QFPROM_CORRECTED + QFPROM_GPU_SPEED_BIN);
\t\tbin |= get8(&qfprom, "speed bin, high", QFPROM_CORRECTED + QFPROM_GPU_SPEED_BIN + 1) << 8;
\t\tbin = bin >> 5 & 0xff;
\t\tgaming = get8(&qfprom, "gaming bin", QFPROM_CORRECTED + QFPROM_GPU_GAMING_BIN) >> 5 & 1;
\t}
\tspeed_bin = bin;
''', 1)
s = sub(s, '''\tbin = get8(&qfprom, "raw speed bin, low", QFPROM_GPU_SPEED_BIN);
\tbin |= get8(&qfprom, "raw speed bin, high", QFPROM_GPU_SPEED_BIN + 1) << 8;
''', '''\tif (gpu_is_a650()) {
\t\tbin = get8(&qfprom, "raw speed bin", 0x19b);
\t} else {
\t\tbin = get8(&qfprom, "raw speed bin, low", QFPROM_GPU_SPEED_BIN);
\t\tbin |= get8(&qfprom, "raw speed bin, high", QFPROM_GPU_SPEED_BIN + 1) << 8;
\t}
''', 1)

# ---- step 3: gpucc reads -----------------------------------------------------
s = sub(s, '''\tget(&gpucc, "pll0 mode", GPUCC_PLL0_MODE);
\tget(&gpucc, "pll0 multiplier", GPUCC_PLL0_MODE + 4);
\tget(&gpucc, "pll1 mode", GPUCC_PLL1_MODE);
\tget(&gpucc, "pll1 multiplier", GPUCC_PLL1_MODE + 4);
\tget(&gpucc, "gmu_clk_src command", GPUCC_GMU_RCGR);
\tget(&gpucc, "gmu_clk_src source", GPUCC_GMU_RCGR + 4);
\tget(&gpucc, "hub_clk_src command", GPUCC_HUB_RCGR);
\tget(&gpucc, "hub_clk_src source", GPUCC_HUB_RCGR + 4);
''', '''\tif (!gpu_is_a650()) {
\t\tget(&gpucc, "pll0 mode", GPUCC_PLL0_MODE);
\t\tget(&gpucc, "pll0 multiplier", GPUCC_PLL0_MODE + 4);
\t\tget(&gpucc, "pll1 mode", GPUCC_PLL1_MODE);
\t\tget(&gpucc, "pll1 multiplier", GPUCC_PLL1_MODE + 4);
\t}
\tget(&gpucc, "gmu_clk_src command", GPUCC_GMU_RCGR);
\tget(&gpucc, "gmu_clk_src source", GPUCC_GMU_RCGR + 4);
\tif (!gpu_is_a650()) {
\t\tget(&gpucc, "hub_clk_src command", GPUCC_HUB_RCGR);
\t\tget(&gpucc, "hub_clk_src source", GPUCC_HUB_RCGR + 4);
\t}
''')
s = sub(s, '''\tget(&gpucc, "cb", GPUCC_CB_CBCR);
\tget(&gpucc, "hub_aon", GPUCC_HUB_AON_CBCR);
\tget(&gpucc, "hub_cx_int", GPUCC_HUB_CX_INT_CBCR);
''', '''\tif (!gpu_is_a650()) {
\t\tget(&gpucc, "cb", GPUCC_CB_CBCR);
\t\tget(&gpucc, "hub_aon", GPUCC_HUB_AON_CBCR);
\t\tget(&gpucc, "hub_cx_int", GPUCC_HUB_CX_INT_CBCR);
\t}
''')

# ---- step 5: clocks ----------------------------------------------------------
s = sub(s, '''\tannounce("in the global clock controller: ask for the 300 MHz tap for the GPU; the GPU's bus and memory clocks on");
''', '''\tif (gpu_is_a650()) {
\t\tset(&gcc, "gpu_misc", 0x71028, 3);\t/* GCC_GPU_MISC on Kona: the GPU's PLL vote */
\t}
\tannounce("in the global clock controller: ask for the 300 MHz tap for the GPU; the GPU's bus and memory clocks on");
''', 1)
s = sub(s, '''\tif (!clock_source("gmu_clk_src", GPUCC_GMU_RCGR, RCG_GPLL0_DIV(3)) ||       /* 300 MHz / 1.5 */
\t    !clock_source("hub_clk_src", GPUCC_HUB_RCGR, RCG_GPLL0_DIV(4))) {       /* 300 MHz / 2 */
\t\treturn false;
\t}
''', '''\tif (!clock_source("gmu_clk_src", GPUCC_GMU_RCGR, RCG_GPLL0_DIV(3))) {       /* 300 MHz / 1.5 */
\t\treturn false;
\t}
\tif (!gpu_is_a650() && !clock_source("hub_clk_src", GPUCC_HUB_RCGR, RCG_GPLL0_DIV(4))) {       /* 300 MHz / 2 */
\t\treturn false;
\t}
''', 1)
s = sub(s, '''\tannounce("in the GPU's clock controller: the clocks of the GMU and of the SMMU on");
''', '''\tif (gpu_is_a650()) {
\t\tset(&gpucc, "cx_gmu wake and sleep delays", GPUCC_CX_GMU_CBCR, 0xff0);
\t\tif ((rd(gpucc.base + GPUCC_CX_GMU_CBCR) & 0xff0) != 0xff0) {
\t\t\tprintf("adreno: %u: the GMU's clock wake and sleep delays did not take\\n", step);
\t\t\treturn false;
\t\t}
\t}
\tannounce("in the GPU's clock controller: the clocks of the GMU and of the SMMU on");
''', 1)
s = sub(s, '''\tif (!clock_on(&gpucc, "cb", GPUCC_CB_CBCR, false) ||
\t    !clock_on(&gpucc, "cxo", GPUCC_CXO_CBCR, true) ||
\t    !clock_on(&gpucc, "ahb", GPUCC_AHB_CBCR, false) ||
\t    !clock_on(&gpucc, "hub_aon", GPUCC_HUB_AON_CBCR, true) ||
\t    !clock_on(&gpucc, "hub_cx_int", GPUCC_HUB_CX_INT_CBCR, true) ||
\t    !clock_on(&gpucc, "cx_gmu", GPUCC_CX_GMU_CBCR, true) ||
\t    !clock_on(&gpucc, "smmu vote", GPUCC_SMMU_VOTE_CBCR, false)) {
\t\treturn false;
\t}
\treturn measure_clocks();
''', '''\tif (!(gpu_is_a650() || clock_on(&gpucc, "cb", GPUCC_CB_CBCR, false)) ||
\t    !clock_on(&gpucc, "cxo", GPUCC_CXO_CBCR, true) ||
\t    !clock_on(&gpucc, "ahb", GPUCC_AHB_CBCR, false) ||
\t    !(gpu_is_a650() || clock_on(&gpucc, "hub_aon", GPUCC_HUB_AON_CBCR, true)) ||
\t    !(gpu_is_a650() || clock_on(&gpucc, "hub_cx_int", GPUCC_HUB_CX_INT_CBCR, true)) ||
\t    !clock_on(&gpucc, "cx_gmu", GPUCC_CX_GMU_CBCR, true) ||
\t    !clock_on(&gpucc, "smmu vote", GPUCC_SMMU_VOTE_CBCR, false)) {
\t\treturn false;
\t}
\tif (gpu_is_a650()) {
\t\tprintf("adreno: %u: A650/Kona has no Yupik GPUCC debug mux; the clocks are taken on trust\\n", step);
\t\treturn true;
\t}
\treturn measure_clocks();
''', 1)

# ---- cx_ready ----------------------------------------------------------------
s = sub(s, '''\tgmu_clock = rd(gpucc.base + GPUCC_CX_GMU_CBCR);
\tif (!cx_is_on() || (gmu_clock & (CBCR_ENABLE | CBCR_OFF)) != CBCR_ENABLE) {
''', '''\tgmu_clock = rd(gpucc.base + GPUCC_CX_GMU_CBCR);
\tif (gpu_is_a650()) {
\t\tuint32_t ahb = rd(gpucc.base + GPUCC_AHB_CBCR);

\t\tif (!cx_is_on() || (gmu_clock & (CBCR_ENABLE | CBCR_OFF)) != CBCR_ENABLE) {
\t\t\tprintf("adreno: %u: needs CX on (it is %s) and the GMU's clock running (cx_gmu %#x): steps 4 and 5\\n", step,
\t\t\t    cx_is_on() ? "on" : "off", gmu_clock);
\t\t\treturn false;
\t\t}
\t\tif ((ahb & (CBCR_ENABLE | CBCR_OFF)) != CBCR_ENABLE) {
\t\t\tprintf("adreno: %u: the GPU block's register bus clock is not running (ahb %#x)\\n", step, ahb);
\t\t\treturn false;
\t\t}
\t\treturn true;
\t}
\tif (!cx_is_on() || (gmu_clock & (CBCR_ENABLE | CBCR_OFF)) != CBCR_ENABLE) {
''', 1)

# ---- step first words: cx_misc skipped on A650 -------------------------------
s = sub(s, '''\tget(&cx_misc, "system_cache_cntl_0", CX_MISC_SYSTEM_CACHE_CNTL_0);
\tget(&cx_misc, "system_cache_cntl_1", CX_MISC_SYSTEM_CACHE_CNTL_1);
''', '''\tif (!gpu_is_a650()) {
\t\tget(&cx_misc, "system_cache_cntl_0", CX_MISC_SYSTEM_CACHE_CNTL_0);
\t\tget(&cx_misc, "system_cache_cntl_1", CX_MISC_SYSTEM_CACHE_CNTL_1);
\t}
''', 1)

# ---- spaces: mask parameter --------------------------------------------------
s = sub(s, 'space_stream(struct gpu_space *space, uint32_t match, uint32_t stream)\n',
        'space_stream(struct gpu_space *space, uint32_t match, uint32_t stream, uint32_t mask)\n', 1)
s = sub(s, 'space_on(struct gpu_space *space, uint32_t match, uint32_t stream)\n',
        'space_on(struct gpu_space *space, uint32_t match, uint32_t stream, uint32_t mask)\n', 1)
s = sub(s, 'SMMU_STREAM_MASK << 16', 'mask << 16', 4)

# ---- A650 RSCC/PDC preparation ------------------------------------------------
PREP = '''/*
 * A650/Kona (16.5 hk_adreno.c gmu_rpmh_prepare): before the GMU starts, RSCC's sleep and wake
 * program is supplied and the GPU's part of the PDC enabled; the values are checked by readback.
 */
static bool
gmu_rpmh_prepare(void)
{
\tstatic const uint32_t program[5] = { 0xeaaae5a0, 0xe1a1ebab, 0xa2e0a581, 0xecac82e2, 0x0020edad };
\tstatic const uint32_t hidden[3] = { 0, 0, 0x80000000 };
\tuint32_t wrong = 0;

\tif (!gpu_is_a650()) {
\t\treturn true;
\t}
\tannounce("prepare A650's RSCC and the vendor's PDC sequence, as 16.5 does before starting a Kona GMU");
\tput(&rscc, "rsc_status0_drv0", RSCC_RSC_STATUS0_DRV0, 1u << 24);
\tput(&rscc, "pdc_slave_id_drv0", RSCC_PDC_SLAVE_ID_DRV0, 1);
\tfor (unsigned i = 0; i < 3; i++) {
\t\tput(&rscc, "hidden_tcs_cmd_data", RSCC_HIDDEN_TCS_CMD0_DATA + 8 * i, hidden[i]);
\t\tput(&rscc, "hidden_tcs_cmd_addr", RSCC_HIDDEN_TCS_CMD0_ADDR + 8 * i, 0);
\t}
\tput(&rscc, "override_start_addr", RSCC_OVERRIDE_START_ADDR, 0);
\tput(&rscc, "pdc_seq_start_addr", RSCC_PDC_SEQ_START_ADDR, 0x4520);
\tput(&rscc, "pdc_match_value_lo", RSCC_PDC_MATCH_VALUE_LO, 0x4510);
\tput(&rscc, "pdc_match_value_hi", RSCC_PDC_MATCH_VALUE_HI, 0x4514);
\tfor (unsigned i = 0; i < 5; i++) {
\t\tput(&rscc, "seq_mem_drv0", RSCC_SEQ_MEM_0_DRV0 + 4 * i, program[i]);
\t}
\tfor (unsigned i = 0; i < 5; i++) {
\t\tif (get(&rscc, "seq_mem_drv0", RSCC_SEQ_MEM_0_DRV0 + 4 * i) != program[i]) {
\t\t\twrong++;
\t\t}
\t}
\tfor (unsigned i = 0; i < 3; i++) {
\t\tif (get(&rscc, "hidden_tcs_cmd_data", RSCC_HIDDEN_TCS_CMD0_DATA + 8 * i) != hidden[i]) {
\t\t\twrong++;
\t\t}
\t}
\tif (get(&rscc, "pdc_slave_id_drv0", RSCC_PDC_SLAVE_ID_DRV0) != 1 ||
\t    get(&rscc, "pdc_seq_start_addr", RSCC_PDC_SEQ_START_ADDR) != 0x4520 ||
\t    get(&rscc, "pdc_match_value_lo", RSCC_PDC_MATCH_VALUE_LO) != 0x4510 ||
\t    get(&rscc, "pdc_match_value_hi", RSCC_PDC_MATCH_VALUE_HI) != 0x4514) {
\t\twrong++;
\t}
\tput(&pdc, "gpu_seq_start_addr", PDC_GPU_SEQ_START_ADDR, 0);
\tput(&pdc, "gpu_enable", PDC_GPU_ENABLE, 0x80000001);
\tif (get(&pdc, "gpu_seq_start_addr", PDC_GPU_SEQ_START_ADDR) != 0 ||
\t    get(&pdc, "gpu_enable", PDC_GPU_ENABLE) != 0x80000001) {
\t\twrong++;
\t}
\tif (wrong != 0) {
\t\tprintf("adreno: %u: the A650 RSCC/PDC setup differs from the requested values in %u readbacks; not starting the GMU\\n",
\t\t    step, wrong);
\t\treturn false;
\t}
\treturn true;
}

'''
s = sub(s, 'static bool\nstep_gmu_queues(void)\n{', PREP + 'static bool\nstep_gmu_queues(void)\n{', 1)
s = sub(s, 'static bool\nstep_gmu_space(void)\n{', 'static bool gmu_rpmh_prepare(void);\n\nstatic bool\nstep_gmu_space(void)\n{', 1)

# ---- gmu space: firmware name + the preparation -------------------------------
s = sub(s, 'gmu_firmware = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", "a660_gmu.bin", &gmu_firmware_size);',
        'gmu_firmware = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", gpu_is_a650() ? "a650_gmu.bin" : "a660_gmu.bin", &gmu_firmware_size);', 1)
s = sub(s, '''\tgmu_space_is_on = true;         /* whatever of it has been written by the time something fails is taken back */
\treturn space_on(&gmu_space, GMU_MATCH, GMU_STREAM);
''', '''\tgmu_space_is_on = true;         /* whatever of it has been written by the time something fails is taken back */
\tif (!space_on(&gmu_space, GMU_MATCH, GMU_STREAM, SMMU_STREAM_MASK)) {
\t\treturn false;
\t}
\treturn gmu_rpmh_prepare();
''', 1)

# ---- gmu start fence + queues hidden cmd2 -------------------------------------
s = sub(s, '\tput(&gmu, "ahb_fence_range_0", GMU_AHB_FENCE_RANGE_0, 1u << 31 | (0xa << 2) << 18 | 0x8a0);\n',
'''\tput(&gmu, "ahb_fence_range_0", GMU_AHB_FENCE_RANGE_0, gpu_is_a650() ? (1u << 31 | (0xau << 18) | 0xa0u) :
\t    1u << 31 | (0xa << 2) << 18 | 0x8a0);
''', 1)
s = sub(s, 'get(&rscc, "hidden_tcs_cmd2_data", RSCC_HIDDEN_TCS_CMD0_DATA + 4 * 4) == 0x80000021) {',
        'get(&rscc, "hidden_tcs_cmd2_data", RSCC_HIDDEN_TCS_CMD0_DATA + 4 * 4) == (gpu_is_a650() ? 0x80000000u : 0x80000021u)) {', 1)
s = sub(s, 'put(&rscc, "hidden_tcs_cmd2_data", RSCC_HIDDEN_TCS_CMD0_DATA + 4 * 4, 0x80000021);',
        'put(&rscc, "hidden_tcs_cmd2_data", RSCC_HIDDEN_TCS_CMD0_DATA + 4 * 4, gpu_is_a650() ? 0x80000000u : 0x80000021u);', 1)

# ---- core power print ----------------------------------------------------------
s = sub(s, '''\tprintf("adreno: %u: measured: the 3D core's clock runs at %u Hz (%u MHz was asked for), the GMU's in it at %u Hz\\n", step,
\t    measure_quietly(GPUCC_DEBUG_GX_GFX3D), core_khz / 1000, measure_quietly(GPUCC_DEBUG_GX_GMU));
''', '''\tif (gpu_is_a650()) {
\t\tprintf("adreno: %u: UMI Kona has no Yupik GPUCC debug mux; the GMU granted %u MHz\\n", step, core_khz / 1000);
\t} else {
\t\tprintf("adreno: %u: measured: the 3D core's clock runs at %u Hz (%u MHz was asked for), the GMU's in it at %u Hz\\n", step,
\t\t    measure_quietly(GPUCC_DEBUG_GX_GFX3D), core_khz / 1000, measure_quietly(GPUCC_DEBUG_GX_GMU));
\t}
''', 1)

# ---- core space -----------------------------------------------------------------
s = sub(s, '\tuint32_t stream1 = 1, private = 0;\n', '\tuint32_t stream1 = gpu_is_a650() ? 0 : 1, private = 0;\n', 1)
s = sub(s, '\tPE_parse_boot_argn("adreno_stream1", &stream1, sizeof(stream1));\n',
'''\tPE_parse_boot_argn("adreno_stream1", &stream1, sizeof(stream1));
\tif (gpu_is_a650() && stream1 != 0) {
\t\tprintf("adreno: %u: A650 secondary-stream probing is disabled; the GPU user stream is ID 0/mask 0x401\\n", step);
\t\treturn false;
\t}
''', 1)
s = sub(s, 'microcode = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", "a660_sqe.fw", &size);',
        'microcode = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", gpu_is_a650() ? "a650_sqe.fw" : "a660_sqe.fw", &size);', 1)
s = sub(s, 'if (!space_on(&core_space, CORE_MATCH, CORE_STREAM)) {',
        'if (!space_on(&core_space, CORE_MATCH, CORE_STREAM, gpu_is_a650() ? 0x401u : SMMU_STREAM_MASK)) {', 1)
s = sub(s, 'if (!space_on(&second_space, SECOND_MATCH, 1)) {', 'if (!space_on(&second_space, SECOND_MATCH, 1, SMMU_STREAM_MASK)) {', 1)
s = sub(s, 'if (!space_stream(&core_space, SECOND_MATCH, 1)) {', 'if (!space_stream(&core_space, SECOND_MATCH, 1, SMMU_STREAM_MASK)) {', 1)

# ---- zap memory + file names ------------------------------------------------------
s = sub(s, '#define ZAP_MEMORY_SIZE         0x2000u\n', '''#define ZAP_MEMORY_SIZE         0x2000u
#define ZAP_MEMORY_A650         0x8681a000ull
static uint64_t
zap_memory_phys(void)
{
\treturn gpu_is_a650() ? ZAP_MEMORY_A650 : ZAP_MEMORY;
}
''', 1)
s = sub(s, 'PAS_GPU, ZAP_MEMORY, 0x1000,', 'PAS_GPU, zap_memory_phys(), 0x1000,', 1)
s = sub(s, 'ml_io_map_wcomb(ZAP_MEMORY, ZAP_MEMORY_SIZE)', 'ml_io_map_wcomb(zap_memory_phys(), ZAP_MEMORY_SIZE)', 1)
s = sub(s, '"adreno: %u: about to write %llu bytes at %#llx\\n", step, size, ZAP_MEMORY);',
        '"adreno: %u: about to write %llu bytes at %#llx\\n", step, size, zap_memory_phys());', 1)
s = sub(s, 'snprintf(last_write, sizeof(last_write), "step %u wrote the zap shader into memory at %#llx", step, ZAP_MEMORY);',
        'snprintf(last_write, sizeof(last_write), "step %u wrote the zap shader into memory at %#llx", step, zap_memory_phys());', 1)
s = sub(s, 'segment = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", "a660_zap.b02", &size);',
        'segment = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", gpu_is_a650() ? "a650_zap.b02" : "a660_zap.b02", &size);', 1)
s = sub(s, 'header = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", "a660_zap.mdt", &size);',
        'header = image_file(gpu_profile ? gpu_profile->firmware_directory : "fw", gpu_is_a650() ? "a650_zap.mdt" : "a660_zap.mdt", &size);', 1)

# ---- core start --------------------------------------------------------------------
s = sub(s, '\tput(&gpu, "rbbm_gbif_client_qos_cntl", RBBM_GBIF_CLIENT_QOS_CNTL, 3);\n',
'''\tif (!gpu_is_a650()) {
\t\tput(&gpu, "rbbm_gbif_client_qos_cntl", RBBM_GBIF_CLIENT_QOS_CNTL, 3);
\t}
''', 1)
s = sub(s, '\tput(&gpu, "cp_lpac_prog_fifo_size", CP_LPAC_PROG_FIFO_SIZE, 0x20);\n',
'''\tif (!gpu_is_a650()) {
\t\tput(&gpu, "cp_lpac_prog_fifo_size", CP_LPAC_PROG_FIFO_SIZE, 0x20);
\t}
''', 1)
s = sub(s, '''\tput(&gpu, "rb_nc_mode_cntl", GPU_WORD(0x8e08), 1u << 11 | 1u << 4 | 1u << 1);
\tput(&gpu, "tpl1_nc_mode_cntl", GPU_WORD(0xb604), 1u << 1);
\tput(&gpu, "sp_nc_mode_cntl", GPU_WORD(0xae02), 2u << 4 | 1u << 1);
\tput(&gpu, "uche_mode_cntl", GPU_WORD(0x0e01), 1u << 21);
''', '''\t{
\t\tunsigned bank = gpu_is_a650() ? 3 : 1;\t/* A650: highest bank bit 16 */

\t\tput(&gpu, "rb_nc_mode_cntl", GPU_WORD(0x8e08), 1u << 11 | 1u << 4 | bank << 1);
\t\tput(&gpu, "tpl1_nc_mode_cntl", GPU_WORD(0xb604), bank << 1);
\t\tput(&gpu, "sp_nc_mode_cntl", GPU_WORD(0xae02), 2u << 4 | bank << 1);
\t\tput(&gpu, "uche_mode_cntl", GPU_WORD(0x0e01), bank << 21);
\t}
''', 1)
s = sub(s, '''\tput(&gpu, "cp_chicken_dbg", CP_CHICKEN_DBG, 1);
\tput(&gpu, "rbbm_gbif_client_qos_cntl", RBBM_GBIF_CLIENT_QOS_CNTL, 0);
''', '''\tif (!gpu_is_a650()) {
\t\tput(&gpu, "cp_chicken_dbg", CP_CHICKEN_DBG, 1);
\t\tput(&gpu, "rbbm_gbif_client_qos_cntl", RBBM_GBIF_CLIENT_QOS_CNTL, 0);
\t}
''', 1)

# ---- stale_stop: 2 matches on A650 ---------------------------------------------------
s = sub(s, '''\tif (smmu_layout()) {
\t\tfor (uint32_t match = 0; match < 3; match++) {
\t\t\tput(&smmu, "smr", SMMU_SMR(match), 0);
\t\t\tput(&smmu, "s2cr", SMMU_S2CR(match), SMMU_S2CR_FAULT);
\t\t\tput(&smmu, "cb sctlr", (smmu_pages + match) * smmu_page + SMMU_CB_SCTLR, 0);
\t\t}
\t}
''', '''\tif (smmu_layout()) {
\t\tuint32_t matches = gpu_is_a650() ? 2 : 3;

\t\tfor (uint32_t match = 0; match < matches; match++) {
\t\t\tput(&smmu, "smr", SMMU_SMR(match), 0);
\t\t\tput(&smmu, "s2cr", SMMU_S2CR(match), SMMU_S2CR_FAULT);
\t\t\tput(&smmu, "cb sctlr", (smmu_pages + match) * smmu_page + SMMU_CB_SCTLR, 0);
\t\t}
\t}
''', 1)

# ---- start_by_itself ---------------------------------------------------------------------
s = sub(s, '\tstatic const char *const files[] = { "a660_gmu.bin", "a660_sqe.fw", "a660_zap.mdt", "a660_zap.b02" };\n',
'''\tconst char *const files[] = {
\t\tgpu_is_a650() ? "a650_gmu.bin" : "a660_gmu.bin",
\t\tgpu_is_a650() ? "a650_sqe.fw" : "a660_sqe.fw",
\t\tgpu_is_a650() ? "a650_zap.mdt" : "a660_zap.mdt",
\t\tgpu_is_a650() ? "a650_zap.b02" : "a660_zap.b02",
\t};
''', 1)

# ---- init -------------------------------------------------------------------------------------
s = sub(s, '''\tgpu_profile = adreno_profile_for_board();
\tif (gpu_profile == NULL) {
''', '''\tgpu_profile = adreno_profile_for_board();
\tif (gpu_profile != NULL && gpu_is_a650()) {
\t\t/* Kona's own sizes (16.5 hk_adreno.c) */
\t\tqfprom.size = 0x5000;
\t\tgmu.size = 0x30000;
\t\tsmmu.size = 0x10000;
\t}
\tif (gpu_profile == NULL) {
''', 1)
s = sub(s, '\t\tskip_steps = 1u << 10 | 1u << 11 | 1u << 12;\n',
        '\t\tskip_steps = gpu_is_a650() ? 0u : (1u << 10 | 1u << 11 | 1u << 12);\n', 1)

ADR.write_text(s)

# ---- DTS ----------------------------------------------------------------------------------------
b = BD.read_text()
if not (BD.with_suffix('.dts.pre-a650')).exists():
    BD.with_suffix('.dts.pre-a650').write_text(b)
b = sub(b, 'features = "cpufreq-epss", "ddr-rpmh", "battery-uefi", "buttons-pmic", "display-scan", "adsp";',
        'features = "cpufreq-epss", "ddr-rpmh", "battery-uefi", "buttons-pmic", "display-scan", "adsp", "gpu-a660";', 1)
b = sub(b, '''\t// The microphones' codec, for the feature "mic-wcd938x": its reset pin is from the tree.
\tmic {
\t\tcodec-reset = <32>;
\t};
};
''', '''\t// The microphones' codec, for the feature "mic-wcd938x": its reset pin is from the tree.
\tmic {
\t\tcodec-reset = <32>;
\t};

\t// Adreno 650 (Kona) as 16.5 had it: 305..587 MHz, highest bank bit 16, default the fastest.
\tgpu {
\t\tmodel = "Adreno 650";
\t\tchip-id = <0x06050002>;
\t\tfirmware = "fw";
\t\tgmem-kb = <1152>;
\t\tprimitive-fifo = <0x00300000>;
\t\thang-cycles = <0x1fffff>;
\t\tspeed-fuse = <0x419b>;
\t\tgaming-fuse = <0x1f5>;
\t\thighest-bank-bit = <16>;
\t\tgcc-debug-gpucc = <0x146>;
\t\tspeeds-khz = <305000 400000 441600 525000 587000>;
\t\tspeed-levels = <64 128 144 192 256>;
\t\tdefault-speed = <5>;
\t};
};
''', 1)
BD.write_text(b)

c = SOC.read_text()
if not (SOC.with_suffix('.dtsi.pre-a650')).exists():
    SOC.with_suffix('.dtsi.pre-a650').write_text(c)
c = sub(c, '''\t\taudio-stream = <0x1801 0x0>;    // for "speaker-aw88261": the stream the audio DSP reads our samples on,
\t\t                                // ID and mask: the iommus of qcom,msm-audio-ion
\t};
''', '''\t\taudio-stream = <0x1801 0x0>;    // for "speaker-aw88261": the stream the audio DSP reads our samples on,
\t\t                                // ID and mask: the iommus of qcom,msm-audio-ion
\t};

\t// The Adreno 650's blocks, for the feature "gpu-a660" (Kona: gpu@3d00000, gmu@3d6a000, gpucc@3d90000,
\t// cx_misc@3d9e000, rscc@3de0000, pdc@b290000, qfprom@780000, tsens@c265000; smmu is above).
\tadreno {
\t\tgpu = <0x03d00000>;
\t\tgmu = <0x03d6a000>;
\t\tgpucc = <0x03d90000>;
\t\tcx-misc = <0x03d9e000>;
\t\trscc = <0x03de0000>;
\t\tsmmu = <0x03da0000>;
\t\tpdc = <0x0b290000>;
\t\tqfprom = <0x00780000>;
\t\ttsens = <0x0c265000>;
\t};
''', 1)
SOC.write_text(c)
print('patched OK')
