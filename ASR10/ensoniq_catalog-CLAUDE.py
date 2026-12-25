#!/usr/bin/env python3
"""Catalogues a shelf of Ensoniq floppy images: what is on each disk, and what each bank
needs.

    python3 ensoniq_catalog-CLAUDE.py ~/floppies
    python3 ensoniq_catalog-CLAUDE.py ~/floppies -o CATALOG.md
    python3 ensoniq_catalog-CLAUDE.py ~/floppies --text

Read-only: it opens every image for reading and writes nothing but the report.

A bank holds no sounds. It holds up to eight references, each naming a device, a disk by
its seven-character label, and a path of file numbers into that disk. So loading a bank
asks for whichever floppies its instruments were saved on - which is why a bank copied to
a hard disk still calls for floppies until the references are rewritten.

The report has three parts:

  * a summary, naming anything that is not a readable volume
  * one section per disk: its label and every file on it
  * a bank section: every bank, the disks it asks for, and whether each of those disks is
    on the shelf - so a bank that cannot be satisfied is visible before you load it
"""
import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, mod):
    spec = importlib.util.spec_from_file_location(mod, os.path.join(HERE, name))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ec = _load("ensoniq_copy-CLAUDE.py", "ec")
eb = _load("ensoniq_bank-CLAUDE.py", "eb")
em = _load("ensoniq_midi-CLAUDE.py", "em")

# Which machine wrote a disk, judged by the file types on it: each generation added its
# own codes for banks, songs and effects.
BY_MACHINE = {"ASR-10": (28, 29, 30, 32, 33), "EPS-16 Plus": (23, 24, 25, 26, 27),
              "EPS": (4, 5, 6)}
CONTAINER = (b"EXTENDED CPC DSK File", b"MV - CPC")


def machine_of(types):
    for name, codes in BY_MACHINE.items():
        if any(t in types for t in codes):
            return name
    return "EPS or unknown"


def gather(paths):
    """Opens every image. Returns the disks read, and the files that could not be."""
    disks, bad = [], []
    for path in paths:
        try:
            with open(path, "rb") as f:
                head = f.read(24)
        except OSError as e:
            bad.append((path, str(e)))
            continue
        if any(head.startswith(c) for c in CONTAINER):
            bad.append((path, "a SAMdisk container, not a plain image - unwrap it with "
                              "ensoniq_fromdsk-CLAUDE.py"))
            continue
        try:
            vol = ec.Volume(path)
        except Exception as e:
            bad.append((path, str(e)))
            continue
        if not vol.is_ensoniq():
            vol.close()
            bad.append((path, "no ID mark at block 1, so not an Ensoniq volume"))
            continue
        files = ec.all_files(vol)
        # A song file carries its sequences inside it - they are not directory entries,
        # so no listing shows them, which is why a song can play a sequence that appears
        # to be nowhere on the disk. Look inside and name them.
        inner = {}
        for f in em.seq_files(vol):
            if f["type"] not in em.SONG_TYPES:
                continue
            try:
                blob = b"".join(vol.rb(x) for x in vol.follow(f["first"], f["length"]))
                seqs, steps, _ = em.song_sequences(blob, em.SONG_TYPES[f["type"]] == "plus")
                inner[f["name"]] = ([(n, sq["name"], sq["bars"]) for n, sq in sorted(seqs.items())],
                                    len(steps))
            except Exception:
                pass
        banks = []
        eb.walk(vol, ec.ROOT_BLOCK, [], banks)
        for b in banks:
            data = b"".join(vol.rb(x) for x in vol.follow(b["first"], b["length"]))
            kind, fib_len = eb.machine(data)
            b["machine"] = kind
            b["wants"] = []
            if not fib_len:
                continue
            mask = int.from_bytes(data[0x20:0x22], "big")
            for track in range(9):
                # Bit 8 is the song that sits beside the eight instruments.
                if track < 8 and not (mask & (0x8000 >> track)):
                    continue
                f = eb.fib(data, track, fib_len)
                if not f or f["unset"] or f["copy"] or not f["path"]:
                    continue
                b["wants"].append({"track": track, "device": f["device"],
                                   "label": f["label"], "own": f["own_disk"],
                                   "path": f["path"]})
        disks.append({"path": path, "label": vol.label(), "blocks": vol.total,
                      "files": files, "banks": banks, "inner": inner,
                      "machine": machine_of(set(f["type"] for f in files))})
        vol.close()
    return disks, bad


def images_in(targets):
    out = []
    for t in targets:
        if os.path.isdir(t):
            for n in sorted(os.listdir(t)):
                p = os.path.join(t, n)
                if os.path.isfile(p) and os.path.splitext(n)[1].lower() in ec.RAW_EXT:
                    out.append(p)
        elif os.path.isfile(t):
            out.append(t)
        else:
            sys.exit("there is no %s" % t)
    return out


