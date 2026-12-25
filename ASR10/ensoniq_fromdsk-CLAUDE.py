#!/usr/bin/env python3
"""Turns a SAMdisk .dsk into the plain image the ASR-10 tools read.

    python3 ensoniq_fromdsk-CLAUDE.py CEES.dsk CEES.img

SAMdisk writes a CPC DSK file by default: the sector data wrapped in per-track headers
that record what it found on each track, including which sectors gave trouble. That is
the right thing to read into, because it keeps the detail - but the ASR-10 tools want a
plain image, 512 bytes a sector one after another and nothing else.

This unwraps it: sectors ordered by cylinder, then head, then sector number, with a run
of zeros standing in for anything unreadable so nothing after it shifts. It reports the
geometry it found and any sector the controller flagged, so a disk that read badly cannot
be mistaken for one that read well.
"""
import argparse
import os
import sys

EXT = b"EXTENDED CPC DSK File"
STD = b"MV - CPC"


def tracks_of(d):
    """Yields (cylinder, head, [(sector id, bytes, flagged)]) for every track block."""
    extended = d[:len(EXT)] == EXT
    if not extended and d[:len(STD)] != STD:
        sys.exit("this is not a SAMdisk/CPC .dsk file - its first bytes are %r.\n"
                 "If it already starts with Ensoniq data it may be a plain image "
                 "already: try ensoniq_probe-CLAUDE.py on it." % d[:16])
    ncyl, nside = d[0x30], d[0x31]
    if extended:
        sizes = [d[0x34 + i] * 256 for i in range(ncyl * nside)]
    else:
        sizes = [int.from_bytes(d[0x32:0x34], "little")] * (ncyl * nside)

    off = 0x100
    for i in range(ncyl * nside):
        if sizes[i] == 0:                      # an unformatted track
            yield (i // nside, i % nside, [])
            continue
        h = d[off:off + sizes[i]]
        nsec = h[0x15]
        sectors, pos = [], 0x100
        for s in range(nsec):
            e = h[0x18 + s * 8:0x18 + s * 8 + 8]
            sid, st1, st2 = e[2], e[4], e[5]
            length = int.from_bytes(e[6:8], "little") if sizes[i] else 0
            if not length:                     # a standard DSK stores no actual length
                length = 128 << e[3]
            sectors.append((sid, h[pos:pos + length], bool(st1 or st2)))
            pos += length
        yield (h[0x10], h[0x11], sectors)
        off += sizes[i]


MARK = "-2-be-converted"


def step_aside(src):
    """Renames a container to <name>-2-be-converted so the image can take its name.

    The point is that the folder ends up holding the images under the names you already
    know, with the originals still beside them under an obvious name rather than deleted -
    if a conversion ever turns out wrong, the thing it was made from is still there.
    """
    folder, name = os.path.split(src)
    stem, ext = os.path.splitext(name)
    if stem.endswith(MARK):                    # already moved aside on an earlier run
        return src
    target = os.path.join(folder, stem + MARK + ext)
    n = 1
    while os.path.exists(target):
        n += 1
        target = os.path.join(folder, "%s%s-%d%s" % (stem, MARK, n, ext))
    os.rename(src, target)
    print("   %s renamed to %s" % (name, os.path.basename(target)))
    return target


def whole_clean(out, flagged, empty, ens):
    """A disk is only done if it is whole, every sector read, and it is an Ensoniq volume."""
    return len(out) in (1638400, 819200) and not flagged and not empty and ens


def convert(path, out_path, size, by_label):
    """Unwraps one file. Returns (bytes written, label, ok) - ok False means not whole."""
    with open(path, "rb") as f:
        d = f.read()

    # Read every track first. A track with no sectors at all still has to take up its
    # share of the image, or every sector after it moves and the whole thing is useless -
    # so the usual sectors-a-track is worked out from the tracks that did read, and a
    # missing one is filled with that many blank sectors.
    found = list(tracks_of(d))
    counts = [len(s) for _, _, s in found if s]
    usual = max(set(counts), key=counts.count) if counts else 0

    out = bytearray()
    flagged, empty, cyls, heads = [], [], set(), set()
    for cyl, head, sectors in found:
        cyls.add(cyl)
        heads.add(head)
        if not sectors:
            empty.append((cyl, head))
            out += bytes(usual * size)
            continue
        for sid, data, bad in sorted(sectors, key=lambda s: s[0]):
            if bad or len(data) < size:
                flagged.append((cyl, head, sid))
                out += bytes(size)           # hold the place so nothing after it shifts
            else:
                out += data[:size]
        if len(sectors) < usual:               # a short track shifts the rest too
            out += bytes((usual - len(sectors)) * size)
            flagged.append((cyl, head, -1))


    
    ens = len(out) > 2 * 512 and out[512 + 0x26:512 + 0x28] == b"ID"
    label = ""
    if ens:
        label = "".join(chr(c) if 32 <= c < 127 else " "
                        for c in out[512 + 0x1F:512 + 0x26]).strip()
    if by_label and label:
        safe = "".join(c for c in label if c.isalnum() or c in "-_") or "DISK"
        out_path = os.path.join(os.path.dirname(out_path) or ".", safe + ".img")

    # Two disks can carry the same label, and a library often has several copies of one
    # disk. Overwriting silently would lose a disk, so step aside onto a free name.
    # Two disks can carry the same label and a library often holds copies, so never
    # overwrite: step aside onto a free name. But run the same folder twice and the
    # answer is already on disk, so check each candidate and stop at an identical one
    # rather than laying down -2, -3, -4 on every run.
    stem, ext = os.path.splitext(out_path)
    n = 1
    while os.path.exists(out_path):
        with open(out_path, "rb") as f:
            if f.read() == bytes(out):
                print("%s -> %s already there and identical, left alone"
                      % (os.path.basename(path), os.path.basename(out_path)))
                return len(out), label, whole_clean(out, flagged, empty, ens)
        n += 1
        out_path = "%s-%d%s" % (stem, n, ext)

    with open(out_path, "wb") as f:
        f.write(out)

    print("%s -> %s" % (os.path.basename(path), os.path.basename(out_path)))
    print("  %d cylinders, %d head(s), %d sectors a track, %d bytes a sector"
          % (len(cyls), len(heads), usual, size))
    whole = len(out) in (1638400, 819200)
    print("  %d bytes, %d sectors" % (len(out), len(out) // size))
    if len(out) == 1638400:
        print("  a whole ASR-10 high density disk. Good.")
    elif len(out) == 819200:
        print("  a whole EPS double density disk. Good.")
    else:
        print("  NOT the size of a whole disk - check the geometry above.")
    if empty:
        print("  %d track(s) had no sectors at all, filled with blanks to keep the rest in\n"
              "  place: %s" % (len(empty), ", ".join("c%dh%d" % e for e in empty[:20])
                               + (" ..." if len(empty) > 20 else "")))
    if flagged:
        print("  %d sector(s) the controller flagged, zero-filled: %s"
              % (len(flagged), ", ".join("c%dh%ds%d" % f for f in flagged[:20])
                 + (" ..." if len(flagged) > 20 else "")))
        print("  Read the disk again and merge the tries with ensoniq_merge-CLAUDE.py.")
    else:
        print("  every sector read cleanly.")

    print("  Ensoniq volume: %s" % ("yes" if ens else "no - the ID mark is not at block 1"))
    if label:
        print("  label: %s" % label)
    return len(out), label, whole_clean(out, flagged, empty, ens)


def main():
    ap = argparse.ArgumentParser(description="SAMdisk .dsk to a plain Ensoniq image.")
    ap.add_argument("dsk", help="a .dsk file, or a folder holding several")
    ap.add_argument("image", nargs="?",
                    help="the image to write, or the folder to write into when the "
                         "input is a folder. Left out, it sits beside the input.")
    ap.add_argument("--by-label", action="store_true",
                    help="name each image after the volume label on the disk rather "
                         "than after the file it came from")
    ap.add_argument("--original-names", action="store_true",
                    help="give the converted image the name the container had, and "
                         "rename the container to <name>-2-be-converted. Nothing is "
                         "deleted and nothing is overwritten.")
    ap.add_argument("--size", type=int, default=512, metavar="N",
                    help="bytes a sector (default 512)")
    a = ap.parse_args()
    if a.by_label and a.original_names:
        sys.exit("--by-label and --original-names each decide the name, so pick one.")

    if os.path.isdir(a.dsk):
        # The images go in a subfolder of their own, so the folder you started with keeps
        # only the originals and you can see at a glance what came out.
        outdir = a.image or os.path.join(a.dsk, "converted")
        if not os.path.isdir(outdir):
            os.makedirs(outdir)
        jobs = []
        for name in sorted(os.listdir(a.dsk)):
            src = os.path.join(a.dsk, name)
            if not os.path.isfile(src):
                continue
            with open(src, "rb") as f:
                head = f.read(len(EXT))
            if head[:len(EXT)] == EXT or head[:len(STD)] == STD:
                stem = os.path.splitext(name)[0]
                if stem.endswith(MARK) and a.original_names:
                    continue                   # its image was made on an earlier run
                jobs.append((src, os.path.join(outdir, stem + ".img")))
        if not jobs:
            sys.exit("nothing to unwrap in %s - no file in it starts with the words a "
                     "SAMdisk container starts with. Images that are already plain "
                     "sectors need nothing doing to them." % a.dsk)
        print("%d file(s) to unwrap, into %s\n" % (len(jobs), outdir))
    else:
        out = a.image or os.path.splitext(a.dsk)[0] + ".img"
        if os.path.isdir(out):
            out = os.path.join(out, os.path.splitext(os.path.basename(a.dsk))[0] + ".img")
        jobs = [(a.dsk, out)]

    clean = 0
    for src, dst in jobs:
        if a.original_names:
            src = step_aside(src)              # the container moves out of the way first
        elif os.path.abspath(src) == os.path.abspath(dst):
            dst = os.path.splitext(dst)[0] + "-raw.img"
        _, _, ok = convert(src, dst, a.size, a.by_label)
        clean += 1 if ok else 0
        print()
    if len(jobs) > 1:
        print("%d of %d came out whole and clean." % (clean, len(jobs)))
    return 0 if clean == len(jobs) else 1


if __name__ == "__main__":
    sys.exit(main())
