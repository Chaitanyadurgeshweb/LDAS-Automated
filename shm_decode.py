#!/usr/bin/env python3
"""
shm_decode.py - convert an SHM.DAT locomotive log into a readable CSV.

Layout (derived from the DAT file and SHM_TEMPLATE; see shm_spec.json):
  * File = 131072-byte blocks; each block = 682 slots x 192-byte frames
    (+128 pad bytes).  Empty slots are 0xFF / 0x00 and are skipped.
  * Frame (192 bytes, big-endian):
        00-01  55 55            start marker
        02-03  00 C0            frame length (192)
        04-09  YY MM DD hh mm ss   BCD timestamp
        10-189 data fields, in template order (sizes from FIELDS sheet)
        190-191 AA AA           end marker
  * Each field is then expanded into the template's sub-fields
    (single bits, bit ranges, value-mapped bit ranges).

Usage:
  python3 shm_decode.py SHM.DAT -o SHM.csv
  python3 shm_decode.py SHM.DAT -o SHM.csv --order file     # keep file order
  python3 shm_decode.py SHM.DAT -o SHM.csv --spec my_spec.json
  python3 shm_decode.py SHM.DAT -o day.csv --date last        # only the last recorded date
  python3 shm_decode.py SHM.DAT -o day.csv --date 2026-11-14  # one specific date
  python3 shm_decode.py SHM.DAT --info
"""
import argparse, csv, datetime, json, os, sys
from fractions import Fraction

BLOCK, FRAME, SLOTS, HDR = 131072, 192, 682, 10


def bcd(b):
    hi, lo = b >> 4, b & 15
    if hi > 9 or lo > 9:
        raise ValueError("bad BCD")
    return hi * 10 + lo


def read_frames(path):
    """Yield (file_offset, frame_bytes) for every valid frame."""
    with open(path, "rb") as fh:
        b = 0
        while True:
            blk = fh.read(BLOCK)
            if not blk:
                break
            for s in range(min(SLOTS, len(blk) // FRAME)):
                f = blk[s * FRAME:(s + 1) * FRAME]
                if f[:2] == b"\x55\x55" and f[-2:] == b"\xaa\xaa":
                    yield b * BLOCK + s * FRAME, f
            b += 1


def frame_time(f):
    try:
        return datetime.datetime(2000 + bcd(f[4]), bcd(f[5]), bcd(f[6]),
                                 bcd(f[7]), bcd(f[8]), bcd(f[9]))
    except ValueError:
        return None


def fmt_decimal(raw, ops, dec):
    """Apply the template's operations in double precision, round to `dec`
    places (scale by 10^dec, then round-half-even - this reproduces the
    original viewer's output exactly), and drop trailing zeros."""
    v = float(raw)
    for op in filter(None, (o.strip() for o in ops.split(","))):
        name, _, arg = op.partition("@")
        a = float(arg)
        if name == "MUL": v *= a
        elif name == "DIV": v /= a
        elif name == "SUB": v -= a
        elif name == "ADD": v += a
    s = f"{round(v * 10 ** dec) / 10 ** dec:.{dec}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Decoder:
    def __init__(self, spec):
        self.fields, self.maps = spec["fields"], spec["maps"]
        off = HDR
        self.layout = []
        for f in self.fields:
            self.layout.append((f, off))
            off += f["size"]
        if off != FRAME - 2:
            raise SystemExit(f"template fields total {off - HDR} bytes, expected {FRAME - 2 - HDR}")
        self.columns = ["Sl No", "Date", "Time"]
        for f, _ in self.layout:
            if f["display"]:
                self.columns.append(f["name"])
            for s in f["subs"]:
                if s["display"]:
                    self.columns.append(s["name"])

    def sub_value(self, s, raw, size):
        c = s["cond"]
        if c == "SingleBit":
            return s["a"] if (raw >> s["bit"]) & 1 else s["b"]
        lo, hi = int(s["a"]), int(s["b"])
        v = (raw >> lo) & ((1 << (hi - lo + 1)) - 1)
        if c == "Mapped":
            m = self.maps.get(s["map"], {})
            return m.get(str(v), str(v))
        if s["type"] == "HexNumber":
            return "0x%0*X" % (size * 2, v)
        return str(v)

    def decode(self, f, sl_no):
        t = frame_time(f)
        row = {"Sl No": sl_no,
               "Date": t.strftime("%Y-%m-%d") if t else "",
               "Time": t.strftime("%H:%M:%S") if t else ""}
        for fld, off in self.layout:
            raw = int.from_bytes(f[off:off + fld["size"]], "big")
            if fld["display"]:
                if fld["type"] == "HexNumber":
                    val = "0x%0*X" % (fld["size"] * 2, raw)
                elif fld["type"] == "Decimal":
                    val = fmt_decimal(raw, fld["ops"], fld["decimals"])
                else:
                    val = str(raw)
                row[fld["name"]] = val
            for s in fld["subs"]:
                if s["display"]:
                    row[s["name"]] = self.sub_value(s, raw, fld["size"])
        return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--spec", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "shm_spec.json"))
    ap.add_argument("--order", choices=["time", "file"], default="time",
                    help="time (default): chronological; file: as stored (ring buffer)")
    ap.add_argument("--start-sl", type=int, default=1, help="first 'Sl No' value")
    ap.add_argument("--date", help="only rows of this date (YYYY-MM-DD) or 'last'; "
                    "'Sl No' keeps its position in the whole file unless --start-sl is given")
    ap.add_argument("--info", action="store_true")
    a = ap.parse_args()

    dec = Decoder(json.load(open(a.spec)))
    items = []
    for off, f in read_frames(a.input):
        items.append((frame_time(f), off, f))
    if a.order == "time":
        # frames with an unreadable timestamp stay at their file position
        items.sort(key=lambda x: (x[0] or datetime.datetime.min, x[1]))
    if a.info or not a.output:
        ts = [t for t, _, _ in items if t]
        print(f"valid frames: {len(items)}   unreadable timestamps: {len(items) - len(ts)}")
        if ts:
            print(f"time span   : {min(ts)}  ->  {max(ts)}")
        return
    numbered = list(enumerate(items, start=1))
    if a.date:
        if a.date == "last":
            day = max(t.date() for t, _, _ in items if t)
        else:
            day = datetime.date.fromisoformat(a.date)
        numbered = [(i, it) for i, it in numbered if it[0] and it[0].date() == day]
        if a.start_sl != 1:
            numbered = [(a.start_sl + k, it) for k, (_, it) in enumerate(numbered)]
        print(f"date filter: {day}")
    elif a.start_sl != 1:
        numbered = [(a.start_sl + k, it) for k, (_, it) in enumerate(numbered)]
    with open(a.output, "w", newline="") as out:
        w = csv.writer(out, lineterminator="\r\n")
        w.writerow(dec.columns + [""])
        for sl, (_, _, f) in numbered:
            r = dec.decode(f, sl)
            w.writerow([r[c] for c in dec.columns] + [""])
    print(f"wrote {len(numbered)} rows x {len(dec.columns)} columns -> {a.output}")


if __name__ == "__main__":
    main()
