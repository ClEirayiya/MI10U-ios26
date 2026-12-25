#!/usr/bin/env python3
# ipc_legacy=1 disables the IPC security policies; ipc_validate_local_port() still
# called ipc_triage_policy_violation_and_expect_deny() unconditionally, which panics
# when the policy is disabled (action = CONTINUE). Guard the call the way the other
# expect_deny sites already are.
p = "/root/xnu-src/xnu-12377-darwin/osfmk/ipc/ipc_policy.c"
s = open(p).read()

old = """\tif (policy_violation != IPC_SEC_POLICY_NONE) {
\t\tipc_triage_policy_violation_and_expect_deny(
\t\t\tpolicy_violation,
\t\t\tcurrent_space(),
\t\t\tip_get_receiver_name(dest_port),
\t\t\texc_payload,
\t\t\tIPC_PORT_NULL,
\t\t\t0
\t\t\t);
\t\treturn MACH_SEND_INVALID_REPLY;
\t}
"""
new = """\tif (policy_violation != IPC_SEC_POLICY_NONE &&
\t    ipc_sec_is_policy_enforced(policy_violation)) {
\t\tipc_triage_policy_violation_and_expect_deny(
\t\t\tpolicy_violation,
\t\t\tcurrent_space(),
\t\t\tip_get_receiver_name(dest_port),
\t\t\texc_payload,
\t\t\tIPC_PORT_NULL,
\t\t\t0
\t\t\t);
\t\treturn MACH_SEND_INVALID_REPLY;
\t}
"""
assert old in s, "pattern not found"
s = s.replace(old, new, 1)
open(p, "w").write(s)
print("patched ipc_validate_local_port")
