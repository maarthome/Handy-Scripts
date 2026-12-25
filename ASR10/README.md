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
| `ensoniq_readfloppy-CLAUDE.py` | Read floppies into images |
| `ensoniq_probe-CLAUDE.py` | Check what an image or floppy contains |
| `ensoniq_fromdsk-CLAUDE.py` | Convert `.dsk` containers to `.img` |
| `ensoniq_copy-CLAUDE.py` | Copy floppy contents to a hard-disk image |
| `ensoniq_merge-CLAUDE.py` | Join split instruments into one file |
| `ensoniq_bank-CLAUDE.py`, `ensoniq_relink-CLAUDE.py` | Bank references: create and relink |
| `ensoniq_catalog-CLAUDE.py` | Catalogue of everything on the disks |
| `ensoniq_midi-CLAUDE.py` | Extract MIDI data |
| `ensoniq_mkdrive-CLAUDE.py`, `make-asr10-drive-CLAUDE.py` | Make and format a drive image |
| `*.bat` | Windows batch files (plain cmd window) for convert, catalogue and MIDI |

Roms, SCSI images and floppy images are never stored in this repository.
