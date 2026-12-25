#!/usr/bin/env python3
"""Turns Ensoniq sequences and songs into standard MIDI files.

    python3 ensoniq_midi-CLAUDE.py ~/floppies            every image in the folder
    python3 ensoniq_midi-CLAUDE.py AD-003.img -o ~/midi

Read-only: the images are opened for reading and only MIDI files are written.

A sequence becomes one type 1 MIDI file, one MIDI track per Ensoniq track.

A song is not a single performance - it holds a step list, the sequences those steps
call, and the song's own tracks running the whole length. So a song becomes:

    SONGNAME.mid          the arrangement flattened: every step expanded, repeats
                          unrolled, mutes and transposes applied, song tracks over the
                          top, and a marker at each step. This is the one that plays.
    SONGNAME-parts/*.mid  each sequence on its own, to use separately
    SONGNAME.txt          the step list in words

Type 1 flattened rather than type 2: type 2 keeps the pattern structure but almost no
sequencer reads it, and an arrangement you cannot open is no use.

The format is as set out in "Ensoniq EPS & ASR Sequence Structure" by Terje Finstad.
The ASR-10 writes what is essentially the EPS-16 Plus format, so the two share a parser.

What cannot come across: a sequence stores no MIDI channel per track (the channel lives
with the instrument), so track n is written to channel n. Use --channels to say
otherwise. Nothing is lost in the file - it is simply not in it.
"""
import argparse
import importlib.util
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, mod):
    spec = importlib.util.spec_from_file_location(mod, os.path.join(HERE, name))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ec = _load("ensoniq_copy-CLAUDE.py", "ec")

SEQ_TYPES = {5: "classic", 25: "plus", 28: "plus"}      # single sequence
SONG_TYPES = {6: "classic", 26: "plus", 29: "plus"}     # song + its sequences
NOTE_OFFSET = 33                                        # Ensoniq note 0x0F = MIDI 48
DEN = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4}                    # whole, half, quarter, 8th, 16th


# --------------------------------------------------------------------------- helpers
def u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def eps_long(b, o):
    """A 24-bit pointer kept as two integerX16 words, least significant first."""
    return ((u16(b, o) >> 4) | ((u16(b, o + 2) >> 4) << 12)) if o + 4 <= len(b) else 0


