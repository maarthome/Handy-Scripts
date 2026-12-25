# ASR10

Tools for Ensoniq ASR-10 floppy disks and disk images (taken from the `tools` folder of
`maarthome/Ensoniq-ASR-10-Emulator`, branch `My_Changes`). They need Python 3.8 or newer and nothing
else. On Windows use `python`, on the Pi `python3`. **Keep all files in this one folder: some scripts call
the others.**

| File | Purpose |
|------|---------|
| `Ensoniq Floppy Disks on a PC.docx` | Three-page procedure for the old PC that reads the floppies (print or put on the USB stick) |
| `READING-FLOPPIES-CLAUDE.md` | The same procedure as text |
| `HOW-TO-CLAUDE.md` | Putting an ASR-10 floppy library on a SCSI drive |
| `ensoniq_readfloppy-CLAUDE.py` | Read a floppy drive, sector by sector, into an image file |
| `ensoniq_merge-CLAUDE.py` | Merge several partial reads of the same floppy into one image |
| `ensoniq_fromdsk-CLAUDE.py` | Turn a SAMdisk `.dsk` into a plain image |
| `ensoniq_probe-CLAUDE.py` | Print the structure of a volume (read-only) |
| `ensoniq_catalog-CLAUDE.py` | Catalogue a shelf of floppy images: what is on each disk and what each bank needs |
| `ensoniq_bank-CLAUDE.py` | Show what the banks ask for: which disk, device and path (read-only) |
| `ensoniq_relink-CLAUDE.py` | Point a drive's banks at the drive so they stop asking for floppies |
| `ensoniq_copy-CLAUDE.py` | Copy whole floppies into a hard-disk image, one directory per floppy |
| `ensoniq_mkdrive-CLAUDE.py` | Make a formatted drive image, optionally with the OS copied on |
| `make-asr10-drive-CLAUDE.py` | Make a formatted SCSI drive image with the OS on it, asking for name and size |
| `ensoniq_midi-CLAUDE.py` | Turn Ensoniq sequences and songs into standard MIDI files |
| `read-ensoniq-CLAUDE.bat`, `convert-ensoniq-CLAUDE.bat`, `catalog-ensoniq-CLAUDE.bat`, `midi-ensoniq-CLAUDE.bat` | Windows batch files (plain cmd window) for reading, converting, cataloguing and MIDI extraction |

Roms, SCSI images and floppy images are never stored in this repository.
