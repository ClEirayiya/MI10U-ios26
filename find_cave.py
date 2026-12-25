#!/usr/bin/env python3
# Find 16-byte zero runs inside r-x mappings of the stripped dyld cache within +-128 MB of 0x1b22a9ba8
import re, glob, os, sys

CENTER = 0x1b22a9ba8
REACH = 0x8000000  # 128 MB

lines = open('/root/dyinfo.txt').read().splitlines()
cur = None
maps = []  # (cache, seg, initprot, size, addr, fileoff, flags)
for l in lines:
    m = re.match(r'> Cache \(\.(\d+)([^)]*)\)', l)
    if m:
        cur = (m.group(1), m.group(2))
        continue
    if cur and l.startswith(' __'):
        p = [x.strip() for x in l.split('|')]
        if len(p) < 6: continue
        seg, initprot, maxprot = p[0], p[1], p[2]
        try:
            size = int(p[3].split()[0], 16)
            addr = int(p[4], 16)
            foff = int(p[5], 16)
        except Exception:
            continue
        flags = p[7] if len(p) > 7 else ''
        maps.append((cur[0], cur[1], seg, initprot, size, addr, foff, flags))

print("mappings parsed:", len(maps))
cands = []
for (num, suf, seg, prot, size, addr, foff, flags) in maps:
    if 'x' not in prot: continue
    lo, hi = addr, addr + size
    if hi < CENTER - REACH or lo > CENTER + REACH: continue
    path = glob.glob('/root/ios26/dyld-strip/dyld_shared_cache_arm64e.%s*' % num)
    path = [p for p in path if not p.endswith('.symbols')]
    if not path: 
        print("no file for", num); continue
    path = path[0]
    data = open(path, 'rb').read()
    # find header offset: mapping file offset in file = foff + H (H = len(file) - size_of_all_mappings?)
    # per earlier finding: .15 __TEXT at file offset 0x80000 + foff
    H = 0x80000
    if foff + H + size > len(data):
        # try to locate: could be different header size; search for first zero run near the expected start
        H = len(data) - size if len(data) - size >= 0 else 0
    blob = data[H + foff : H + foff + size]
    # scan for runs of >=16 zero bytes, alignment 4
    start = None
    n = len(blob)
    i = 0
    found = 0
    while i + 16 <= n and found < 6:
        if blob[i:i+16] == b'\0'*16:
            # extend
            j = i
            while j < n and blob[j] == 0: j += 1
            runs = j - i
            va = addr + i
            if abs(va - CENTER) < REACH and (i % 4) == 0:
                cands.append((num, suf, seg, prot, hex(va), runs, path))
                found += 1
            i = j
        else:
            i += 4
for c in cands:
    print(c)
print("total candidates:", len(cands))