# --------------------------------------------------------------------------- events
def parse_track(data, start, plus):
    """Reads one track chunk. Returns (events, ticks) with events at absolute ticks.

    An event says when the NEXT event happens, not when it happens itself, so the clock
    is carried along and each delta is added after the event is placed.
    """
    events, now, odd = [], 0, 0
    if start + 0x1C > len(data):
        return events, 0, 0
    length = eps_long(data, start)
    end = min(len(data), start + length) if length else len(data)
    p = start + 0x1C
    while p + 2 <= end:
        cmd = u16(data, p)
        if not cmd & 0x8000:
            # A data integer where a command belongs. Rare - six times in 2565 messages
            # across a whole disk - and always a pair whose second word is zero. The
            # document covers neither it nor the ASR's audio tracks, which is the likely
            # source. Stepping over the pair is what makes a track's clocks add up to the
            # total the info track states, on every track tested, so that is what we do.
            odd += 1
            p += 4
            continue
        key = (cmd >> 4) & 0xFF if not plus else cmd & 0xFF
        if plus:
            dclk = (cmd >> 8) & 0x7F
            if key <= 0x57:                             # note
                if p + 4 > end:
                    break
                d1 = u16(data, p + 2)
                dur = d1 & 0x03FF
                if dur == 0 and p + 6 <= end:
                    dur = u16(data, p + 4)
                    p += 6
                else:
                    p += 4
                vel = (d1 >> 8) & 0x7C
                events.append((now, "note", key + NOTE_OFFSET, vel or 1, dur))
                now += dclk
                continue
            if key == 0xE9:                             # end of track
                now += dclk
                break
            if key == 0xE6:                             # advance the clock
                if p + 4 > end:
                    break
                extra = ((cmd >> 8) & 0x7F) - 0x00
                now += u16(data, p + 2) + (extra << 15 if extra > 0x7F else 0)
                p += 4
                continue
            if key == 0xE7:                             # sequence call, song steps only
                if p + 10 > end:
                    break
                packed = u16(data, p + 8)
                semis = (packed >> 8) >> 2            # sign extended from five bits
                events.append((now, "call", u16(data, p + 2) & 0xFF,
                               packed & 0xFF,
                               (u16(data, p + 4) & 0xFF, u16(data, p + 6) & 0xFF,
                                semis - 32 if semis >= 16 else semis)))
                now += dclk
                p += 10
                continue
            ctl = {0xB0: "bend", 0xB1: 1, 0xB2: 70, 0xB4: 4, 0xB5: 7, 0xB6: 64,
                   0xD9: "prog", 0xDB: 10, 0xDA: 11}.get(key)
            if p + 4 > end:
                break
            val = u16(data, p + 2) & 0x7F
            if ctl == "bend":
                events.append((now, "bend", val))
            elif ctl == "prog":
                events.append((now, "prog", val))
            elif isinstance(ctl, int):
                events.append((now, "cc", ctl, val))
            now += dclk
            p += 4
            continue

        # --- EPS classic -----------------------------------------------------
        dhi = (cmd >> 8) & 0x70
        if key <= 0x57:                                 # note, six bytes
            if p + 6 > end:
                break
            dur = u16(data, p + 2) >> 3
            last = u16(data, p + 4)
            vel = (last >> 4) & 0x7F
            now_delta = dhi + ((last >> 11) & 0x1F)
            events.append((now, "note", ((cmd >> 4) & 0x7F) + NOTE_OFFSET, vel or 1, dur))
            now += now_delta
            p += 6
            continue
        if key == 0xBC:                                 # end of track
            break
        if key == 0xB9:                                 # advance the clock
            if p + 4 > end:
                break
            now += u16(data, p + 2) >> 4
            p += 4
            continue
        if key == 0xBA:                                 # sequence call
            if p + 10 > end:
                break
            packed = u16(data, p + 8) >> 4            # twelve bits: 0nnnnn xxxxxx
            semis = (packed >> 6) & 0x1F
            events.append((now, "call", (u16(data, p + 2) >> 4) & 0xFF,
                           packed & 0x3F,
                           ((u16(data, p + 4) >> 4) & 0xFF,
                            (u16(data, p + 6) >> 4) & 0xFF,
                            semis - 32 if semis >= 16 else semis)))
            now += dhi
            p += 10
            continue
        if p + 4 > end:
            break
        last = u16(data, p + 2)
        val = (last >> 4) & 0x7F
        ctl = {0xB0: "bend", 0xB1: 1, 0xB2: 70, 0xB4: 4, 0xB5: 7, 0xB6: 64,
               0xB8: "prog", 0xBD: 11}.get(key)
        if ctl == "bend":
            events.append((now, "bend", val))
        elif ctl == "prog":
            events.append((now, "prog", val))
        elif isinstance(ctl, int):
            events.append((now, "cc", ctl, val))
        now += dhi + ((last >> 11) & 0x1F)
        p += 4
    return events, now, odd


def parse_sequence(data, base, plus):
    """Reads a sequence chunk at `base`. Returns a dict with its tracks and settings."""
    def at(o):
        return base + o
    name = "".join(chr(data[at(4) + i]) for i in range(0, 24, 2)
                   if at(4) + i < len(data)).strip().strip("\xff").strip()
    ts = u16(data, at(0x1E)) if at(0x20) <= len(data) else 0
    if plus:
        num = (ts >> 3) & 0x1F
        den = ts & 7
        tempo = data[at(0x21)] if at(0x21) < len(data) else 120
    else:
        num = (ts >> 7) & 0x1F
        den = (ts >> 4) & 7
        tempo = (u16(data, at(0x20)) >> 4) & 0xFF
    tracks, ticks = [], 0
    odd = 0
    if eps_long(data, at(0x22)):
        _, ticks, odd = parse_track(data, base + eps_long(data, at(0x22)), plus)
    for t in range(8):
        off = eps_long(data, at(0x26 + t * 4))
        if not off:
            tracks.append([])
            continue
        ev, end, o = parse_track(data, base + off, plus)
        odd += o
        tracks.append(ev)
        ticks = max(ticks, end)
    # The header states how many bars the sequence is, and the clocks in the tracks have
    # to add up to that. It is the one check on the parse that the file itself provides,
    # so it is made here and reported rather than assumed. One tick over is normal: the
    # 16+ writes the classic count doubled plus one.
    bars = u16(data, at(0x1C)) if at(0x1E) <= len(data) else 0
    per_bar = int((num or 4) * 96 * (4 / (1 << (den or 2))))
    expect = bars * per_bar
    return {"name": name or "SEQ", "num": num or 4, "den": den or 2,
            "tempo": tempo or 120, "tracks": tracks, "ticks": ticks, "odd": odd,
            "bars": bars, "expect": expect,
            "suspect": bool(expect) and abs(ticks - expect) > 1}


