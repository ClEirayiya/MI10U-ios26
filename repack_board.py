#!/usr/bin/env python3
# Repack the cas payload: new Darwin 26 kernel + boot args for the 16.5 loader:
#   ipc_legacy=1    (the 16.5 user space's OOL port arrays pass the 26 IPC security policies)
#   darwin_board=cas (the 16.5 loader writes no /chosen/darwin-board)
import struct, sys

SRC = "/mnt/e/ios26-kernel-output/cas-full-ios26-officialkernel/payload-clusterP.bin"
DST = "/mnt/e/ios26-kernel-output/cas-full-ios26-officialkernel/payload-casboard.bin"
KERNEL = "/root/xnu-src/xnu-12377-darwin/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837"

d = open(SRC, "rb").read()
magic, size = struct.unpack("<II", d[:8])
assert magic == 0x50554E58
off, end = 8, 8 + size
entries = []
while off < end:
    nm, ln, fl = struct.unpack("<16sII", d[off:off + 24]); off += 24
    name = nm.split(b"\0")[0].decode()
    if not name:
        break
    data = d[off:off + ln]; off += ln + (-ln % 16)
    entries.append([name, fl, data])
k = open(KERNEL, "rb").read()
for e in entries:
    if e[0] == "kernel":
        e[2] = k
    elif e[0] == "cmdline":
        s = e[2].rstrip(b"\0").decode()
        for a in ("ipc_legacy=1", "darwin_board=cas", "cluster_e_cores=4"):
            if a not in s:
                s = s + " " + a
        e[2] = s.encode() + b"\0"
body = b""
for name, fl, data in entries:
    body += struct.pack("<16sII", name.encode(), len(data), fl) + data + b"\0" * (-len(data) % 16)
body += b"\0" * 24
open(DST, "wb").write(struct.pack("<II", 0x50554E58, len(body)) + body)
print("repacked", DST, len(body) + 8)
print("kernel", len(k))
print("cmdline:", [e[2].rstrip(b"\0").decode() for e in entries if e[0] == "cmdline"])
