#!/usr/bin/env python3
"""Makes a formatted ASR-10 SCSI drive image with the OS on it, asking for the name and the
size. Runs anywhere Python 3.8 does, Windows included.

    python make-asr10-drive-CLAUDE.py D:\\floppies D:\\scsi
    python make-asr10-drive-CLAUDE.py ~/.lv2/asr10.lv2/floppies ~/.lv2/asr10.lv2/scsi
    python make-asr10-drive-CLAUDE.py FLOPPIES SCSI --name NEWDRIVE --mb 150

The first folder is read: the OS is taken from the floppy image in it that carries one.
The second is where the drive is written. Give neither and the plug-in's own folders are
looked for.

The OS always goes on. It has to be there before any library is copied, because the
ASR-10's COPY OS TO SCSI DRIVE takes root slot 0 and overwrites whatever directory is in
it. Whether the machine boots from a drive whose OS arrived as a file copy is for the
machine to say; if it will not, format it with the ASR-10's own FORMAT SCSI DRIVE, which
offers COPY OS TO SCSI DRIVE after.

Refuses to overwrite a drive that already exists.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MKDRIVE = os.path.join(HERE, "ensoniq_mkdrive-CLAUDE.py")
COPY = os.path.join(HERE, "ensoniq_copy-CLAUDE.py")

# where the plug-in keeps its folders, per device
BUNDLES = [os.path.join(os.path.expanduser("~"), ".lv2", "asr10.lv2"),
           os.path.join("/usr", "local", "lib", "lv2", "asr10.lv2"),
           os.path.join("/usr", "lib", "lv2", "asr10.lv2"),
           os.path.join(os.path.expanduser("~"), "ASR10-Library")]


def find_bundle():
    for b in BUNDLES:
        if os.path.isdir(os.path.join(b, "scsi")) and os.path.isdir(os.path.join(b, "floppies")):
            return b
    return None


def ask(prompt, default):
    try:
        got = input("%s [%s]: " % (prompt, default)).strip()
    except EOFError:
        got = ""
    return got or str(default)


def main():
    ap = argparse.ArgumentParser(
        description="Make a formatted ASR-10 drive image with the OS on it.",
        epilog="Put the OS on first and the library second, never the other way round.")
    ap.add_argument("floppies", nargs="?", help="folder of floppy images, to take the OS from")
    ap.add_argument("scsi", nargs="?", help="folder to write the drive into")
    ap.add_argument("--name", help="the drive's name; .hd is added if no extension is given")
    ap.add_argument("--mb", type=int, help="size in megabytes, 50 to 2048")
    ap.add_argument("--label", help="the 7-character disk label (default: from the name)")
    ap.add_argument("--copy", action="store_true",
                    help="also copy the whole floppy folder onto it once it is made")
    a = ap.parse_args()

    floppies, scsi = a.floppies, a.scsi
    if not floppies or not scsi:
        b = find_bundle()
        if not b:
            sys.exit("Give the floppy folder and the drive folder, for example:\n"
                     "  python %s D:\\\\floppies D:\\\\scsi" % os.path.basename(__file__))
        floppies = floppies or os.path.join(b, "floppies")
        scsi = scsi or os.path.join(b, "scsi")
    floppies, scsi = os.path.expanduser(floppies), os.path.expanduser(scsi)
    for d, what in ((floppies, "floppy"), (scsi, "drive")):
        if not os.path.isdir(d):
            sys.exit("%s is not a folder (the %s folder)" % (d, what))
    print("floppies : %s" % floppies)
    print("drives   : %s\n" % scsi)

    name = a.name or ask("Name of the new drive", "NEWDRIVE")
    if not os.path.splitext(name)[1]:
        name += ".hd"                      # always a hard disk, and the name says so
    size = a.mb
    if size is None:
        got = ask("Size in MB, 50 to 2048", 150)
        if not got.isdigit():
            sys.exit("The size must be a whole number of MB")
        size = int(got)
    if not 50 <= size <= 2048:
        sys.exit("The size must be between 50 and 2048 MB")

    label = a.label or os.path.splitext(os.path.basename(name))[0].upper()[:7]
    target = os.path.join(scsi, name)
    if os.path.exists(target):
        sys.exit("%s already exists - delete or rename it first" % target)

    print()
    r = subprocess.run([sys.executable, MKDRIVE, target, "--mb", str(size),
                        "--label", label, "--os-dir", floppies])
    if r.returncode:
        return r.returncode

    if a.copy:
        print()
        r = subprocess.run([sys.executable, COPY, floppies, target, "--write"])
        if r.returncode:
            return r.returncode
    else:
        print("\nMount it from the SCSI page. To put the floppy library on it:")
        print('  python "%s" "%s" "%s" --write' % (COPY, floppies, target))
    return 0


if __name__ == "__main__":
    sys.exit(main())
