import re
txt = open("/root/dyinfo.txt").read().splitlines()
cur = None
targets = (0x1b22a9100, 0x1b22ad664, 0x193fcd160, 0x1f1ead7c0, 0x1b22b1c24, 0x191951c1c, 0x1b22a9518, 0x1b22a9a4c, 0x1b22d3d7c)
for l in txt:
    if l.startswith("> Cache"):
        cur = l.split("UUID")[0].strip()
    parts = [p.strip() for p in l.split("|")]
    if len(parts) >= 6 and parts[0].startswith("__") and parts[4].startswith("0x"):
        name = parts[0]
        try:
            addr = int(parts[4], 16)
            off = int(parts[5], 16)
        except ValueError:
            continue
        m = re.search(r"\((\d+)\s*(kB|MB)\)", parts[3])
        units = 1024 if (m and m.group(2) == "kB") else 1024 * 1024
        nb = int(m.group(1)) * units if m else 0
        for t in targets:
            if addr <= t < addr + nb:
                print(hex(t), "->", cur, name, "file_off", hex(off + t - addr))