def parse_song_steps(data, base, plus):
    """The step list. Its own layout, not a sequence chunk: the counts sit at decimal
    offsets 28 and 30, and the calls begin at decimal 32 rather than at 0x1C."""
    if base + 34 > len(data):
        return []
    length = eps_long(data, base)
    end = min(len(data), base + length) if length else len(data)
    out, p = [], base + 32
    while p + 2 <= end:
        cmd = u16(data, p)
        if not cmd & 0x8000:
            break
        key = cmd & 0xFF if plus else (cmd >> 4) & 0xFF
        if key in (0xE9, 0xBC):
            break
        if key in (0xE7, 0xBA):
            if p + 10 > end:
                break
            if plus:
                packed = u16(data, p + 8)
                semis = (packed >> 8) >> 2
                out.append((u16(data, p + 2) & 0xFF, packed & 0xFF,
                            u16(data, p + 4) & 0xFF, u16(data, p + 6) & 0xFF,
                            semis - 32 if semis >= 16 else semis))
            else:
                packed = u16(data, p + 8) >> 4
                semis = (packed >> 6) & 0x1F
                out.append(((u16(data, p + 2) >> 4) & 0xFF, packed & 0x3F,
                            (u16(data, p + 4) >> 4) & 0xFF,
                            (u16(data, p + 6) >> 4) & 0xFF,
                            semis - 32 if semis >= 16 else semis))
            p += 10
            continue
        p += 4                                        # anything else: skip one message
    return out


def song_sequences(data, plus):
    """A song holds a table of sequence pointers, the song's own tracks, and the steps."""
    seqs = {}
    for i in range(77):                                 # $134 bytes of pointers
        off = eps_long(data, 0x0C + i * 4)
        if off and off + 0x46 < len(data):
            seqs[i + 1] = parse_sequence(data, off, plus)
    steps_at = eps_long(data, 8)
    song_at = eps_long(data, 0x150)
    steps = parse_song_steps(data, steps_at, plus) if 0 < steps_at < len(data) else []
    song = parse_sequence(data, song_at, plus) if 0 < song_at < len(data) else None
    return seqs, steps, song


# --------------------------------------------------------------------------- MIDI out
def vlq(n):
    out = bytearray([n & 0x7F])
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def midi_track(pairs):
    """pairs: (absolute tick, event bytes). Returns one MTrk chunk."""
    body, last = bytearray(), 0
    for tick, raw in sorted(pairs, key=lambda x: x[0]):
        body += vlq(max(0, tick - last)) + raw
        last = max(last, tick)
    body += vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def events_to_pairs(events, chan, transpose=0, at=0):
    out = []
    for e in events:
        t = e[0] + at
        if e[1] == "note":
            n = max(0, min(127, e[2] + transpose))
            out.append((t, bytes([0x90 | chan, n, max(1, min(127, e[3]))])))
            out.append((t + max(1, e[4]), bytes([0x80 | chan, n, 0])))
        elif e[1] == "cc":
            out.append((t, bytes([0xB0 | chan, e[2], e[3]])))
        elif e[1] == "prog":
            out.append((t, bytes([0xC0 | chan, e[2] & 0x7F])))
        elif e[1] == "bend":
            v = (e[2] & 0x7F) << 7
            out.append((t, bytes([0xE0 | chan, v & 0x7F, (v >> 7) & 0x7F])))
    return out


def write_midi(path, seq, ppq, channels, extra_meta=(), tracks=None):
    tempo = max(20, min(300, seq["tempo"]))
    meta = [(0, b"\xff\x51\x03" + struct.pack(">I", int(60000000 / tempo))[1:]),
            (0, b"\xff\x58\x04" + bytes([seq["num"], DEN.get(seq["den"], 2), 24, 8])),
            (0, b"\xff\x03" + vlq(len(seq["name"].encode())) + seq["name"].encode())]
    meta += list(extra_meta)
    chunks = [midi_track(meta)]
    for i, ev in enumerate(tracks if tracks is not None else seq["tracks"]):
        if not ev:
            continue
        label = ("Track %d" % (i + 1)).encode()
        pairs = [(0, b"\xff\x03" + vlq(len(label)) + label)]
        pairs += ev if isinstance(ev[0], tuple) and isinstance(ev[0][1], bytes) \
            else events_to_pairs(ev, channels[i % len(channels)])
        chunks.append(midi_track(pairs))
    head = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), ppq)
    with open(path, "wb") as f:
        f.write(head + b"".join(chunks))
    return len(chunks) - 1


