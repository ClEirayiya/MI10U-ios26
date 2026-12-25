#!/usr/bin/env python3
# Darwin 26 kernel on the 16.5 loader: the 16.5 device tree has no "cluster-type" in its
# /cpus/cpu@N nodes (the xnu-12377 loader writes it). Without it every core is
# CLUSTER_TYPE_SMP and processor_bootstrap() panics in cluster_type_to_pset_type(0).
# Fall back to the boot argument cluster_e_cores=N: cpu numbers below N are the E cores.
import sys

P = "/root/xnu-src/xnu-12377-darwin/osfmk/arm64/machine_routines.c"
OLD = """\t\tint cluster_type = (int)ml_readprop(child, "cluster-type", 0);
\t\tif (cluster_type == 'E') {"""
NEW = """\t\tint cluster_type = (int)ml_readprop(child, "cluster-type", 0);
\t\tif (cluster_type == 0) {
\t\t\t/* darwin: the device tree of an older loader has no cluster-type (xnu-12377's
\t\t\t * loader writes it); the boot argument names the E cores by cpu number */
\t\t\tuint32_t e_cores = 0;
\t\t\tif (PE_parse_boot_argn("cluster_e_cores", &e_cores, sizeof(e_cores)) && e_cores > 0) {
\t\t\t\tcluster_type = (cpu->cpu_id < e_cores) ? 'E' : 'P';
\t\t\t}
\t\t}
\t\tif (cluster_type == 'E') {"""

s = open(P).read()
if NEW in s:
    print("already patched")
    sys.exit(0)
if OLD not in s:
    print("PATTERN NOT FOUND")
    sys.exit(1)
open(P, "w").write(s.replace(OLD, NEW, 1))
print("patched:", P)
