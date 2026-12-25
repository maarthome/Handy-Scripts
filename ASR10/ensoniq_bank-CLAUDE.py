#!/usr/bin/env python3
"""Shows what the banks on a volume are asking for: which disk, on which device, and by
which path. Read-only - it opens the image for reading and writes nothing.

    python3 tools/ensoniq_bank-CLAUDE.py ~/.lv2/asr10.lv2/scsi/NEWDRIVE.hd
    python3 tools/ensoniq_bank-CLAUDE.py NEWDRIVE.hd --raw        # with the bytes as well

A bank does not hold its instruments, only references to up to eight of them (and
optionally a song). Each reference names a device, a disk by its 7-character label, and a
path - the chain of file numbers from that disk's root directory down to the file. So a
bank copied to a drive still asks for the floppies it was saved against, until those
references are rewritten.

The layout below is as documented by Thoralt Franz ("The Ensoniq EPS/EPS16+/ASR-10 Bank
Format") and as implemented in his EnsoniqFS; this is a fresh reading of a volume, not a
port of that code.

    bank   4-7    machine ID, little-endian: 0x0000c034 ASR-10, 0x000020a8 EPS-16 Plus,
                  second byte 0xff an EPS
           0x20   which of the eight tracks hold an instrument, one bit each
           0x22   the file information blocks start, one per track,
                  28 bytes each on the ASR-10, 16 on the others

    block  +0x00  flags; 0x80 marks the instrument as a copy
           +0x02  device: 0 the floppy drive, otherwise a SCSI device
           +0x03  the disk label, 7 characters, every other byte
           +0x04  the path, one file number every other byte, ending at a zero
                  (up to 12 deep on the ASR-10, 6 on the others)
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("ec", os.path.join(HERE, "ensoniq_copy-CLAUDE.py"))
ec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ec)

BANK_TYPES = (4, 23, 30)
# The operating system is not a loadable file, so the machine gives it no file number and a
# path counts past it. On a disk carrying one - an OS disk - every number after it shifts.
OS_TYPES = (1, 27, 32)


def numbered(vol, dir_first):
    """The files of a directory in the order the machine numbers them, from 1."""
    return [e for e in vol.dir_entries(dir_first)
            if e[1] not in (ec.T_FREE, ec.T_PARENT) and e[1] not in OS_TYPES]
ASR, EPS16, EPS, UNKNOWN = "ASR-10", "EPS-16 Plus", "EPS", "unknown"


def machine(data):
    v = int.from_bytes(data[4:8], "little")
    if v == 0x0000C034:
        return ASR, 28
    if v == 0x000020A8:
        return EPS16, 16
    if (v & 0x00FF0000) == 0x00FF0000:
        return EPS, 16
    return "%s (machine ID 0x%08X)" % (UNKNOWN, v), 0


def fib(data, track, fib_len):
    off = 0x22 + track * fib_len
    if off + fib_len > len(data):
        return None
    b = data[off:off + fib_len]
    # 0xff marks a field as unset. A track that was never filled in still holds whatever was
    # in those bytes before, so reading it as a reference invents a disk that is not wanted.
    unset = b[2] == 0xFF or b[3] == 0xFF
    # A reference with no label at all names the disk the bank itself is on, rather than
    # naming nothing: an EPS-16 Plus bank points at its own disk's files that way.
    own_disk = not unset and all(b[3 + 2 * i] in (0, 0x20) for i in range(7))
    label = "".join(chr(b[3 + 2 * i]) if 32 <= b[3 + 2 * i] < 127 else " "
                    for i in range(7)).strip()
    depth = 12 if fib_len == 28 else 6
    # The machine knows where a path ends by walking it: every entry but the last is a
    # directory. So nothing marks the end in the file, and what follows the real entries is
    # whatever was there before - 0xff in one bank, 0xf4 in another. A directory holds 39
    # entries, so any number above that is not a slot and the path has already ended.
    path = []
    for i in range(depth):
        n = b[4 + 2 * i]
        if n == 0 or n > ec.DIR_ENTRIES:
            break
        path.append(n)
    return {"raw": b, "flags": b[0], "copy": bool(b[0] & 0x80), "unset": unset,
            "own_disk": own_disk, "device": b[2], "label": "" if unset else label,
            "path": [] if unset else path}


def device_text(d):
    """Device 0 is the floppy drive; 1 to 8 are SCSI IDs 0 to 7. Confirmed against a bank
    that references its own drive by that drive's label and ID."""
    if d == 0xFF:
        return "not set"
    if d == 0:
        return "floppy"
    if 1 <= d <= 8:
        return "SCSI %d" % (d - 1)
    return "device %d" % d


def resolve(vol, path):
    """Walks a path of file numbers from a volume's root.

    The numbers are the file numbers the machine shows in LOAD mode: positions in the
    directory's listing counted from 1, not block numbers and not raw slot indices. Nothing
    marks the end of the path, so the walk stops at the first entry that is not a directory -
    which is what the reference points at. Anything after that in the bank is stale.

    Returns (type, name, how many numbers were used) or None with a reason."""
    cur = ec.ROOT_BLOCK
    for i, n in enumerate(path):
        files = numbered(vol, cur)
        if n < 1 or n > len(files):
            return None, "wants file %d of %d" % (n, len(files))
        e = files[n - 1]
        kind, name = e[1], ec.shown(e[2:14])
        if kind != ec.T_DIR:
            return (kind, name, i + 1), None
        cur = ec.be(e[18:22])
    return (ec.T_DIR, name, len(path)), None


