#!/usr/bin/env python3
"""
cfg_decode.py - decode ICFG (Internal Configuration) and MCFG (Main Configuration)
.DAT files into CSV.  By default only the LAST DATE recorded in the file is exported.

Frame layout (little-endian):
    00-01  55 55            start marker
    02-03  length (ICFG 0x01F0 = 496, MCFG 0x00F8 = 248)
    04-09  YY MM DD hh mm ss   BCD timestamp
    10-..  configuration fields (offsets/sizes/scales in cfg_spec.json)
    ..     flag words, expanded to one YES/-- column per bit
    last-6 4-byte checksum (not verified),  last-2  AA AA

NOTE: cfg_spec.json was INFERRED from one sample DAT + expected CSV per type
(no template was available).  See the notes printed by --info.

Usage:
  python3 cfg_decode.py ICFGRD.DAT -o out.csv                 # last date only (default)
  python3 cfg_decode.py MCFGRD.DAT -o out.csv --date 2026-06-10
  python3 cfg_decode.py ICFGRD.DAT -o out.csv --all           # every record
  python3 cfg_decode.py ICFGRD.DAT --info
The type (ICFG/MCFG) is detected from the frame length; override with --type.
"""
import argparse, datetime, json, os
from fractions import Fraction

SPEC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cfg_spec.json")


def bcd(b):
    hi, lo = b >> 4, b & 15
    if hi > 9 or lo > 9:
        raise ValueError
    return hi * 10 + lo


def frame_time(f, off):
    try:
        return datetime.datetime(2000 + bcd(f[off]), bcd(f[off + 1]), bcd(f[off + 2]),
                                 bcd(f[off + 3]), bcd(f[off + 4]), bcd(f[off + 5]))
    except ValueError:
        return None


def find_frames(data, frame_len, time_off):
    out, p = [], 0
    while True:
        p = data.find(b"\x55\x55", p)
        if p < 0 or p + frame_len > len(data):
            break
        f = data[p:p + frame_len]
        if int.from_bytes(f[2:4], "little") == frame_len and f[-2:] == b"\xaa\xaa":
            t = frame_time(f, time_off)
            if t:
                out.append((t, p, f))
                p += frame_len
                continue
        p += 1
    return out


def fmt_num(raw, scale, dec):
    sc = Fraction(scale)
    if sc == 1:
        return str(raw)
    if sc == 0:
        return "0"
    v = raw * float(sc)
    s = f"{round(v * 10 ** dec) / 10 ** dec:.{dec}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def decode_row(f, spec, sl, t):
    row = [str(sl), t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%S")]
    for c in spec["cols"]:
        raw = int.from_bytes(f[c["off"]:c["off"] + c["size"]], "little")
        row.append("0x%0*X" % (c["size"] * 2, raw) if c["fmt"] == "hex"
                   else fmt_num(raw, c["scale"], c["dec"]))
    for g in spec["flags"]:
        raw = int.from_bytes(f[g["off"]:g["off"] + g["size"]], "little")
        row.append("0x%0*X" % (g["size"] * 2, raw))
        row.extend("YES" if (raw >> b["bit"]) & 1 else "--" for b in g["bits"])
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--type", choices=["ICFG", "MCFG"])
    ap.add_argument("--date", help="YYYY-MM-DD or 'last' (default)")
    ap.add_argument("--all", action="store_true", help="export every record")
    ap.add_argument("--info", action="store_true")
    a = ap.parse_args()

    specs = json.load(open(SPEC_PATH))
    data = open(a.input, "rb").read()
    kind = a.type
    if not kind:
        for k, s in specs.items():
            if find_frames(data, s["frame_len"], s["time_off"]):
                kind = k
                break
        if not kind:
            raise SystemExit("no ICFG/MCFG frames found - wrong file type?")
    spec = specs[kind]
    frames = sorted(find_frames(data, spec["frame_len"], spec["time_off"]), key=lambda x: (x[0], x[1]))
    numbered = [(i, t, f) for i, (t, _, f) in enumerate(frames, 1)]
    days = sorted({t.date() for _, t, _ in numbered})
    print(f"{kind}: {len(numbered)} records, dates {days[0]} .. {days[-1]}" if numbered else f"{kind}: no records")
    if a.info or not a.output or not numbered:
        return
    if not a.all:
        day = days[-1] if (not a.date or a.date == "last") else datetime.date.fromisoformat(a.date)
        numbered = [x for x in numbered if x[1].date() == day]
        print(f"exporting date {day}: {len(numbered)} record(s)")
    with open(a.output, "w", newline="") as out:
        out.write(spec["header_raw"] + "\r\n")
        for sl, t, f in numbered:
            out.write(",".join(decode_row(f, spec, sl, t)) + ",\r\n")
    print("wrote", a.output)


if __name__ == "__main__":
    main()
