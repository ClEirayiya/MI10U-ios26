#!/usr/bin/env python3
# cas board package: fill the loader { } keys gen_headers.py asks for
#  - soc.dtsi platform { }: io-base / io-size (one window over the SoC's peripherals)
#  - board.dts loader { }: fb-base (the base the loader prints: display 1125x2436 at 0x9C000000)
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

p = "/root/xnu-src/hakios-xnu-kernel/arch/arm64/boot/dts/cas/soc.dtsi"
patch(p,
      "\t\t// io-base = <0x00400000>;      // TO FILL IN for loader { }: one window over the SoC's peripherals, never 0\n\t\t// io-size = <0x3fc00000>;      // (these two are what the Snapdragon 7-series ports use)",
      "\t\tio-base = <0x00400000>;         // one window over the SoC's peripherals\n\t\tio-size = <0x3fc00000>;")

p = "/root/xnu-src/hakios-xnu-kernel/arch/arm64/boot/dts/cas/board.dts"
patch(p,
      "\tloader {\n\t\tuefi-charger;\n\t};",
      "\tloader {\n\t\tfb-base = <0x9c000000>;         // what the 16.5 loader prints: display 1125x2436 at 0x9C000000\n\t\tuefi-charger;\n\t};")
print("done")
