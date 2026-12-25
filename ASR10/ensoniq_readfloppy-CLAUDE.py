#!/usr/bin/env python3
"""Reads a floppy drive, sector by sector, into an image file.

    python ensoniq_readfloppy-CLAUDE.py A: ASR-DISK.img          (Windows, as Administrator)
    python3 ensoniq_readfloppy-CLAUDE.py /dev/fd0 ASR-DISK.img   (Linux)

Raw device reads on Windows have to be whole sectors and sector-aligned, which a buffered
file object does not promise, so this goes through os.open and os.read in 512-byte blocks.
It reports how far it got and says whether what came back is an Ensoniq volume.

An ASR-10 HD disk is 1600 KB, an EPS double-density one 800 KB; both are read here by
asking for sectors until the drive stops giving them.

Worth knowing before you try: an ordinary USB floppy drive almost certainly cannot do
this. Its own controller decodes the track with fixed parameters and presents a standard
block device, and an Ensoniq disk has 20 sectors a track where a PC 1.44 MB disk has 18,
so the drive reports no readable medium and every read fails. A floppy drive on a real
controller inside an old PC can be told to read such a track, and a Greaseweazle reads the
magnetic flux and works the format out in software. This tool cannot conjure sectors the
drive will not hand over - but it is quick to find out, and it writes nothing to the disk.
"""
import argparse
import os
import sys
import time

BLK = 512
SIZES = {800: "EPS double density", 1600: "ASR-10 high density"}


def device_path(name):
    """A: becomes \\\\.\\A: on Windows; a path is left as it is."""
    if os.name == "nt" and len(name) == 2 and name[1] == ":":
        return "\\\\.\\" + name
    return name


def damaged_files(data, lost):
    """Names the files whose blocks are among the ones the drive would not give.

    A short read is dangerous precisely because it looks like it worked: the volume block,
    the directory and the first files are all at the start of the disk and come back fine,
    so the image mounts and lists correctly while a sample near the end is cut in half.
    Walking the directory and crossing it with the lost sectors turns "256 refused" into
    the names of the files that cannot be trusted.
    """
    gone = set(lost)
    if not gone:
        return []
    hurt, seen, todo = [], set(), [3]                  # the root directory starts at block 3
    while todo:
        first = todo.pop()
        if first in seen or (first + 2) * BLK > len(data):
            continue
        seen.add(first)
        raw = data[first * BLK:(first + 2) * BLK]
        for i in range(39):
            e = raw[i * 26:(i + 1) * 26]
            kind = e[1]
            if kind == 0:
                continue
            name = "".join(chr(c) if 32 <= c < 127 else " " for c in e[2:14]).strip()
            start = int.from_bytes(e[18:22], "big")
            length = int.from_bytes(e[14:16], "big")
            if kind == 2:                              # a subdirectory: look inside it too
                todo.append(start)
                continue
            if not length or start + length > len(data) // BLK:
                continue
            missing = sum(1 for b in range(start, start + length) if b in gone)
            if missing:
                hurt.append((name, missing, length))
    return hurt


def read_sector(fd, pos, retries):
    """One sector at pos, asked for again up to `retries` times.

    A sector on a worn inner track often reads on a later attempt, but only once the head
    has moved: a drive that has just failed hands back the same failure straight away. So
    between attempts the head is sent to the start of the disk and back, which is the trick
    ddrescue and friends use. Returns the bytes, or None with the last error.
    """
    err = None
    for attempt in range(max(1, retries)):
        if attempt:
            try:                                   # move the head away and back
                os.lseek(fd, 0, os.SEEK_SET)
                os.read(fd, BLK)
            except OSError:
                pass
            time.sleep(0.1)
        try:
            os.lseek(fd, pos, os.SEEK_SET)
            chunk = os.read(fd, BLK)
            if chunk:
                return chunk, None
            err = OSError("the drive gave nothing back")
        except OSError as e:
            err = e
    return None, err


