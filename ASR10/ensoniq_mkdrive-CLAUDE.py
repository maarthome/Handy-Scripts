#!/usr/bin/env python3
"""Makes a formatted Ensoniq drive image, optionally with the OS copied onto it.

    python3 tools/ensoniq_mkdrive-CLAUDE.py NEWDRIVE.hd --mb 128 --label ASRHD \\
            --os ~/.lv2/asr10.lv2/floppies/asr10_os_v353.img

Formatting here writes what the machine's own format writes: the device block with the
label and the ID signature, an empty root directory, and a cleared allocation table with
the blocks it occupies marked in use. Block 0 is left blank, which is what the ASR-10's
format leaves, and block 2 is left alone.

That takes a moment rather than the long grind of formatting a large drive in the
emulator. What it cannot promise is that the machine will boot from it: the OS file is
copied across as a file, and whether that is all the machine needs is not something this
can verify. Format in the ASR-10 itself (COMMAND, SYSTEM-MIDI, FORMAT SCSI DRIVE, which
offers COPY OS TO SCSI DRIVE after) if a drive made here will not boot.

Refuses to touch a file that already exists, so an existing drive cannot be wiped by a
typo; delete or rename it first.
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("ec", os.path.join(HERE, "ensoniq_copy-CLAUDE.py"))
ec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ec)

# the operating system, by machine: 1 the EPS, 27 the EPS-16 Plus, 32 the ASR-10
OS_TYPES = (1, 27, 32)


def find_os(path):
    """The OS file on a floppy image, as (entry, blocks of data)."""
    fl = ec.Volume(path)
    if not fl.is_ensoniq():
        fl.close()
        return None, "not an Ensoniq floppy"
    for e in fl.dir_entries(ec.ROOT_BLOCK):
        if e[1] in OS_TYPES:
            blocks = fl.follow(ec.be(e[18:22]), ec.be(e[14:16]))
            data = [fl.rb(b) for b in blocks]
            fl.close()
            return (bytes(e), data), None
    names = ", ".join(ec.type_name(e[1]) for e in fl.dir_entries(ec.ROOT_BLOCK)
                      if e[1] not in (ec.T_FREE, ec.T_PARENT))
    fl.close()
    return None, "no OS file on it (it holds: %s)" % (names or "nothing")


def main():
    ap = argparse.ArgumentParser(description="Make a formatted Ensoniq drive image.")
    ap.add_argument("image", help="the drive image to create")
    ap.add_argument("--mb", type=int, default=128, help="size in megabytes (default 128)")
    ap.add_argument("--label", default="DISK000", help="disk label, 7 characters (DISK000)")
    ap.add_argument("--os", help="a floppy image to take the OS file from")
    ap.add_argument("--os-dir", help="a floppy folder: use the first image in it with an OS")
    a = ap.parse_args()
    a.image = os.path.expanduser(a.image)

    if os.path.exists(a.image):
        sys.exit("%s already exists - delete or rename it first" % a.image)
    if a.mb < 1 or a.mb > 8192:
        sys.exit("a drive is 1 to 8192 MB (the 24-bit table addresses no more)")

    if a.os_dir and not a.os:                       # find the OS floppy in a folder
        d = os.path.expanduser(a.os_dir)
        if not os.path.isdir(d):
            sys.exit("%s is not a folder" % d)
        # Several disks can carry something of an OS type, so they are ranked rather than
        # the first one taken: the ASR-10's own OS first, then the longest, which is the
        # real thing rather than a small file that happens to share a type.
        found = []
        for n in sorted(os.listdir(d)):
            if os.path.splitext(n)[1].lower() not in ec.RAW_EXT:
                continue
            got, _ = find_os(os.path.join(d, n))
            if got:
                entry, data = got
                found.append((entry[1] == 32, len(data), n, ec.shown(entry[2:14])))
        if not found:
            sys.exit("no floppy image in %s holds an OS file" % d)
        found.sort(reverse=True)
        if len(found) > 1:
            print("OS files found: %s" % ", ".join("%s on %s (%d blocks)" % (f[3], f[2], f[1])
                                                   for f in found))
        a.os = os.path.join(d, found[0][2])

    os_file, why = (None, None)
    if a.os:                                        # read it before creating anything
        os_file, why = find_os(os.path.expanduser(a.os))
        if not os_file:
            sys.exit("%s: %s" % (a.os, why))

    blocks = (a.mb * 1024 * 1024) // ec.BLK
    first_data = ec.format_volume(a.image, blocks, a.label)
    print("made %s" % a.image)
    print("     %d MB, %d blocks, table at %d..%d, label %s"
          % (a.mb, blocks, ec.FAT_START, first_data - 1, ec.ens_name(a.label).strip()))

    if os_file:
        entry, data = os_file
        v = ec.Volume(a.image, write=True)
        dst = v.alloc(len(data))
        for d, blk in zip(dst, data):
            v.write = True
            v.wb(d, blk)
        v.chain(dst[0], dst)
        v.put_entry(ec.ROOT_BLOCK, 0,
                    ec.moved_entry(entry, len(dst), ec.contiguous_from(dst), dst[0]))
        v.flush_fat()
        print("     copied %s (%s, %d blocks) from %s"
              % (ec.shown(entry[2:14]), ec.type_name(entry[1]), len(data), os.path.basename(a.os)))
        print("     whether it boots from this is for the machine to say")
        v.close()

    v = ec.Volume(a.image)
    print("     %d blocks free, %d of %d directory slots free"
          % (v.free_blocks(), ec.DIR_ENTRIES - len(v.names_in(ec.ROOT_BLOCK)), ec.DIR_ENTRIES))
    v.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
