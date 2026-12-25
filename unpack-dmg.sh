#!/bin/bash
# Unpack the three iOS 26.6.2 (23G90) APFS disk images (os.dmg, systemos.dmg, appos.dmg, as
# distributed decrypted in the K90 package) into the layout darwin/tools/unpack.sh produces
# from an IPSW: DIR/rootfs, DIR/cryptex/os, DIR/cryptex/app, DIR/dyld, DIR/var.skel.
set -euo pipefail
REPO=${REPO:-/root/xnu-src/hakios-xnu-kernel}
SRC=${SRC:-/mnt/e/hackios-k90-v0.2.2/ipsw}
OUT=${OUT:-/root/ios26}
HERE=$REPO/darwin/tools
mkdir -p "$OUT/cryptex"
WORK=$OUT/unpack.tmp
mkdir -p "$WORK"

cc -O2 -w -o "$WORK/unzbm" "$REPO/kernel/deps/build/lzbitmap/unzbm.c" "$REPO/kernel/deps/build/lzbitmap/libzbitmap.c"

links() { # links DIR LOG
	python3 - "$1" "$2" <<'PY'
import os, sys
root, made = sys.argv[1], 0
for line in open(sys.argv[2], errors='replace'):
    if 'link' not in line or 'was ignored : ' not in line:
        continue
    path, target = line.split('was ignored : ', 1)[1].rstrip('\n').split(' : ', 1)
    place = os.path.join(root, path)
    if os.path.lexists(place):
        if os.path.islink(place) or not os.path.isfile(place) or os.path.getsize(place) != 0:
            sys.exit(f'unpack: {place} is not the empty file 7z leaves for a link')
        os.unlink(place)
    os.makedirs(os.path.dirname(place), exist_ok=True)
    os.symlink(target, place)
    made += 1
if made:
    print(f'unpack: {made} links made in {root}', flush=True)
PY
}

var_skel() { # var_skel IMAGE
	7z l -slt "$1" > "$WORK/listing" 2> /dev/null || true
	if ! grep -q '^Path = private/var/' "$WORK/listing"; then
		echo "unpack: 7z lists nothing of /private/var in $1: no var.skel" >&2
		return 1
	fi
	python3 "$HERE/mkvarskel.py" "$WORK/listing" > "$OUT/var.skel.tmp"
	mv "$OUT/var.skel.tmp" "$OUT/var.skel"
	echo "unpack: var.skel: $(grep -c . "$OUT/var.skel") entries" >&2
}

unpack() { # unpack NAME IMAGE
	local dir=$OUT/$1 image=$2
	if [ -f "$dir/.done" ]; then
		echo "unpack: $1: there already" >&2
		return
	fi
	rm -rf "$dir"
	echo "unpack: $1 <- $image ($(date +%T))" >&2
	mkdir -p "$dir"
	7z x -y -snl "$image" -o"$dir" > "$WORK/7z.log" 2>&1 || true
	[ "$1" = rootfs ] && var_skel "$image"
	if ! grep -q '^Everything is Ok' "$WORK/7z.log"; then
		if grep -E '^ERROR' "$WORK/7z.log" | grep -v -e 'link .*was ignored' -e 'Unsupported Method' | grep -q .; then
			grep -E '^ERROR' "$WORK/7z.log" | grep -v -e 'link .*was ignored' -e 'Unsupported Method' | head >&2
			echo "unpack: $1: 7z failed (its log: $WORK/7z.log)" >&2
			exit 1
		fi
	fi
	echo "unpack: $1: expanding LZBITMAP files ($(date +%T))" >&2
	find "$dir" -type f -name '*:com.apple.decmpfs' -print0 | sed -z 's/:com\.apple\.decmpfs$//' |
		xargs -0 -r -n 200 "$WORK/unzbm"
	local left
	left=$(find "$dir" -name '*:com.apple.*' | wc -l)
	[ "$left" -eq 0 ] || { echo "unpack: $1: $left files are still compressed" >&2; exit 1; }
	links "$dir" "$WORK/7z.log"
	touch "$dir/.done"
	echo "unpack: $1 done: $(du -sh "$dir" | cut -f1) ($(date +%T))" >&2
}

unpack rootfs "$SRC/os.dmg"
unpack cryptex/os "$SRC/systemos.dmg"
unpack cryptex/app "$SRC/appos.dmg"
ln -sfn cryptex/os/System/Library/Caches/com.apple.dyld "$OUT/dyld"
echo "unpack: all three done ($(date +%T))" >&2