# --------------------------------------------------------------------------- songs
def flatten(seqs, steps, song, channels):
    """Expands the step list into one timeline. Returns (per-track pairs, markers, lines).

    Each step names a sequence, how many times to repeat it, which tracks to silence and
    which to transpose. Unrolling the repeats is what makes the result playable: the
    structure is kept as a marker per step so the arrangement is still navigable.
    """
    tracks = [[] for _ in range(8)]
    markers, lines, cursor = [], [], 0
    for n, (which, reps, mute, tmask, semis) in enumerate(steps, 1):
        seq = seqs.get(which)
        if not seq:
            lines.append("step %2d: sequence %d - not in this file" % (n, which))
            continue
        reps = max(1, reps)
        muted = [t + 1 for t in range(8) if mute & (1 << t)]
        moved = [t + 1 for t in range(8) if tmask & (1 << t)]
        lines.append("step %2d: %-12s x%-2d%s%s"
                     % (n, seq["name"], reps,
                        "   muted: " + ",".join(str(m) for m in muted) if muted else "",
                        "   transpose %+d on %s" % (semis, ",".join(str(m) for m in moved))
                        if semis and moved else ""))
        for _ in range(reps):
            markers.append((cursor, seq["name"]))
            for t in range(8):
                if mute & (1 << t):
                    continue
                shift = semis if (tmask & (1 << t)) else 0
                tracks[t] += events_to_pairs(seq["tracks"][t], channels[t % len(channels)],
                                             shift, cursor)
            cursor += max(1, seq["ticks"])
    if song:                                          # tracks running the whole song
        for t in range(8):
            tracks[t] += events_to_pairs(song["tracks"][t], channels[t % len(channels)])
    return tracks, markers, lines


def seq_files(vol, dir_first=None, path=(), depth=0):
    """Every sequence and song on the volume, with the block its data starts at.

    all_files() in the copy tool does not carry the start block, and it is shared with
    the tools that write drives, so it gets its own walk here rather than a change there.
    """
    out = []
    if depth > 8:
        return out
    for e in vol.dir_entries(ec.ROOT_BLOCK if dir_first is None else dir_first):
        kind = e[1]
        if kind in (ec.T_FREE, ec.T_PARENT):
            continue
        name = ec.shown(e[2:14])
        first, length = ec.be(e[18:22]), ec.be(e[14:16])
        if kind == ec.T_DIR:
            out += seq_files(vol, first, path + (name,), depth + 1)
        elif kind in SEQ_TYPES or kind in SONG_TYPES:
            out.append({"name": name, "type": kind, "first": first, "length": length,
                        "dir": "/".join(path)})
    return out


