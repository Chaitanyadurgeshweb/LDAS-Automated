#!/usr/bin/env python3
"""
faults_decode.py - convert a FAULTS.DAT fault log into a readable workbook/CSV.

Frame layout (32 bytes, big-endian; verified against FAULTS_1.xls):
    00-01  55 55            start marker
    02-03  00 20            frame length (32)
    04-09  YY MM DD hh mm ss   BCD timestamp  (all-zero => same time as the
                                previous frame; frames before the first real
                                timestamp are skipped)
    10-11  fault / recovery code
    12-13  CPU-A cycle counter
    14-15  CPU-B cycle counter
    16-19  FltData
    20-29  unused
    30-31  AA AA            end marker
Fields and the code -> message table come from FAULTS_TEMPLATE (faults_spec.json).

Derived columns
  Fault Type : FAULT if the code is a fault code (or unknown -> 'Undefined'),
               RECOVERY if it is a recovery code.
  Rec Date/Time : time of the first later recovery frame for that fault, but only
               if the same fault code does not occur again before it.
  'Sl No'    : position among the valid frames of the file (1-based).

Usage:
  python3 faults_decode.py FAULTS.DAT -o FAULTS.xlsx
  python3 faults_decode.py FAULTS.DAT -o FAULTS.xlsx --date last
  python3 faults_decode.py FAULTS.DAT -o out --format csv     # out_log.csv + out_summary.csv
"""
import argparse, collections, csv, datetime, json, os

FRAME, HDR = 32, 10
LOG_COLS = ["Sl No", "Date", "Time", "Flt Code", "CPU-A Cyc", "CPU-B Cyc", "FltData",
            "Fault Message", "Fault Type", "Rec Date", "Rec Time", "Rec Code", "Recovery Message"]
SUM_COLS = ["Sl No", "Fault Code", "Fault Message", "Number of Occurrences"]
DET_COLS = ["Fault Code", "Fault Type", "Number of Occurrences", "Fault Message"]


def bcd(b):
    hi, lo = b >> 4, b & 15
    if hi > 9 or lo > 9:
        raise ValueError
    return hi * 10 + lo


def read_events(path, spec):
    codes = {int(k): v for k, v in spec["codes"].items()}
    recs = {v["rec_code"]: (c, v) for c, v in codes.items()}
    data = open(path, "rb").read()
    ev, n, last = [], 0, None
    for i in range(len(data) // FRAME):
        f = data[i * FRAME:(i + 1) * FRAME]
        if f[:2] != b"\x55\x55" or f[-2:] != b"\xaa\xaa":
            continue
        n += 1
        try:
            t = datetime.datetime(2000 + bcd(f[4]), bcd(f[5]), bcd(f[6]), bcd(f[7]), bcd(f[8]), bcd(f[9]))
            last = t
        except ValueError:
            t = last                                   # zero/invalid stamp: carry previous time
        if t is None:
            continue                                    # nothing to inherit yet: skip
        vals, off = {}, HDR
        for fld in spec["log_fields"]:
            vals[fld["name"]] = int.from_bytes(f[off:off + fld["size"]], "big")
            off += fld["size"]
        ev.append({"sl": n, "t": t, "vals": vals, "code": vals["Flt Code"]})
    return ev, codes, recs


def build_rows(ev, codes, recs):
    rec_idx = collections.defaultdict(list)
    for k, e in enumerate(ev):
        if e["code"] in recs:
            rec_idx[e["code"]].append(k)
    rows = []
    for k, e in enumerate(ev):
        v, c = e["vals"], e["code"]
        base = [str(e["sl"]), e["t"].strftime("%Y-%m-%d"), e["t"].strftime("%H:%M:%S"),
                str(c), str(v["CPU-A Cyc"]), str(v["CPU-B Cyc"]), str(v["FltData"])]
        if c in codes:
            ci = codes[c]
            m = next((j for j in rec_idx.get(ci["rec_code"], []) if j > k), None)
            if m is not None and any(ev[x]["code"] == c for x in range(k + 1, m)):
                m = None                                # fault repeated before it recovered
            rd = ev[m]["t"].strftime("%Y-%m-%d") if m is not None else None
            rt = ev[m]["t"].strftime("%H:%M:%S") if m is not None else None
            rows.append(base + [ci["msg"], "FAULT", rd, rt, str(ci["rec_code"]), ci["rec_msg"]])
        elif c in recs:
            rows.append(base + [recs[c][1]["rec_msg"], "RECOVERY", None, None, "-", "-"])
        else:
            rows.append(base + ["Undefined", "FAULT", None, None, "-", "-"])
    return rows


def build_summary(rows):
    cnt = collections.Counter(r[3] for r in rows)
    msg = {}
    for r in rows:
        msg.setdefault(r[3], r[7])
    order = sorted(cnt, key=lambda c: (-cnt[c], -int(c)))
    return [[str(i), c, msg[c], str(cnt[c])] for i, c in enumerate(order, 1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--spec", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "faults_spec.json"))
    ap.add_argument("--format", choices=["xlsx", "csv"], default="xlsx")
    ap.add_argument("--date", help="only this date (YYYY-MM-DD) or 'last' (Sl No keeps file position)")
    a = ap.parse_args()

    ev, codes, recs = read_events(a.input, json.load(open(a.spec)))
    rows = build_rows(ev, codes, recs)
    if a.date:
        day = max(r[1] for r in rows) if a.date == "last" else a.date
        rows = [r for r in rows if r[1] == day]
        print("date filter:", day)
    summ = build_summary(rows)
    print(f"{len(rows)} log rows, {len(summ)} distinct fault codes")
    if not a.output:
        return
    if a.format == "csv":
        for suffix, cols, data in (("_log.csv", LOG_COLS, rows), ("_summary.csv", SUM_COLS, summ)):
            with open(a.output + suffix, "w", newline="") as fh:
                w = csv.writer(fh); w.writerow(cols); w.writerows(data)
        return
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = "Summary - 1"
    ws.append(SUM_COLS); [ws.append(r) for r in summ]
    ws = wb.create_sheet("Log - 1")
    ws.append(LOG_COLS); [ws.append(r) for r in rows]
    wb.create_sheet("DETAILED HEADER").append(DET_COLS)
    wb.save(a.output)
    print("wrote", a.output)


if __name__ == "__main__":
    main()
