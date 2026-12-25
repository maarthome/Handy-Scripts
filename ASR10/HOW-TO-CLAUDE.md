# Putting an ASR-10 floppy library on a SCSI drive

Tools for working on Ensoniq disk images from a PC or a Pi. They need Python 3.8 or
newer and nothing else. On Windows use `python`, on the Pi `python3`.

Keep them all in one folder: some call the others.

## The short version

One command makes the drive, puts the OS on it and copies the whole floppy library:

    python make-asr10-drive-CLAUDE.py D:\floppies D:\scsi --name NEWDRIVE --mb 150 --copy

Then point the banks at the drive instead of at the floppies, with the SCSI ID the drive
will be mounted on:

    python ensoniq_relink-CLAUDE.py D:\scsi\NEWDRIVE.hd --floppies D:\floppies --id 6
    python ensoniq_relink-CLAUDE.py D:\scsi\NEWDRIVE.hd --floppies D:\floppies --id 6 --write

Mount it on that ID and the instruments, banks and songs load from the drive.

## The order matters

1. **Make the drive with the OS on it.** The OS has to go on before anything else. The
   ASR-10's own COPY OS TO SCSI DRIVE takes root slot 0 and overwrites whatever directory
   is already there, so a library copied first loses its first disk.
2. **Copy the library.** One directory per floppy, named after the floppy's disk label.
   An instrument split across two disks is joined into one file as this happens.
3. **Relink the banks.** Last, because joining and copying decide the file numbers that
   the rewritten references point at.

## What each tool does

**make-asr10-drive-CLAUDE.py** - makes a formatted drive with the OS on it, asking for the
name and the size. Its two arguments are the floppy folder to take the OS from and the
folder to write the drive into. `--copy` also copies the library.

**ensoniq_copy-CLAUDE.py** - copies floppies into a drive, one directory each. Writes
nothing without `--write`: the default prints what is on the drive, what each floppy would
add, and whether it fits. Each floppy lands once; one already there is skipped.

**ensoniq_relink-CLAUDE.py** - rewrites the banks' references so they name the drive
instead of the floppies. Needs `--id`, the SCSI ID the drive is mounted on, and the drive
has to stay on it. Writes nothing without `--write`. A reference it cannot resolve is left
alone and reported.

**ensoniq_bank-CLAUDE.py** - shows what the banks on a volume are asking for: the disk, the
device and the file each track wants. Read-only. `--floppies DIR` also says which of those
disks are in a folder.

**ensoniq_probe-CLAUDE.py** - prints a volume's structure: the system blocks, every
directory entry, which early blocks are written. Read-only.

**ensoniq_mkdrive-CLAUDE.py** - the drive maker on its own, if you want it without the
questions.

Run `python <tool> --help` for the options.

## Things worth knowing

**Nothing writes without `--write`.** Read the dry run first; it has caught real mistakes.

**The SCSI ID is recorded in the bank.** Relink for the ID you will actually mount on. If
you get it wrong, run it again with the right one - that is recovered now.

**39 entries per directory.** A drive's root holds 39 things, so about 39 floppies however
big the drive is. The OS counts as one of them but gets no file number.

**A split instrument** - one too big for a floppy, saved in parts - is joined into a single
file on the drive, which is what the machine would have written had it been saved to a
drive. Use `--no-join-parts` to keep the parts as they were.

**Formatting is instant here**; the emulator writes every block, which is why it is slow in
the app. If a drive made here will not boot, format it in the ASR-10 itself: COMMAND,
SYSTEM-MIDI, FORMAT SCSI DRIVE, which offers COPY OS TO SCSI DRIVE afterwards. That
command only appears when the machine booted from a floppy.

## Checking it

    python test_ensoniq_copy-CLAUDE.py
    python test_ensoniq_bank-CLAUDE.py
    python test_ensoniq_relink-CLAUDE.py
    python test_tools_run-CLAUDE.py

These build their own disk images in a temporary folder and read them back; they touch
nothing of yours. Worth running once on a new machine before pointing anything at a drive
you care about.

## Reading real Ensoniq floppies on a PC with an internal floppy drive

A USB floppy drive cannot do this properly: its controller only ever speaks PC format,
18 sectors a track, where an Ensoniq HD disk has 20. A drive on a real floppy disk
controller can be told how many sectors a track holds, which is the whole trick. Any PC
with a built-in 3.5" drive will do, Windows XP included.

What you need, both from simonowen.com:

- **fdrawcmd.sys** - the driver that lets software reach the floppy controller directly.
  Nothing works without it.
- **SAMdisk** - the reader. Works on Windows 2000 and later.

An XP machine will not negotiate TLS with most sites now, so download both on a current
machine and carry them over on a USB stick.

Then, in the folder holding `read-ensoniq-CLAUDE.bat` and `SAMdisk.exe`:

    read-ensoniq-CLAUDE.bat AD-003          one disk, saved as AD-003.img
    read-ensoniq-CLAUDE.bat AD-003 b:       the same, from drive B:
    read-ensoniq-CLAUDE.bat                 asks for each disk in turn, for a whole stack

It reads in two passes. The first probes every track to find how many sectors it really
has and writes a `.dsk`, which records per-track detail including anything that gave
trouble. The second flattens that into a plain `.img`. It then checks the size: 1,638,400
bytes is a whole ASR-10 HD disk, 819,200 a whole EPS double density one. Anything else
means tracks were missed - read the disk again and combine the tries with
`ensoniq_merge-CLAUDE.py`.

Carry the `.img` files back to the Pi, then they go on a drive image as usual:

    python3 ensoniq_probe-CLAUDE.py AD-003.img
    python3 ensoniq_copy-CLAUDE.py <folder of images> NEWDRIVE.hd --write
    python3 ensoniq_relink-CLAUDE.py NEWDRIVE.hd --id 0 --write

If SAMdisk gives trouble on a particular disk, two others are known to work on XP:
**OmniFlop**, which has Ensoniq formats built in, and **epslin**, which is open source and
purpose-built for these disks.
