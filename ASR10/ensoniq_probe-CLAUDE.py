#!/usr/bin/env python3
"""Reads an Ensoniq volume and prints its structure. Read-only: it opens the image for
reading and writes nothing, so it is safe to point at a drive you care about.

The emulator can already read enough of a volume to label it - block 1 and the root
directory - but not enough to write into one: which bytes of a directory entry hold the
start block and the length, where the block allocation table is and how it is encoded.
This prints what is actually there so those can be worked out from real volumes rather
than guessed at.

    python3 tools/ensoniq_probe.py "/home/pistomp/.lv2/asr10.lv2/scsi/CDR-03.iso"
    python3 tools/ensoniq_probe.py "...NEWDRIVE.hd" --entries 12
"""
import os
import argparse
import sys

BLK = 512


def txt(b):
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b)


def hexdump(b, base=0, width=16):
    out = []
    for i in range(0, len(b), width):
        row = b[i:i + width]
        out.append("%06d  %-*s |%s|" % (base + i, width * 3, " ".join("%02x" % c for c in row), txt(row)))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--entries", type=int, default=39, help="root directory entries to show")
    ap.add_argument("--fat-scan", type=int, default=64, help="blocks to scan looking for the table")
    a = ap.parse_args()
    a.image = os.path.expanduser(a.image)      # the shell does this on Linux, not on Windows

    with open(a.image, "rb") as f:
        head = f.read(BLK * max(8, a.fat_scan))
        f.seek(0, 2)
        size = f.tell()

    print("file      : %s" % a.image)
    print("size      : %d bytes = %d blocks of %d" % (size, size // BLK, BLK))
    if len(head) < 5 * BLK:
        sys.exit("too short to be a volume")

    ens = head[BLK + 0x26:BLK + 0x28] == b"ID"
    print("Ensoniq   : %s  (ID at block 1 offset 0x26)" % ("yes" if ens else "NO"))
    blank0 = not any(head[:BLK])
    print("block 0   : %s" % ("all zero - a CD-ROM, or a drive formatted by the emulator"
                              if blank0 else "has content: " + txt(head[:64]).strip(".")))

    print("\n--- block 0 (maker and model on a drive the ASR-10 formatted) ---")
    print(hexdump(head[:64], 0))
    print("\n--- block 1 (volume) ---")
    print(hexdump(head[BLK:BLK + 96], BLK))
    print("\n--- block 2 (unknown: printed because a writer has to preserve it) ---")
    print(hexdump(head[2 * BLK:2 * BLK + 64], 2 * BLK))

    print("\n--- root directory: blocks 3-4, %d entries of 26 bytes ---" % a.entries)
    print("     type name          rest of the entry (bytes 14..25)")
    for i in range(min(a.entries, 39)):
        e = head[3 * BLK + i * 26: 3 * BLK + (i + 1) * 26]
        if len(e) < 26:
            break
        kind = e[1]
        name = txt(e[2:14]).rstrip(". ")
        rest = " ".join("%02x" % c for c in e[14:26])
        if kind == 0 and not name.strip():
            continue
        print("%3d: %4d %-13s %s" % (i, kind, name or "-", rest))

    # Where does the data start? The table is usually a run of non-zero blocks after the
    # directory, and on an empty volume it is the only thing written.
    print("\n--- first blocks that are not empty (looking for the table) ---")
    for b in range(0, min(a.fat_scan, len(head) // BLK)):
        blk = head[b * BLK:(b + 1) * BLK]
        if any(blk):
            nz = sum(1 for c in blk if c)
            print("block %3d: %3d/%d bytes set   %s" % (b, nz, BLK, txt(blk[:32])))

    print("\nRun this on a volume with files on it (one of the CD-ROMs) and on the new\n"
          "drive, and the difference shows which bytes an entry uses for its start block\n"
          "and length, and where the table is.")


if __name__ == "__main__":
    main()
