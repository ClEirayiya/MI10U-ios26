#!/usr/bin/env python3
# Make the "rd=md" hiding in kern.bootargs opt-in (rd_blank=1).
# Default: boot-args are shown to user space as the loader wrote them, so Darwin 26's
# launchd sees "rd=md0" and enters its restore environment (the 16.5 kernel did not
# hide the word either).
import sys

p = "/root/xnu-src/xnu-12377-darwin/bsd/kern/kern_sysctl.c"
s = open(p).read()

old_start = "\tstrlcpy(buf, PE_boot_args(), BOOT_LINE_LENGTH);\n\t/*\n\t * darwin: the root is a RAM disk"
i = s.find(old_start)
assert i >= 0, "anchor not found"
j = s.find("\terror = sysctl_io_string(req, buf, BOOT_LINE_LENGTH, 0, NULL);", i)
assert j >= 0, "end anchor not found"

new = """\tstrlcpy(buf, PE_boot_args(), BOOT_LINE_LENGTH);
\t/*
\t * darwin: Darwin 26's launchd takes "rd=md0" in the boot-args for its restore environment
\t * (only the restore boot tasks run: no keybagd --init, no usermanagerd --init). The 16.5
\t * userland on this phone boots that way (its kernel did not hide the word); with the word
\t * hidden launchd runs the full boot tasks, keybagd fails on a memory /private/var and the
\t * phone reboots to recovery. So keep the line as the loader wrote it; `rd_blank=1` asks
\t * for the old hiding (a normal boot from a RAM disk root).
\t */
\t{
\t\tint rd_blank = 0;

\t\tPE_parse_boot_argn("rd_blank", &rd_blank, sizeof(rd_blank));
\t\tif (rd_blank != 0) {
\t\t\tfor (char *w = buf; (w = strnstr(w, "rd=md", (size_t)(buf + sizeof(buf) - w))) != NULL;) {
\t\t\t\tif (w == buf || w[-1] == ' ') {
\t\t\t\t\twhile (*w != '\\0' && *w != ' ') {
\t\t\t\t\t\t*w++ = ' ';
\t\t\t\t\t}
\t\t\t\t} else {
\t\t\t\t\tw++;
\t\t\t\t}
\t\t\t}
\t\t}
\t}
"""
s = s[:i] + new + s[j:]
open(p, "w").write(s)
print("patched kern_sysctl.c")
