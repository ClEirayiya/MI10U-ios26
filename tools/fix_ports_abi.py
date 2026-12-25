#!/usr/bin/env python3
"""Remove the previously added mach_ports_register/lookup block from
osfmk/kern/ipc_tt.c so patch_ports_abi.py can re-add the corrected one."""
import pathlib
import sys

p = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/root/xnu-src/xnu-12377-darwin") / "osfmk/kern/ipc_tt.c"
c = p.read_text()
start = c.find("/*\n *\tPre-26 userland ABI (mach_ports_register with an OOL port array).")
end = c.find("static kern_return_t\ntask_conversion_eval_internal(")
if start < 0 or end < 0 or end < start:
    print("block not found; nothing to do")
    raise SystemExit(0)
c = c[:start] + c[end:]
p.write_text(c)
print("removed old block")
