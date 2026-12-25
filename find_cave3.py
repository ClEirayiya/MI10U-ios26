#!/usr/bin/env python3
import re, glob, struct

CENTER = 0x1b22a9ba8
REACH = 0x4000000

TERM = {0xd65f03c0, 0xd65f0fff, 0xd4200000, 0xd4200020, 0xd503201f, 0xd65f0bff}
lines = open('/root/dyinfo.txt').read().splitlines()
cur = None; maps = []
for l in lines:
    m = re.match(r'> Cache \(\.(\d+)([^)]*)\)', l)
    if m: cur = m.group(1); continue
    if cur and l.startswith(' __'):
        p = [x.strip() for x in l.split('|')]
        if len(p) < 6: continue
        try:
            size = int(p[3].split()[0], 16); addr = int(p[4], 16); foff = int(p[5], 16)
        except Exception: continue
        maps.append((cur, p[0], p[1], size, addr, foff))

cands = []
for (num, seg, prot, size, addr, foff) in maps:
    if 'x' not in prot: continue
    if addr + size < CENTER - REACH or addr > CENTER + REACH: continue
    path = [p for p in glob.glob('/root/ios26/dyld-strip/dyld_shared_cache_arm64e.%s*' % num) if not p.endswith('.symbols')][0]
    data = open(path, 'rb').read(); H = 0x80000
    blob = data[H+foff:H+foff+size]; n = len(blob); i = 0
    while i + 16 <= n:
        if blob[i:i+16] == b'\0'*16:
            j = i
            while j < n and blob[j] == 0: j += 1
            va = addr + i
            prev = blob[i-4:i]
            pw = struct.unpack('<I', prev)[0] if len(prev) == 4 else 0
            nxt = struct.unpack('<I', blob[j:j+4])[0] if j + 4 <= n else 0
            if pw in TERM and i % 4 == 0 and abs(va - CENTER) <= REACH:
                cands.append((abs(va - CENTER), va, j - i, num, seg, pw, nxt))
            i = j
        else:
            i += 4
cands.sort()
print("cands:", len(cands))
for d, va, runs, num, seg, pw, nxt in cands[:20]:
    print(hex(va), "dist=%dKB" % (d >> 10), "run=%d" % runs, "cache(.%s)" % num, seg, "prev=%08x next=%08x" % (pw, nxt))
