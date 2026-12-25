#!/usr/bin/env python3
# Patch the Darwin 26 kernel tree + cas board package for the Mi 10 Ultra (cas):
#  1. board.c: the Darwin 16.5 loader names no board -> accept boot-arg darwin_board=NAME
#  2. soc.dtsi: SM8250's cpufreq block is the OSM layout (qcom,cpufreq-hw), not EPSS
#  3. board.dts: enable the features cas has, with adsp { } and loader { uefi-charger }
import sys

def patch(path, old, new):
    s = open(path).read()
    if new in s:
        print("already patched:", path)
        return
    if old not in s:
        print("PATTERN NOT FOUND:", path)
        sys.exit(1)
    open(path, "w").write(s.replace(old, new, 1))
    print("patched:", path)

# 1. board.c
p = "/root/xnu-src/xnu-12377-darwin/bsd/dev/board/board.c"
old = """static bool
loader_named(const char *name)
{
\tDTEntry chosen;
\tconst void *value;
\tunsigned int size;
\tsize_t length = strlen(name) + 1;

\treturn SecureDTLookupEntry(NULL, "/chosen", &chosen) == kSuccess &&
\t       SecureDTGetProperty(chosen, "darwin-board", &value, &size) == kSuccess &&
\t       size == length && memcmp(value, name, length) == 0;
}"""
new = """static bool
loader_named(const char *name)
{
\tDTEntry chosen;
\tconst void *value;
\tunsigned int size;
\tsize_t length = strlen(name) + 1;
\tchar given[32];

\tif (SecureDTLookupEntry(NULL, "/chosen", &chosen) == kSuccess &&
\t    SecureDTGetProperty(chosen, "darwin-board", &value, &size) == kSuccess &&
\t    size == length && memcmp(value, name, length) == 0) {
\t\treturn true;
\t}
\t/* darwin: the Darwin 16.5 loader names no board; the boot argument darwin_board=NAME picks the row */
\tif (PE_parse_boot_argn("darwin_board", given, sizeof(given)) && strcmp(given, name) == 0) {
\t\treturn true;
\t}
\treturn false;
}"""
patch(p, old, new)

# 2. soc.dtsi cpufreq block = osm
p = "/root/xnu-src/hakios-xnu-kernel/arch/arm64/boot/dts/cas/soc.dtsi"
old = """\tcpufreq {
\t\tepss = <0x18591000>;            // the first of its "freq-domainN" regs"""
new = """\tcpufreq {
\t\tblock = "osm";                  // SM8250: qcom,cpufreq-hw (the OSM firmware), not EPSS
\t\tepss = <0x18591000>;            // the first of its "freq-domainN" regs"""
patch(p, old, new)

# 3. board.dts features + adsp + loader
p = "/root/xnu-src/hakios-xnu-kernel/arch/arm64/boot/dts/cas/board.dts"
old = """\t// Nothing yet: a feature is listed once its driver has been seen to work on this board
\t// (Documentation/porting.md goes through them in the order to try).
\tfeatures = <>;"""
new = """\t// Features enabled for cas (Mi 10 Ultra, SM8250): the drivers that fit this board.
\tfeatures = "cpufreq-epss", "ddr-rpmh", "battery-uefi", "buttons-pmic", "display-scan", "adsp";"""
patch(p, old, new)

old2 = """\t// The audio DSP, for the feature "adsp": its reserved memory is from the tree; the directory with
\t// this phone's adsp.mdt and its parts is yours to name (arch/arm64/boot/dts/_template/board.dts).
\t// adsp {
\t\t// firmware = "fw-audio-cas";
\t\t// memory = <0x8bb00000>;
\t\t// memory-size = <0x02500000>;
\t// };"""
new2 = """\t// The audio DSP, for the feature "adsp": its reserved memory is from the tree (adsp@8bb00000,
\t// 37 MB, the Mi 10 family's PAS range); the firmware is fw/ of the small image (the 16.5 root.apfs).
\tadsp {
\t\tfirmware = "fw";
\t\tmemory = <0x8bb00000>;
\t\tmemory-size = <0x02500000>;
\t};

\t// The loader's firmware has Qualcomm's charger protocols (battery-uefi).
\tloader {
\t\tuefi-charger;
\t};"""
patch(p, old2, new2)
print("done")
