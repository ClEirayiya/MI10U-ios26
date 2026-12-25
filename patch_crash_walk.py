#!/usr/bin/env python3
# Patch osfmk/arm64/loader_return.c: dump the code actually in memory around the crash path.
import sys

P = "/root/xnu-src/xnu-12377-darwin/osfmk/arm64/loader_return.c"
s = open(P, "rb").read()
orig = s

helper = b'''/* darwin: the words actually in memory at a few addresses of the dying thread: the cache or an image
 * may have been rewritten at load (fixups, branch islands, stubs). Follows an unconditional b / bl. */
static void
hk_code_walk(uint64_t a, int depth)
{
\tchar line[200];
\tuint32_t w[8];

\tfor (int d = 0; d < depth; d++) {
\t\tuint64_t next = 0;

\t\tif (a < 0x10000ull || (a & 3) != 0 || copyin((user_addr_t)a, w, sizeof(w)) != 0) {
\t\t\tbreak;
\t\t}
\t\tsnprintf(line, sizeof(line), "darwin:   code %llx: %08x %08x %08x %08x %08x %08x %08x %08x\\n",
\t\t    (unsigned long long)a, w[0], w[1], w[2], w[3], w[4], w[5], w[6], w[7]);
\t\tloader_log_line(line);
\t\tfor (int i = 0; i < 8; i++) {
\t\t\tif ((w[i] & 0x7c000000u) == 0x14000000u) {\t/* b / bl */
\t\t\t\tint32_t imm = (int32_t)(w[i] << 6) >> 6;
\t\t\t\tnext = a + 4 * i + 4 + 4 * (int64_t)imm;
\t\t\t\tbreak;
\t\t\t}
\t\t}
\t\tif (next == 0 || next == a) {
\t\t\tbreak;
\t\t}
\t\ta = next;
\t}
}

'''

decl = b'void hk_crash_report(const char *name, int pid, int sig);\n'
assert s.count(decl) == 1, "decl not unique"
s = s.replace(decl, helper + decl, 1)

# 1. fp must be set before the fp stack qwords are read (was used uninitialised there)
anchor = b'\t{\n\t\tuint64_t sw[8];\n\t\tif (copyin((user_addr_t)get_saved_state_sp(ss), sw, sizeof(sw)) == 0) {'
assert s.count(anchor) == 1, "spq anchor not found"
s = s.replace(anchor, b'\tfp = get_saved_state_fp(ss);\n' + anchor, 1)

# 2. after the sp/fp stack dumps: x21's memory and the code around lr
anchor2 = b'\tfp = get_saved_state_fp(ss);\n\tfor (int i = 0; i < 24 && fp != 0 && (fp & 7) == 0; i++) {'
assert s.count(anchor2) == 1, "frame loop anchor not found"
add = b'''\t{
\t\tuint64_t q[2];

\t\tif (copyin((user_addr_t)(get_saved_state_reg(ss, 21) & ~7ull), q, sizeof(q)) == 0) {
\t\t\tsnprintf(line, sizeof(line), "darwin:   m21 %llx %llx\\n",
\t\t\t    (unsigned long long)q[0], (unsigned long long)q[1]);
\t\t\tloader_log_line(line);
\t\t\tif (q[1] >= 0x100000000ull) {
\t\t\t\thk_code_walk(HK_USER_ADDR(q[1]), 3);
\t\t\t}
\t\t}
\t\thk_code_walk(HK_USER_ADDR(get_saved_state_lr(ss)) - 4, 4);
\t}
'''
s = s.replace(anchor2, add + anchor2, 1)

# 3. in the frame loop, walk the code of the 1st and 2nd return addresses too
anchor3 = b'\t\tsnprintf(line, sizeof(line), "darwin:   frame %d: %llx\\n", i, HK_USER_ADDR(frame[1]));\n\t\tloader_log_line(line);\n'
assert s.count(anchor3) == 1, "frame print anchor not found"
s = s.replace(anchor3, anchor3 + b'\t\tif (i == 1 || i == 2) {\n\t\t\thk_code_walk(HK_USER_ADDR(frame[1]) - 4, 2);\n\t\t}\n', 1)

assert s != orig
open(P, "wb").write(s)
print("patched", len(orig), "->", len(s))