def report(disks, bad, md):
    """Builds the report. `md` picks markdown over plain text."""
    H1 = "# " if md else ""
    H2 = "## " if md else ""
    L = []
    w = L.append
    rule = (lambda: w("")) if md else (lambda: w("-" * 72))

    on_shelf = {}
    for d in disks:
        on_shelf.setdefault(d["label"].upper(), []).append(d)

    w(H1 + "Ensoniq floppy catalogue")
    w("")
    total_files = sum(len(d["files"]) for d in disks)
    total_banks = sum(len(d["banks"]) for d in disks)
    w("%d disk(s) read, %d file(s), %d bank(s)." % (len(disks), total_files, total_banks))
    if bad:
        w("")
        w("%d file(s) could not be read:" % len(bad))
        for p, why in bad:
            w("%s %s - %s" % ("-" if md else "   ", os.path.basename(p), why))
    w("")

    # --- what is on each disk ------------------------------------------------
    rule()
    w(H2 + "What is on each disk")
    w("")
    for d in sorted(disks, key=lambda x: (x["label"], x["path"])):
        w(("### " if md else "") + "%s  (%s)" % (d["label"] or "no label",
                                                 os.path.basename(d["path"])))
        w("")
        w("%s, %d blocks, %d file(s)" % (d["machine"], d["blocks"], len(d["files"])))
        w("")
        # One file to a line in a fenced block. A pipe table is a GitHub extension that
        # plenty of markdown readers show as raw pipes, while a fenced block is core
        # markdown: it renders everywhere and stays lined up unrendered as well.
        if md:
            w("```")
        for f in sorted(d["files"], key=lambda x: (x["dir"], x["name"])):
            part = " (part %d)" % f["index"] if f["index"] else ""
            where = "" if f["dir"] in ("", "root") else "   in " + f["dir"]
            w("%s%-14s %-14s %5d blocks%s"
              % ("" if md else "   ", f["name"] + part, ec.type_name(f["type"]),
                 f["length"], where))
        if md:
            w("```")
        w("")
        for song, (seqs, nsteps) in sorted(d.get("inner", {}).items()):
            if not seqs:
                continue
            w("The song %s holds %d sequence(s) of its own, in %d step(s). They are not "
              "files on the disk, so nothing else lists them, but they load and play "
              "with the song:" % (song, len(seqs), nsteps))
            w("")
            if md:
                w("```")
            for num, nm, bars in seqs:
                w("%s%-12s  %2d  %3d bars" % ("" if md else "   ", nm, num, bars))
            if md:
                w("```")
            w("")

    # --- banks and the disks they need --------------------------------------
    rule()
    w(H2 + "Banks, and the disks each one needs")
    w("")
    w("A bank holds references, not sounds. Every disk listed under a bank has to be "
      "available when that bank is loaded.")
    w("")
    missing = {}
    any_bank = False
    for d in sorted(disks, key=lambda x: (x["label"], x["path"])):
        if not d["banks"]:
            continue
        any_bank = True
        w(("### " if md else "") + "%s" % (d["label"] or os.path.basename(d["path"])))
        w("")
        for b in d["banks"]:
            where = (b["in_dir"] + "/") if b["in_dir"] else ""
            w(("**%s%s**" % (where, b["name"])) if md else ("   %s%s" % (where, b["name"])))
            w("")
            if not b["wants"]:
                w("%s no references on it, or every track is a copy" % ("- " if md else "      "))
                w("")
                continue
            seen = []
            for ref in b["wants"]:
                lab = d["label"] if ref["own"] else ref["label"]
                key = (lab.upper(), ref["device"])
                if key in seen:
                    continue
                seen.append(key)
                here = lab.upper() in on_shelf
                mark = "on the shelf" if here else "NOT on the shelf"
                if not here and lab:
                    missing.setdefault(lab.upper(), []).append("%s / %s" % (d["label"], b["name"]))
                note = " (its own disk)" if ref["own"] else ""
                w("%s%s on %s%s - %s" % ("- " if md else "      ", lab or "(no label)",
                                         eb.device_text(ref["device"]), note, mark))
            w("")
    if not any_bank:
        w("No banks on any of these disks.")
        w("")

    if missing:
        rule()
        w(H2 + "Disks the banks ask for that are not here")
        w("")
        for lab in sorted(missing):
            w("%s%s - wanted by %s" % ("- " if md else "   ", lab,
                                       ", ".join(sorted(set(missing[lab])))))
        w("")

    # --- instruments split across disks --------------------------------------
    parts = {}
    for d in disks:
        for f in d["files"]:
            if f["index"]:
                parts.setdefault((f["name"], f["type"]), []).append((f["index"], d["label"]))
    parts = {k: v for k, v in parts.items() if len(v) > 1}
    if parts:
        rule()
        w(H2 + "Instruments saved in parts across disks")
        w("")
        for (name, kind), where in sorted(parts.items()):
            bits = ", ".join("part %d on %s" % p for p in sorted(where))
            w("%s%s (%s) - %s" % ("- " if md else "   ", name, ec.type_name(kind), bits))
        w("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Catalogue a folder of Ensoniq floppy images.")
    ap.add_argument("targets", nargs="+", help="folders and/or image files")
    ap.add_argument("-o", "--out", help="where to write the report "
                                       "(default CATALOG.md beside the first folder)")
    ap.add_argument("--text", action="store_true", help="plain text instead of markdown")
    a = ap.parse_args()

    paths = images_in(a.targets)
    if not paths:
        sys.exit("no images found - looked for %s" % ", ".join(ec.RAW_EXT))
    print("reading %d image(s)..." % len(paths))
    disks, bad = gather(paths)

    out = a.out
    if not out:
        base = a.targets[0] if os.path.isdir(a.targets[0]) else os.path.dirname(a.targets[0])
        out = os.path.join(base or ".", "CATALOG.txt" if a.text else "CATALOG.md")
    text = report(disks, bad, md=not a.text)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)

    print("%d disk(s) read, %d file(s), %d bank(s)"
          % (len(disks), sum(len(d["files"]) for d in disks),
             sum(len(d["banks"]) for d in disks)))
    for p, why in bad:
        print("  could not read %s: %s" % (os.path.basename(p), why))
    print("report written to %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
