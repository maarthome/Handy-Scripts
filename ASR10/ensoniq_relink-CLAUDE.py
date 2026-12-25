#!/usr/bin/env python3
"""Points a drive's banks at the drive, so they stop asking for the floppies.

    python3 tools/ensoniq_relink-CLAUDE.py NEWDRIVE.hd --floppies ~/floppies --id 6
    python3 tools/ensoniq_relink-CLAUDE.py NEWDRIVE.hd --floppies ~/floppies --id 6 --write

A bank holds no instruments, only references: each names a device, a disk by its
7-character label, and the path of file numbers down to the file. Copying the floppies
onto a drive leaves those references pointing at the floppies, so the machine asks for
them by name.

This rewrites each reference that points at a floppy whose contents are now on the drive:
the device becomes the drive, the label becomes the drive's label, and the path becomes
the two numbers that reach the same file in its copied directory - the directory's number
in the root, then the file's number inside it.

    --id   the SCSI ID the drive is mounted on. A reference records the device, so the
           drive has to be on the ID it was relinked for. Device 0 is the floppy drive and
           1 to 8 are SCSI IDs 0 to 7.

A reference is left alone, and said to be, when the file it wants cannot be found on the
drive: a wrong reference is worse than one that asks for a floppy. Nothing is written
without --write.
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location(name.split("-")[0], os.path.join(HERE, name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = _load("ensoniq_copy-CLAUDE.py")
eb = _load("ensoniq_bank-CLAUDE.py")


def file_number(vol, dir_first, name, kind):
    """The number the machine gives a file in a directory: its place in the listing, from 1."""
    for n, e in enumerate(eb.numbered(vol, dir_first), 1):
        if ec.shown(bytes(e[2:14])) == name and e[1] == kind:
            return n
    return None


def root_dirs(vol):
    """Each directory in the root, by name, as (its file number, its first block)."""
    out = {}
    for n, e in enumerate(eb.numbered(vol, ec.ROOT_BLOCK), 1):
        if e[1] == ec.T_DIR:
            out[ec.shown(bytes(e[2:14]))] = (n, ec.be(e[18:22]))
    return out


def set_reference(data, track, fib_len, device, label, path):
    """Writes a reference back into a bank: the device, the label and the path, the label
    and the path interleaved a byte of each from +3 and +4, as they are stored."""
    off = 0x22 + track * fib_len
    data[off + 2] = device
    text = ec.ens_name(label)[:7]
    for i in range(7):
        data[off + 3 + 2 * i] = ord(text[i])
    depth = 12 if fib_len == 28 else 6
    for i in range(depth):
        data[off + 4 + 2 * i] = path[i] if i < len(path) else 0


def main():
    ap = argparse.ArgumentParser(description="Point a drive's banks at the drive itself.")
    ap.add_argument("image", help="the drive image")
    ap.add_argument("--floppies", required=True,
                    help="the folder of floppy images the banks were saved against")
    ap.add_argument("--id", type=int, required=True,
                    help="the SCSI ID the drive is mounted on (0-7)")
    ap.add_argument("--write", action="store_true", help="write the changes")
    a = ap.parse_args()
    a.image = os.path.expanduser(a.image)
    a.floppies = os.path.expanduser(a.floppies)
    if not 0 <= a.id <= 7 or a.id == 3:
        sys.exit("a drive sits on SCSI ID 0-7, and 3 is the machine itself")

    drive = ec.Volume(a.image, write=a.write)
    if not drive.is_ensoniq():
        sys.exit("%s is not an Ensoniq volume" % a.image)
    own_label = drive.label()
    device = a.id + 1                      # 0 is the floppy drive, 1-8 are SCSI 0-7

    floppies = {}                          # label -> its volume, to resolve the old paths
    for n in sorted(os.listdir(a.floppies)):
        if os.path.splitext(n)[1].lower() not in ec.RAW_EXT:
            continue
        fl = ec.Volume(os.path.join(a.floppies, n))
        if fl.is_ensoniq() and fl.label() not in floppies:
            floppies[fl.label()] = fl

    dirs = root_dirs(drive)
    print("drive    : %s, label %s, on SCSI %d (device byte %d)"
          % (a.image, own_label, a.id, device))
    print("floppies : %d in %s" % (len(floppies), a.floppies))
    print("%s\n" % ("writing" if a.write else "a dry run - nothing is written"))

    banks, changed, left = [], 0, 0
    eb.walk(drive, ec.ROOT_BLOCK, [], banks)
    for b in banks:
        blocks = drive.follow(b["first"], b["length"])
        data = bytearray(b"".join(drive.rb(x) for x in blocks))
        kind, fib_len = eb.machine(data)
        if not fib_len:
            print("bank %s: %s, left alone" % (b["name"], kind))
            continue
        mask = data[0x20]
        lines, touched = [], False
        for t in range(9):
            f = eb.fib(data, t, fib_len)
            if f is None:
                break
            who = "track %d" % (t + 1) if t < 8 else "song   "
            if (t < 8 and not (mask >> t) & 1) or f["copy"] or f["unset"] or not f["path"]:
                continue
            # A reference already pointing at this drive but at the wrong device is put
            # right, so running this again with the correct --id recovers from a wrong one.
            # Without that a mistyped ID could not be undone: the reference would no longer
            # look like a floppy reference and would be skipped for ever after.
            if f["device"] != 0 and f["label"] == own_label:
                if f["device"] == device:
                    continue                          # already right
                set_reference(data, t, fib_len, device, own_label, f["path"])
                lines.append("    %s  %-12s was SCSI %d  ->  SCSI %d, same path"
                             % (who, "(on this drive)", f["device"] - 1, a.id))
                touched = True
                changed += 1
                continue
            if f["device"] != 0:                      # another device: not ours to move
                continue
            # no label: the disk the bank is on, which is the directory it sits in here
            label = f["label"] or (b.get("in_dir", "") if f["own_disk"] else "")
            src = floppies.get(label)
            if src is None:
                lines.append("    %s  %s: that floppy is not in the folder"
                             % (who, label or "(no label, and not in a directory)"))
                left += 1
                continue
            got, why = eb.resolve(src, f["path"])
            if not got:
                lines.append("    %s  %s: %s" % (who, label, why))
                left += 1
                continue
            fkind, fname, _ = got
            if label not in dirs:
                lines.append("    %s  %s is not a directory on the drive" % (who, label))
                left += 1
                continue
            dnum, dblock = dirs[label]
            fnum = file_number(drive, dblock, fname, fkind)
            if fnum is None:
                lines.append("    %s  %s is not in %s on the drive" % (who, fname, label))
                left += 1
                continue
            lines.append("    %s  %-12s %s %s  ->  %s %d.%d"
                         % (who, fname, label + ("" if f["label"] else " (its own disk)"),
                            ".".join(str(n) for n in f["path"]),
                            own_label, dnum, fnum))
            set_reference(data, t, fib_len, device, own_label, [dnum, fnum])
            touched = True
            changed += 1
        if lines:
            print("bank %s   (at path %s)"
                  % (b["name"], ".".join(str(n) for n in b["at"])))
            for l in lines:
                print(l)
            print()
        if touched and a.write:
            for i, blk in enumerate(blocks):
                drive.wb(blk, bytes(data[i * ec.BLK:(i + 1) * ec.BLK]).ljust(ec.BLK, b"\0"))

    print("%s %d reference%s%s"
          % ("changed" if a.write else "would change", changed, "" if changed == 1 else "s",
             "" if not left else "; %d left alone" % left))
    if not a.write and changed:
        print("run again with --write")
    for fl in floppies.values():
        fl.close()
    drive.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
