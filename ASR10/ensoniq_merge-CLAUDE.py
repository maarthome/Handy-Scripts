#!/usr/bin/env python3
"""Merges several partial reads of the same floppy into one image.

    python ensoniq_merge-CLAUDE.py read1.img read2.img read3.img -o DISK.img

A drive whose reads are marginal fails in a slightly different place each time: one pass
reaches sector 2950, the next 2944, a third may get 2960. Each pass therefore holds blocks
the others lost. This takes every block from whichever pass managed to read it.

Read the same disk three or four times, taking it out and putting it back in between (the
head loads at a slightly different place each time, which is half the point), then merge.
Each pass costs a few minutes and can only improve the result - a block that came back
once is kept for good.

It reports where every block came from and which are still missing, and names the files
those missing blocks belong to, so you know whether the disk is done or needs another pass.
"""
import argparse
import os
import sys

BLK = 512


def blank(b):
    return not any(b)


def main():
    ap = argparse.ArgumentParser(description="Merge partial reads of one floppy.")
    ap.add_argument("images", nargs="+", help="the partial reads, in any order")
    ap.add_argument("-o", "--out", required=True, help="the image to write")
    a = ap.parse_args()

    reads = []
    for name in a.images:
        if not os.path.exists(name):
            sys.exit("there is no %s" % name)
        with open(name, "rb") as f:
            reads.append((name, f.read()))
        print("%-24s %d blocks" % (name, len(reads[-1][1]) // BLK))
    if len(reads) < 2:
        sys.exit("merging needs at least two reads of the same disk")

    # A blank block on the disk and a zero-filled bad one are the same bytes, so the zeros
    # cannot say which is which. The reader leaves a .lost list beside each image naming the
    # sectors it could not get; where that list is there, a block absent from it and inside
    # the read really is blank on the disk, and no file is short because of it.
    lost_of = {}
    for name, _ in reads:
        side = name + ".lost"
        if os.path.exists(side):
            with open(side) as f:
                lost_of[name] = set(int(x) for x in f if x.strip()
                                    and not x.lstrip().startswith("#"))
    if lost_of:
        print("\nusing the .lost list beside %d of the reads to tell a blank block on the\n"
              "disk from one the drive refused" % len(lost_of))
    else:
        print("\nno .lost list beside any of these reads, so a block that is zero everywhere\n"
              "is counted as missing even if the disk is simply blank there")

    blocks = max(len(d) for _, d in reads) // BLK
    out = bytearray(blocks * BLK)
    came_from = {name: 0 for name, _ in reads}
    missing = []

    for b in range(blocks):
        for name, d in reads:
            chunk = d[b * BLK:(b + 1) * BLK]
            if len(chunk) == BLK and not blank(chunk):
                out[b * BLK:(b + 1) * BLK] = chunk
                came_from[name] += 1
                break
        else:
            got_it = any(b < len(d) // BLK and b not in lost_of.get(name, set())
                         for name, d in reads if name in lost_of)
            if not got_it:                        # nobody read it, or nobody left a list
                missing.append(b)

    with open(a.out, "wb") as f:
        f.write(out)

    print("\nwrote %s: %d blocks, %d with data" % (a.out, blocks, blocks - len(missing)))
    for name, n in came_from.items():
        print("  %-24s gave %d blocks" % (name, n))

    # What each read would have managed on its own, so another pass can be judged worthwhile.
    print()
    for name, d in reads:
        own = sum(1 for b in range(len(d) // BLK) if not blank(d[b * BLK:(b + 1) * BLK]))
        print("  %-24s had %d on its own" % (name, own))
    print("  %-24s has %d" % ("merged", blocks - len(missing)))

    if not missing:
        print("\nEvery block came back. This disk is done.")
        return 0

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "rf", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "ensoniq_readfloppy-CLAUDE.py"))
    rf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rf)

    print("\n%d block(s) still missing: %s" % (len(missing), rf.ranges(missing)))
    hurt = rf.damaged_files(out, missing)
    if hurt:
        print("\nStill incomplete, so do not use this image yet. Another pass may fill them:")
        for fname, miss, length in hurt:
            print("  %-13s %d of its %d blocks are missing" % (fname, miss, length))
    else:
        print("\nNo file needs those blocks, so the image is usable as it stands.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
