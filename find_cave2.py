#!/usr/bin/env python3
import re, glob

CENTER = 0x1b22a9ba8
REACH = 0x4000000  # 64 MB

lines = open('/root/dyinfo.txt').read().splitlines()
cur = None
maps = []
for l in lines:
    m = re.match(r'> Cache \(\.(\d+)([^)]*)\)', l)
    if m:
        cur = (m.group(1), m.group(2)); continue
    if cur and l.startswith(' __'):
        p = [x.strip() for x in l.split('|')]
        if len(p) < 6: continue
        try:
            size = int(p[3].split()[0], 16); addr = int(p[4], 16); foff = int(p[5], 16)
        except Exception:
            continue
        maps.append((cur[0], cur[1], p[0], p[1], size, addr, foff))

cands = []
for (num, suf, seg, prot, size, addr, foff) in maps:
    if 'x' not in prot: continue
    if addr + size < CENTER - REACH or addr > CENTER + REACH: continue
    path = [p for p in glob.glob('/root/ios26/dyld-strip/dyld_shared_cache_arm64e.%s*' % num) if not p.endswith('.symbols')][0]
    data = open(path, 'rb').read()
    H = 0x80000
    blob = data[H + foff : H + foff + size]
    n = len(blob); i = 0
    while i + 16 <= n:
        if blob[i:i+16] == b'\0'*16:
            j = i
            while j < n and blob[j] == 0: j += 1
            runs = j - i
            va = addr + i
            if abs(va - CENTER) <= REACH and i % 4 == 0:
                ctx = blob[max(0,i-8):i].hex() + '|' + blob[j:j+8].hex()
                cands.append((abs(va - CENTER), va, runs, num, seg, ctx))
            i = j
        else:
            i += 4
cands.sort()
for d, va, runs, num, seg, ctx in cands[:25]:
    print(hex(va), "dist=%dMB" % (d >> 20), "run=%d" % runs, "cache(.%s)" % num, seg, ctx)
