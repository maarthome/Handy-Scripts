# Ensoniq Floppy Disks on a PC

*Reading them, converting them, and cataloguing them — EPS, EPS-16 Plus and ASR-10*

## What the problem was

Nothing was wrong with the drive, the disks, or SAMdisk. The images read perfectly. The
trouble was the **container**.

SAMdisk's default output is a CPC DSK file: the sector data wrapped in a 256-byte header
for every track, recording what it found there. That is the right thing to read into,
because it preserves the detail — but it is not a disk image. Renaming it to `.img`
changes the name, not the contents.

The ASR-10 wants plain sectors: 512 bytes each, one after another, nothing else. So the
emulator reads byte 0, expects a volume block, finds the words `EXTENDED CPC DSK File`,
and reports the image as unreadable.

One disk read this way — `CEES001` — came off the drive with 80 cylinders, 2 heads, 10
sectors a track and not one bad sector. It needed unwrapping, not re-reading.

Everything below does the unwrapping automatically, so the question does not arise again.

## Why a USB floppy drive is not enough

An Ensoniq high density disk holds 1600 KB in 20 sectors a track, where a PC disk holds
18. A USB floppy drive's controller chip only ever speaks PC format, so it cannot be told
otherwise, whatever software you put on top. A drive plugged into a motherboard's floppy
port is different: a real floppy disk controller can be told how many sectors a track has.
That is why this needs an older PC with an internal drive.

## What you need