# --------------------------------------------------------------------------- driver
def do_file(data, name, kind, is_song, outdir, channels, made):
    plus = kind == "plus"
    ppq = 96 if plus else 48
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in name).strip() or "SEQ"
    try:
        if is_song:
            seqs, steps, song = song_sequences(data, plus)
        else:                                         # the file is one sequence chunk
            seqs, steps, song = {1: parse_sequence(data, 0, plus)}, [], None
    except Exception as e:
        print("   %s: could not be read (%s)" % (name, e))
        return

    if is_song and not steps:
        # A song with an empty step list. It is then a container: it carries sequences
        # and perhaps its own tracks, but no arrangement. Writing each sequence out is
        # the honest thing - laying them end to end would invent an order nobody chose.
        # This is how a sequence can be playable on the machine while appearing nowhere
        # in any disk listing.
        wrote = 0
        for num, sq in sorted(seqs.items()):
            if not any(sq["tracks"]):
                continue
            nm = "".join(c if c.isalnum() or c in "-_ " else "_" for c in sq["name"]).strip()
            tr = [events_to_pairs(sq["tracks"][t], channels[t % len(channels)])
                  for t in range(8)]
            path = os.path.join(outdir, (nm or "%s seq %d" % (safe, num)) + ".mid")
            nt = write_midi(path, sq, ppq, channels, (), tr)
            notes = sum(1 for x in tr for ev in x if ev[1][0] & 0xF0 == 0x90)
            print("   %-16s %d track(s), %5d notes   (inside %s, which has no step list)"
                  % (os.path.basename(path), nt, notes, name))
            made.append(path)
            wrote += 1
        if song and any(song["tracks"]):
            tr = [events_to_pairs(song["tracks"][t], channels[t % len(channels)])
                  for t in range(8)]
            path = os.path.join(outdir, safe + " (song tracks).mid")
            write_midi(path, song, ppq, channels, (), tr)
            made.append(path)
            wrote += 1
        if not wrote:
            print("   %s: nothing playable in it" % name)
        return

    if is_song:
        tracks, markers, lines = flatten(seqs, steps, song, channels)
        base = song or (list(seqs.values())[0] if seqs else None)
    else:
        one = seqs[1]
        tracks = [events_to_pairs(one["tracks"][t], channels[t % len(channels)])
                  for t in range(8)]
        markers, lines, base = [], [], one
    if base is None or not any(tracks):
        print("   %s: nothing playable in it" % name)
        return

    shaky = [sq["name"] for sq in seqs.values() if sq.get("suspect")]
    odd = sum(sq.get("odd", 0) for sq in seqs.values())
    meta = [(t, b"\xff\x06" + vlq(len(m.encode())) + m.encode()) for t, m in markers]
    path = os.path.join(outdir, safe + ".mid")
    nt = write_midi(path, base, ppq, channels, meta, tracks)
    notes = sum(1 for tr in tracks for ev in tr if ev[1][0] & 0xF0 == 0x90)
    print("   %-16s %d track(s), %5d notes%s"
          % (safe + ".mid", nt, notes,
             ", %d step(s)" % len(lines) if lines else ""))
    if shaky:
        print("      note: %s do not add up to the bar count in their header, so the "
              "timing there may be off" % ", ".join(shaky[:4]))
    if odd:
        print("      %d message(s) the format document does not cover were stepped over"
              % odd)
    made.append(path)

    if lines:
        with open(os.path.join(outdir, safe + ".txt"), "w", encoding="utf-8") as f:
            f.write("%s\n\nTempo %d, %d/%d\n\n%s\n"
                    % (name, base["tempo"], base["num"], 1 << DEN.get(base["den"], 2),
                       "\n".join(lines)))
    if is_song and len(seqs) > 1:
        sub = os.path.join(outdir, safe + "-parts")
        os.makedirs(sub, exist_ok=True)
        for num, sq in sorted(seqs.items()):
            if not any(sq["tracks"]):
                continue
            nm = "".join(c if c.isalnum() or c in "-_ " else "_" for c in sq["name"])
            write_midi(os.path.join(sub, "%02d %s.mid" % (num, nm.strip() or "seq")),
                       sq, ppq, channels)


def main():
    ap = argparse.ArgumentParser(description="Ensoniq sequences and songs to MIDI.")
    ap.add_argument("targets", nargs="+", help="floppy images, or folders of them")
    ap.add_argument("-o", "--out", help="where to write (default a 'midi' folder "
                                        "beside the images)")
    ap.add_argument("--channels", default="1,2,3,4,5,6,7,8",
                    help="MIDI channel for each of the eight tracks (default 1-8)")
    a = ap.parse_args()

    channels = [max(0, min(15, int(c) - 1)) for c in a.channels.split(",") if c.strip()]
    paths = []
    for t in a.targets:
        if os.path.isdir(t):
            paths += [os.path.join(t, n) for n in sorted(os.listdir(t))
                      if os.path.splitext(n)[1].lower() in ec.RAW_EXT]
        elif os.path.isfile(t):
            paths.append(t)
        else:
            sys.exit("there is no %s" % t)
    if not paths:
        sys.exit("no images found")

    root = a.out or os.path.join(
        a.targets[0] if os.path.isdir(a.targets[0]) else os.path.dirname(a.targets[0])
        or ".", "midi")
    made = []
    for p in paths:
        try:
            vol = ec.Volume(p)
        except Exception as e:
            print("%s: %s" % (os.path.basename(p), e))
            continue
        if not vol.is_ensoniq():
            vol.close()
            continue
        files = seq_files(vol)
        if files:
            out = os.path.join(root, vol.label().strip() or
                               os.path.splitext(os.path.basename(p))[0])
            os.makedirs(out, exist_ok=True)
            print("%s (%s)" % (os.path.basename(p), vol.label()))
            for f in files:
                data = b"".join(vol.rb(x) for x in vol.follow(f["first"], f["length"]))
                is_song = f["type"] in SONG_TYPES
                kind = SONG_TYPES.get(f["type"]) or SEQ_TYPES.get(f["type"])
                do_file(data, f["name"], kind, is_song, out, channels, made)
        vol.close()

    print("\n%d MIDI file(s) written under %s" % (len(made), root) if made
          else "\nNo sequences or songs found on these disks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