def read_file(vol, entry):
    blocks = vol.follow(entry.first if hasattr(entry, "first") else entry["first"],
                        entry.length if hasattr(entry, "length") else entry["length"])
    return b"".join(vol.rb(b) for b in blocks)


def walk(vol, dir_first, prefix, out, depth=0, in_dir="", in_block=ec.ROOT_BLOCK):
    """Every bank on the volume, with the path of file numbers that leads to it."""
    if depth > 8:
        return
    for i, e in enumerate(vol.dir_entries(dir_first)):
        kind = e[1]
        if kind in (ec.T_FREE, ec.T_PARENT):
            continue
        name = ec.shown(e[2:14])
        first, length = ec.be(e[18:22]), ec.be(e[14:16])
        if kind == ec.T_DIR:
            walk(vol, first, prefix + [i], out, depth + 1, name, dir_first)
        elif kind in BANK_TYPES:
            out.append({"name": name, "type": kind, "first": first, "length": length,
                        "at": prefix + [i], "in_dir": in_dir, "in_block": in_block})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--raw", action="store_true", help="also print each block's bytes")
    ap.add_argument("--floppies", help="a floppy folder: say which wanted disks are in it")
    a = ap.parse_args()
    a.image = os.path.expanduser(a.image)

    vol = ec.Volume(a.image)
    if not vol.is_ensoniq():
        sys.exit("%s is not an Ensoniq volume" % a.image)
    print("volume : %s" % a.image)
    print("         label %s, %d blocks\n" % (vol.label() or "-", vol.total))

    own_label = vol.label()
    by_label = {}
    if a.floppies:
        for n in sorted(os.listdir(os.path.expanduser(a.floppies))):
            if os.path.splitext(n)[1].lower() not in ec.RAW_EXT:
                continue
            fl = ec.Volume(os.path.join(os.path.expanduser(a.floppies), n))
            if fl.is_ensoniq() and fl.label() not in by_label:
                by_label[fl.label()] = fl
    banks = []
    walk(vol, ec.ROOT_BLOCK, [], banks)
    if not banks:
        print("no bank files on it")
        return 0

    wanted = {}
    for b in banks:
        print("bank %s   (%s, at path %s)"
              % (b["name"], ec.type_name(b["type"]), ".".join(str(n) for n in b["at"])))
        data = b"".join(vol.rb(x) for x in vol.follow(b["first"], b["length"]))
        needs = {}
        kind, fib_len = machine(data)
        mask = data[0x20] if len(data) > 0x20 else 0
        print("    made by %s, tracks in use 0x%02X" % (kind, mask))
        if not fib_len:
            print("    cannot read its references without knowing the machine")
            continue
        for t in range(9):                      # eight instruments, then the song
            f = fib(data, t, fib_len)
            if f is None:
                break
            who = "track %d" % (t + 1) if t < 8 else "song    "
            if t < 8 and not (mask >> t) & 1:   # the bank does not use this track
                continue
            if f["copy"]:
                # a copy of an instrument already in the bank, not something loaded from a
                # disk: whatever is in its label and path bytes is left over and means nothing
                print("    %s  a copy of another track, nothing to load" % who)
                continue
            if f["unset"]:
                print("    %s  (no reference set)" % who)
                continue
            print("    %s  %-14s %-16s path %s"
                  % (who, f["label"] or ("(this disk)" if f["own_disk"] else "-"),
                     device_text(f["device"]),
                     ".".join(str(n) for n in f["path"]) or "-"))
            if a.raw:
                print("             %s" % " ".join("%02x" % c for c in f["raw"]))
            if f["label"] and f["path"]:
                target = vol if f["label"] == own_label else by_label.get(f["label"])
                if target is not None:
                    got, why = resolve(target, f["path"])
                    if got:
                        kind, name, used = got
                        extra = "" if used == len(f["path"]) else \
                            "  (the remaining %d number%s are stale)" % (
                                len(f["path"]) - used, "" if len(f["path"]) - used == 1 else "s")
                        print("             -> %s %s%s" % (ec.type_name(kind), name, extra))
                    else:
                        print("             -> does not resolve: %s" % why)
            if f["label"]:
                wanted.setdefault(f["label"], set()).add(device_text(f["device"]))
                needs.setdefault((f["label"], device_text(f["device"])), []).append(
                    "the song" if t == 8 else str(t + 1))
        if len(needs) > 1:
            print("    this bank needs %d disks:" % len(needs))
            for (label, dev), tracks in sorted(needs.items()):
                print("        %-10s %-10s for %s" % (label, dev, ", ".join(tracks)))
        print()

    print("the disks these banks ask for:")
    have = {}
    if a.floppies:
        for n in sorted(os.listdir(os.path.expanduser(a.floppies))):
            if os.path.splitext(n)[1].lower() not in ec.RAW_EXT:
                continue
            fl = ec.Volume(os.path.join(os.path.expanduser(a.floppies), n))
            if fl.is_ensoniq():
                have.setdefault(fl.label(), []).append(n)
            fl.close()
    for label in sorted(wanted):
        where = ", ".join(sorted(wanted[label]))
        if not a.floppies:
            print("    %-10s %s" % (label, where))
        elif label in have:
            print("    %-10s %-22s in the folder as %s" % (label, where, ", ".join(have[label])))
        else:
            print("    %-10s %-22s NOT in the folder" % (label, where))
    if a.floppies:
        missing = [l for l in wanted if l not in have]
        print("\n%d of %d wanted disks are in %s%s"
              % (len(wanted) - len(missing), len(wanted), a.floppies,
                 "" if not missing else "; missing: " + ", ".join(sorted(missing))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
