#!/usr/bin/env python3
# Darwin 26 kernel + 16.5 userland (launchd.ios):
# launchd.ios registers its "inheritance port" with mach_ports_register().
# On cas that port is a port set (IOT_PORT_SET), and xnu-12377's
# _kernelrpc_mach_ports_register3() refuses "immovable send" rights
# (ipc_can_stash_naked_send() is false for port sets: ipc_policy_array[IOT_PORT_SET]
# .pol_movable_send = false).  launchd then dies with "could not set up inheritance port".
# Allow port sets through that one check, as xnu-8796 did.
import sys

P = "/root/xnu-src/xnu-12377-darwin/osfmk/kern/ipc_tt.c"
OLD = """\t\tif (!ipc_can_stash_naked_send(ports[i])) {
\t\t\treturn KERN_INVALID_RIGHT;
\t\t}
\t}

\titk_lock(task);
\tif (!task->ipc_active) {"""
NEW = """\t\tif (!ipc_can_stash_naked_send(ports[i]) &&
\t\t    !(IP_VALID(ports[i]) && io_is_pset_type(ip_type(ports[i])))) {
\t\t\treturn KERN_INVALID_RIGHT;
\t\t}
\t}

\titk_lock(task);
\tif (!task->ipc_active) {"""

s = open(P).read()
if NEW in s:
    print("already patched")
    sys.exit(0)
if OLD not in s:
    print("PATTERN NOT FOUND")
    sys.exit(1)
open(P, "w").write(s.replace(OLD, NEW, 1))
print("patched:", P)
