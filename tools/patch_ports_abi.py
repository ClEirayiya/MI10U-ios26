#!/usr/bin/env python3
"""Accept the pre-26 (iOS 16.5) mach_ports_register/mach_ports_lookup MIG ABI
in the xnu-12377 kernel server.

16.5 userland sends msg id 3403 with ONE OOL port-array descriptor
(mach_msg_ool_ports_descriptor_t); 26's kernel server expects THREE
individual port descriptors.  The 16.5 request therefore fails the
generated MIG type check (MIG_BAD_ARGUMENTS) and launchd.ios aborts with
"could not set up inheritance port".

This script switches the two routines in task.defs back to the array
form used by 16.5, and adds the matching kernel implementations
(ported from xnu-8796 ipc_tt.c) to osfmk/kern/ipc_tt.c.  The 26
_kernelrpc_mach_ports_register3/_lookup3 functions are kept because
bsd/kern/kern_exec.c still calls the former.

Usage: patch_ports_abi.py [/root/xnu-src/xnu-12377-darwin]
Idempotent: running it twice changes nothing.
"""
import pathlib
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/root/xnu-src/xnu-12377-darwin")

# ---------------------------------------------------------------- task.defs
defs = root / "osfmk/mach/task.defs"
t = defs.read_text()

old_reg = """#if LIBSYSCALL_INTERFACE
routine\tmach_ports_register(
\t\ttarget_task\t: task_t;
\t\tinit_port_set\t: mach_port_array_t =
\t\t\t\t\t^array[] of mach_port_t);
#else
routine\t_kernelrpc_mach_ports_register3(
\t\ttarget_task\t: task_t;
\t\tport1           : mach_port_t;
\t\tport2           : mach_port_t;
\t\tport3           : mach_port_t);
#endif
"""
new_reg = """routine\tmach_ports_register(
\t\ttarget_task\t: task_t;
\t\tinit_port_set\t: mach_port_array_t =
\t\t\t\t\t^array[] of mach_port_t);
"""

old_lookup = """#if LIBSYSCALL_INTERFACE
routine\tmach_ports_lookup(
\t\ttarget_task\t: task_t;
\tout\tinit_port_set\t: mach_port_array_t =
\t\t\t\t\t^array[] of mach_port_t);
#else
routine\t_kernelrpc_mach_ports_lookup3(
\t\ttarget_task\t: task_t;
\tout\tport1\t\t: mach_port_t;
\tout\tport2\t\t: mach_port_t;
\tout\tport3\t\t: mach_port_t);
#endif
"""
new_lookup = """routine\tmach_ports_lookup(
\t\ttarget_task\t: task_t;
\tout\tinit_port_set\t: mach_port_array_t =
\t\t\t\t\t^array[] of mach_port_t);
"""

if old_reg in t:
    t = t.replace(old_reg, new_reg, 1)
    print("task.defs: mach_ports_register -> array form")
elif new_reg in t:
    print("task.defs: mach_ports_register already array form")
else:
    raise SystemExit("task.defs: mach_ports_register block not found")

if old_lookup in t:
    t = t.replace(old_lookup, new_lookup, 1)
    print("task.defs: mach_ports_lookup -> array form")
elif new_lookup in t:
    print("task.defs: mach_ports_lookup already array form")
else:
    raise SystemExit("task.defs: mach_ports_lookup block not found")

defs.write_text(t)

# ---------------------------------------------------------------- ipc_tt.c
ipc = root / "osfmk/kern/ipc_tt.c"
c = ipc.read_text()

if "kern_return_t\nmach_ports_register(" in c:
    print("ipc_tt.c: mach_ports_register already present")
else:
    marker = "static kern_return_t\ntask_conversion_eval_internal("
    if marker not in c:
        raise SystemExit("ipc_tt.c: insertion marker not found")
    add = """/*
 *\tPre-26 userland ABI (mach_ports_register with an OOL port array).
 *\tThe MIG-generated server passes the converted array of ipc_port_t and
 *\tthe element count; the 26 kernel's 3-port entry point is kept for
 *\tkern_exec.c.  Semantics follow xnu-8796 ipc_tt.c.
 */
kern_return_t
mach_ports_register(
\ttask_t                  task,
\tmach_port_array_t       memory,
\tmach_msg_type_number_t  portsCnt)
{
\tipc_port_t ports[TASK_PORT_REGISTER_MAX];
\tunsigned int i;

\tif ((task == TASK_NULL) ||
\t    (portsCnt > TASK_PORT_REGISTER_MAX) ||
\t    (portsCnt && memory == NULL)) {
\t\treturn KERN_INVALID_ARGUMENT;
\t}

\tfor (i = 0; i < portsCnt; i++) {
\t\tports[i] = memory[i].port;
\t\tif (!ipc_can_stash_naked_send(ports[i]) &&
\t\t    !(IP_VALID(ports[i]) && io_is_pset_type(ip_type(ports[i])))) {
\t\t\treturn KERN_INVALID_RIGHT;
\t\t}
\t}
\tfor (; i < TASK_PORT_REGISTER_MAX; i++) {
\t\tports[i] = IP_NULL;
\t}

\titk_lock(task);
\tif (!task->ipc_active) {
\t\titk_unlock(task);
\t\treturn KERN_INVALID_ARGUMENT;
\t}

\tfor (i = 0; i < TASK_PORT_REGISTER_MAX; i++) {
\t\tipc_port_t old;

\t\told = task->itk_registered[i];
\t\ttask->itk_registered[i] = ports[i];
\t\tports[i] = old;
\t}

\titk_unlock(task);

\tfor (i = 0; i < TASK_PORT_REGISTER_MAX; i++) {
\t\tipc_port_release_send(ports[i]);
\t}

\tif (portsCnt != 0) {
\t\tmach_port_array_free(memory, portsCnt);
\t}

\treturn KERN_SUCCESS;
}

kern_return_t
mach_ports_lookup(
\ttask_t                  task,
\tmach_port_array_t      *portsp,
\tmach_msg_type_number_t  *portsCnt)
{
\tmach_port_array_t ports;

\tif (task == TASK_NULL) {
\t\treturn KERN_INVALID_ARGUMENT;
\t}

\tports = mach_port_array_alloc(TASK_PORT_REGISTER_MAX,
\t    Z_WAITOK | Z_ZERO | Z_NOFAIL);

\titk_lock(task);
\tif (!task->ipc_active) {
\t\titk_unlock(task);
\t\tmach_port_array_free(ports, TASK_PORT_REGISTER_MAX);
\t\treturn KERN_INVALID_ARGUMENT;
\t}

\tfor (int i = 0; i < TASK_PORT_REGISTER_MAX; i++) {
\t\tports[i].port = ipc_port_copy_send_any(task->itk_registered[i]);
\t}

\titk_unlock(task);

\t*portsp = ports;
\t*portsCnt = TASK_PORT_REGISTER_MAX;
\treturn KERN_SUCCESS;
}

"""
    c = c.replace(marker, add + marker, 1)
    ipc.write_text(c)
    print("ipc_tt.c: added mach_ports_register + mach_ports_lookup")

# revert the earlier pset exception (it was the wrong direction; keep close to upstream)
bad = """\t\tif (!ipc_can_stash_naked_send(ports[i]) &&
\t\t    !(IP_VALID(ports[i]) && io_is_pset_type(ip_type(ports[i])))) {"""
if bad in c:
    c = c.replace(bad, "\t\tif (!ipc_can_stash_naked_send(ports[i])) {", 1)
    ipc.write_text(c)
    print("ipc_tt.c: reverted pset exception")

print("done")