def ranges(nums):
    """[4,5,6,9] becomes "4-6, 9" - a bad-sector list is unreadable any other way."""
    out, start = [], None
    for i, n in enumerate(nums):
        if start is None:
            start = n
        if i + 1 == len(nums) or nums[i + 1] != n + 1:
            out.append(str(start) if start == n else "%d-%d" % (start, n))
            start = None
    return ", ".join(out)


def main():
    ap = argparse.ArgumentParser(description="Read a floppy drive into an image file.")
    ap.add_argument("drive", help="A: on Windows, /dev/fd0 on Linux")
    ap.add_argument("image", help="the image file to write")
    ap.add_argument("--kb", type=int, default=1600,
                    help="how much to read, in KB (1600 an ASR-10 disk, 800 an EPS one)")
    ap.add_argument("--chunk", type=int, default=64, metavar="KB",
                    help="how much to ask for at once (default 64 KB). A whole-sector "
                         "multiple; it drops to one sector at a time where a read fails, to "
                         "find out which sectors are bad rather than losing the whole chunk")
    ap.add_argument("--give-up-after", type=int, default=8, metavar="N",
                    help="stop after N sectors in a row the drive will not give (0 to keep "
                         "trying; a drive that cannot read the format fails on every one)")
    ap.add_argument("--retries", type=int, default=4, metavar="N",
                    help="how many times to ask again for a sector the drive refuses "
                         "(default 4). Between attempts the head is sent to sector 0 and "
                         "back, which is what usually recovers a marginal inner track")
    a = ap.parse_args()

    path = device_path(a.drive)
    want = a.kb * 1024 // BLK
    print("drive  : %s" % path)
    print("reading: up to %d sectors of %d bytes (%d KB)\n" % (want, BLK, a.kb))

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as e:
        sys.exit("cannot open %s: %s\n"
                 "On Windows this needs an Administrator prompt." % (path, e))

    data = bytearray()
    trouble = ""
    bad = 0
    single = False
    lost = []
    big = max(1, a.chunk) * 1024
    big -= big % BLK or 0
    if big < BLK:
        big = BLK
    t0 = last_tick = time.monotonic()
    print("Reading. A drive that cannot read the format fails on the first sector; one that\n"
          "can takes a minute or two for a whole disk. Ctrl+C stops it.\n")
    try:
        while len(data) < want * BLK:
            n = len(data) // BLK
            now = time.monotonic()
            if now - last_tick >= 0.5 or n == 0:          # a line that rewrites itself
                last_tick = now
                done = n / float(want)
                filled = int(done * 40)
                rate = (len(data) / 1024.0) / max(now - t0, 0.001)
                sys.stdout.write("\r  [%s%s] %4d/%d sectors  %4d KB  %5.1f KB/s%s"
                                 % ("#" * filled, "." * (40 - filled), n, want,
                                    len(data) // 1024, rate,
                                    "  %d refused" % bad if bad else ""))
                sys.stdout.flush()
            # Ask for a lot at once: 3200 separate requests is slow on a drive that works
            # and slower still on one that does not, since each waits for its own retry.
            # Where a big read fails, the same ground is covered a sector at a time, so one
            # bad sector costs one sector rather than the whole chunk.
            left = want * BLK - len(data)
            if not single:
                size = min(big, left)
                try:
                    os.lseek(fd, len(data), os.SEEK_SET)
                    chunk = os.read(fd, size)
                except OSError:
                    single = True                 # drop to single sectors over this patch
                    continue
                if not chunk:
                    trouble = "the drive stopped giving sectors at %d" % n
                    break
                data += chunk
                continue

            chunk, err = read_sector(fd, len(data), a.retries)
            if chunk:
                data += chunk
                bad = 0                           # a sector came back
                if len(data) % big == 0:
                    single = False                # back to big reads at the next boundary
                continue
            bad += 1
            lost.append(n)
            if a.give_up_after and bad >= a.give_up_after:
                trouble = ("the drive refused %d sectors in a row even after %d attempts "
                           "each, the first at sector %d: %s" % (bad, a.retries, n, err))
                break
            data += bytes(BLK)                    # keep the image aligned past a bad sector
    except KeyboardInterrupt:
        trouble = "stopped at sector %d" % (len(data) // BLK)
    finally:
        os.close(fd)
        sys.stdout.write("\r" + " " * 100 + "\r")
        sys.stdout.flush()
    print("took %.1f seconds" % (time.monotonic() - t0))

    # Some drives hand back the disk starting at its second sector, so everything arrives
    # one block early: the device block, which belongs at 1, turns up at 0 and the OS block,
    # which belongs at 2, at 1. That is a real read of a real disk, so a blank block is put
    # in front rather than the image being thrown away.
    shifted = (len(data) > 2 * BLK and data[0x26:0x28] == b"ID"
               and data[BLK + 0x1C:BLK + 0x1E] == b"OS")
    if shifted:
        data = bytearray(BLK) + data
        print("the drive started at the disk's second sector, so a blank block was put in\n"
              "front to put everything back where it belongs")

    if not data:
        print("nothing could be read.")
        if trouble:
            print("  %s" % trouble)
        print("\nThat is what an ordinary USB floppy drive does with an Ensoniq disk: its\n"
              "controller cannot decode a track with 20 sectors, so it reports no medium.\n"
              "A drive on a real floppy controller, or a Greaseweazle, can read these disks.")
        return 1

    with open(a.image, "wb") as f:
        f.write(data)
    kb = len(data) // 1024
    print("read %d sectors, %d KB, into %s" % (len(data) // BLK, kb, a.image))
    if trouble:
        print("  stopped early: %s" % trouble)
    if kb in SIZES:
        print("  that is the size of an %s disk" % SIZES[kb])
    if lost:
        off = 1 if shifted else 0
        placed = [n + off for n in lost]
        print("  %d sector(s) the drive would not give, zero-filled: %s"
              % (len(lost), ranges(placed)))
        with open(a.image + ".lost", "w") as f:    # so a later merge knows these are not
            f.write("# sectors this read could not get, one per line. A blank block on the\n"
                    "# disk looks exactly like a zero-filled bad one, so a merge needs this\n"
                    "# list to tell them apart.\n")
            for n in placed:
                f.write("%d\n" % n)
        print("  the list is in %s.lost, which %s uses when merging several reads"
              % (a.image, os.path.basename(__file__).replace("readfloppy", "merge")))
        hurt = damaged_files(data, placed)
        if hurt:
            print("\n  DO NOT USE THIS IMAGE AS IT STANDS. These files run through the\n"
                  "  sectors that did not come back, so they are cut short even though the\n"
                  "  disk lists them and the image will mount and look right:")
            for name, missing, length in hurt:
                print("    %-13s %d of its %d blocks are missing" % (name, missing, length))

    ens = len(data) > 2 * BLK and data[BLK + 0x26:BLK + 0x28] == b"ID"
    print("  Ensoniq volume: %s" % ("yes" if ens else "no - the ID mark is not at block 1"))
    if ens:
        label = "".join(chr(c) if 32 <= c < 127 else " " for c in data[BLK + 0x1F:BLK + 0x26])
        print("  label: %s" % label.strip())
        print("\nIt can go straight into a drive image:\n"
              "  python ensoniq_copy-CLAUDE.py <folder holding it> <DRIVE.hd> --write")
    else:
        print("\n  what came back at the first blocks:")
        for b in range(min(3, len(data) // BLK)):
            blk = data[b * BLK:(b + 1) * BLK]
            marks = []
            if blk[0x26:0x28] == b"ID":
                marks.append("ID at 0x26 (this is the volume block, it belongs at 1)")
            if blk[0x1C:0x1E] == b"OS":
                marks.append("OS at 0x1c (this is the OS block, it belongs at 2)")
            if not any(blk):
                marks.append("all zero")
            print("    block %d: %3d/512 bytes set%s"
                  % (b, sum(1 for c in blk if c), "  " + "; ".join(marks) if marks else ""))
        print("\nIf a mark above is one block early, the drive started at the disk's second\n"
              "sector; if block 0 and 1 are zero, the drive refused them and the volume block\n"
              "was lost. Either way the rest of the image may still be good.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