| File | What it is | Where from |
| --- | --- | --- |
| `FdInstall.exe` | The fdrawcmd.sys driver, version 1.0.1.11. Lets software reach the floppy controller directly. Nothing works without it. | [simonowen.com/fdrawcmd](https://simonowen.com/fdrawcmd/FdInstall.exe) |
| `SAMdisk3812.zip` | SAMdisk 3.8.12, the reader. Windows 2000 or later. | [simonowen.com/samdisk](https://simonowen.com/samdisk/SAMdisk3812.zip) |
| the files in this zip | The batches, the Python tools and this guide. | — |

Windows XP will not negotiate TLS with most sites now, so it cannot fetch the first two
itself. Download them on a current machine and carry them over on a USB stick. Their
SHA-256 sums, to check the transfer:

```
76ef73ffb9bca0f6ad3d196b1de02dfe0d9e2d0ff5c0db4bcf3f0c259bf6646e  FdInstall.exe
1d55bb9307f48ce6288f75d6d9744ac2993898120cf3f7bcffaa6c7689387596  SAMdisk3812.zip
```

Install `FdInstall.exe` and reboot — the driver only loads at startup. Then put
`SAMdisk.exe` and everything from this zip in one folder, say `C:\ensoniq`.

Python is needed for the converting and cataloguing, but not for the reading. The reading
batch works without it and says so; with Python there, it also names each image after the
disk's own label and tells you whether the disk came off whole.

## 1. Reading floppies

```bat
cd C:\ensoniq
read-ensoniq-CLAUDE.bat
```

Put a disk in and press Enter. It reads the tracks, unwraps the container, and leaves a
plain `.img` the ASR-10 can use. Press Enter again for the next disk; type `q` to stop.
With Python present you need not type names at all — each image is called after the disk's
own volume label.

To name a disk yourself, or to read from another drive letter:

```bat
read-ensoniq-CLAUDE.bat AD-003
read-ensoniq-CLAUDE.bat AD-003 b:
```

Each disk is read in two passes. The first probes every track for how many sectors it
really holds; the second unwraps that into the plain `.img`. A disk takes a minute or
two, and noise from the drive is normal.

Only `.img` files are left in the folder:

```
Floppies\
    AD-003.img          ready for the ASR-10
    CEES001.img         ready for the ASR-10
    containers\
        AD-003.dsk      SAMdisk's own file, kept
        CEES001.dsk
```

The containers keep their `.dsk` name on purpose. They genuinely are containers, and
calling one `.img` is exactly what made a shelf of perfectly good reads look unreadable.
They are worth keeping rather than deleting: each records which sectors gave trouble,
and `ensoniq_merge-CLAUDE.py` can combine a second try of a disk that read badly. Delete
the folder once you are happy with the images.

## 2. Converting disks you have already read

For the images that came out as containers before this existed:

```bat
convert-ensoniq-CLAUDE.bat
convert-ensoniq-CLAUDE.bat M:\Hardware\Ensoniq\Floppies
```

This needs **no floppy drive, no SAMdisk and no driver** — only Python — so run it on
whichever machine holds the images. Double-click it to do the folder it sits in, or give
it a folder.

Afterwards the folder looks like this:

```
Floppies\
    AD-003-2-be-converted.img     the original, kept
    CEES-2-be-converted.dsk       the original, kept
    GoodAlready.img               untouched: already plain sectors
    converted\
        AD-003.img                ready for the ASR-10
        CEES.img                  ready for the ASR-10
```

So the converted images sit together in `converted`, under the names the originals had,
and every original is still there under a name that says what happened to it. **Nothing
is deleted and nothing is overwritten.** Once you are satisfied with the images you can
delete the `-2-be-converted` files yourself.

Files are chosen by what is inside them rather than by their name, so a container somebody
renamed to `.img` is still found, and an image that is already plain sectors is left
alone. Run it twice and the second run finds nothing to do.

Or without the batch:

```bash
python ensoniq_fromdsk-CLAUDE.py . --original-names
python ensoniq_fromdsk-CLAUDE.py . --by-label      # name images after the disk label instead
```

## 3. Cataloguing the collection

```bat
catalog-ensoniq-CLAUDE.bat
catalog-ensoniq-CLAUDE.bat M:\Hardware\Ensoniq\Floppies
```

This writes `CATALOG.md` and changes nothing else. It contains:

- a summary, naming anything that is not a readable volume and why
- **one section per disk** — its label, which machine wrote it, and every file on it with
  type, size and directory
- **a bank section** — every bank, and for each the disks it asks for, each marked
  *on the shelf* or *NOT on the shelf*
- a list of disks the banks want that are not in the collection
- instruments saved in parts across more than one disk

That bank section is the point of it. A bank holds no sounds — only up to eight
references, each naming a device, a disk by its seven-character label, and a path of file
numbers into that disk. So loading a bank calls for whichever floppies its instruments
were saved on, and the catalogue tells you which those are before you try.

Or directly:

```bash
python ensoniq_catalog-CLAUDE.py <folder>
python ensoniq_catalog-CLAUDE.py <folder> --text      # plain text instead of markdown
```

## 4. Getting the MIDI out of sequences and songs

```bat
midi-ensoniq-CLAUDE.bat
midi-ensoniq-CLAUDE.bat M:\Hardware\Ensoniq\Floppies
```

Writes standard MIDI files under a `midi` folder, one folder per disk. Reads only.

A **sequence** becomes one type 1 MIDI file, one MIDI track per Ensoniq track.

A **song** is not a single performance. It holds a step list, the sequences those steps
call, and the song's own tracks running the whole length. So a song gives you three
things:

```
LEMON MRNGUE.mid          the arrangement, flattened and ready to play
LEMON MRNGUE-parts/       each sequence on its own, to use separately
    01 SEQUENCE 01.mid
    03 SEQUENCE 03.mid
LEMON MRNGUE.txt          the step list in words
```

The flattened file is the one that plays: every step expanded, repeats unrolled, muted
tracks dropped, transposes applied, song tracks laid over the top, and a marker at each
step so the arrangement stays navigable. Type 1 rather than type 2 because almost no
sequencer reads type 2, and an arrangement you cannot open is no use.

What does not survive the trip: a sequence records no MIDI channel — that lives with the
instrument, not the sequence — so track n is written to channel n. `--channels 1,2,10,4`
and so on if you want otherwise. Tempo, time signature, note lengths, velocities, pitch
bend, mod wheel, sustain, volume, pan and program changes all come across.

The tool checks its own work. Each sequence's header states how many bars it is, and the
clocks in its tracks have to add up to that; where they do not, it says so, and where it
meets a message the published format does not describe it counts those too. On a real
ASR-10 disk here, 15 of 16 sequences matched their stated bar count exactly.

Or directly:

```bash
python3 ensoniq_midi-CLAUDE.py ~/floppies
python3 ensoniq_midi-CLAUDE.py AD-003.img -o ~/midi --channels 1,2,10,4,5,6,7,8
```

## Checking a read

The reading batch checks each image's size, because a short read is dangerous: the volume
block, the directory and the first files all sit at the start of the disk, so a truncated
image still mounts and lists correctly while a sample near the end is cut in half.

| Size of the `.img` | What it means |
| --- | --- |
| 1,638,400 bytes | A whole ASR-10 high density disk: 1600 KB, 3200 sectors. Good. |
| 819,200 bytes | A whole EPS double density disk: 800 KB, 1600 sectors. Good. |
| anything else | Tracks were missed. Read the disk again and keep both tries. |

Two tries of a marginal disk usually fail in different places, so each holds blocks the
other lost. Combine them:

```bash
python ensoniq_merge-CLAUDE.py try1.img try2.img -o AD-003.img
```

The merge reports what each try managed on its own against the merged total, so you can
judge whether another pass is worth it, and names any file still short.

## Back on the Pi

Copy the images over, then nothing changes from the usual routine:

```bash
cd ~/git/maarthome/Ensoniq-ASR-10-Emulator/tools
python3 ensoniq_probe-CLAUDE.py ~/floppies/AD-003.img
python3 ensoniq_copy-CLAUDE.py ~/floppies NEWDRIVE.hd --write
python3 ensoniq_relink-CLAUDE.py NEWDRIVE.hd --id 0 --write
```

The copy puts one directory on the drive per floppy and joins instruments that were split
across two disks into one file. The relink rewrites the bank references so banks load from
the drive instead of asking for floppies.

## If it will not work

| What you see | Usually means |
| --- | --- |
| Nothing at all when you double-click a batch | The matching `.py` file is not in the same folder. Both have to sit together. |
| `SAMdisk is not on the PATH` | `SAMdisk.exe` is not in the folder you ran it from. |
| Every sector fails | fdrawcmd.sys is not installed, or the machine was not rebooted since, or the drive is a USB one. |
| Reads, but the size is wrong | Worn or dirty disk. Read it again and merge the tries. |
| `Drive not found` | The floppy drive is disabled in the BIOS, or it is on `B:` rather than `A:`. |
| The ASR-10 rejects a `.img` | It is still a container. Run the converting batch over it. |

If SAMdisk refuses a particular disk, two other programs do the same job on Windows XP:
**OmniFlop**, which has Ensoniq formats built in, and **epslin**, which is open source and
written specifically for these disks.

## Appendix: the disk format

Useful if you ever have to configure a tool by hand — a floppy emulator, say.

| Property | ASR-10 high density |
| --- | --- |
| Encoding | MFM, 250 kbit/s, 300 rpm |
| Cylinders / heads | 80 / 2 |
| Sectors per track | 20, numbered from 0 (a PC disk has 18, numbered from 1) |
| Sector size | 512 bytes |
| Total | 3200 sectors, 1,638,400 bytes |
| EPS double density | 10 sectors a track, 1600 sectors, 819,200 bytes |

Inside the volume, block 1 carries the ID mark at offset 0x26 and the seven-character disk
label just before it, block 2 the OS block, blocks 3 and 4 the root directory of 39 entries
of 26 bytes each, and the file allocation table starts at block 5.

---

*The scripts here live in the `tools` folder of
[maarthome/Ensoniq-ASR-10-Emulator](https://github.com/maarthome/Ensoniq-ASR-10-Emulator),
branch `My_Changes`.*
