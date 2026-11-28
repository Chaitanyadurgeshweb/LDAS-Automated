"""Fast SHM engine: index a DAT file once with numpy, then decode only the rows/columns asked for."""
import numpy as np, os, datetime
import shm_decode as S
BLK, FRM, SLOTS = 131072, 192, 682
_C = {}

def get(path):
    st = os.stat(path); k = (path, st.st_size, st.st_mtime)
    if k not in _C:
        if len(_C) > 6: _C.clear()
        _C[k] = Idx(path)
    return _C[k]

def clear(): _C.clear()

def dkey(t):
    return ((t.year - 2000) * 10000 + t.month * 100 + t.day) * 100000 + t.hour * 3600 + t.minute * 60 + t.second

def _dt(k):
    d, s = divmod(int(k), 100000)
    return datetime.datetime(2000 + d // 10000, d // 100 % 100, d % 100, s // 3600, s // 60 % 60, s % 60)

class Idx:
    def __init__(s, path):
        d = np.fromfile(path, np.uint8); nb = len(d) // BLK
        s.M = d[:nb * BLK].reshape(nb, BLK)[:, :SLOTS * FRM].reshape(nb, SLOTS, FRM)
        M = s.M
        ok = ((M[:, :, 0] == 0x55) & (M[:, :, 1] == 0x55) & (M[:, :, 190] == 0xAA) & (M[:, :, 191] == 0xAA)).ravel()
        pos = np.flatnonzero(ok)
        T = M[pos // SLOTS, pos % SLOTS, 4:10].astype(np.int32); hi = T >> 4; lo = T & 15; b = hi * 10 + lo
        good = ((hi <= 9) & (lo <= 9)).all(1) & (b[:, 1] >= 1) & (b[:, 1] <= 12) & (b[:, 2] >= 1) & (b[:, 2] <= 31)
        day = np.where(good, b[:, 0] * 10000 + b[:, 1] * 100 + b[:, 2], 0); sec = np.where(good, b[:, 3] * 3600 + b[:, 4] * 60 + b[:, 5], 0)
        o = np.lexsort((np.arange(len(pos)), sec, day))
        s.fpos = pos.min() if len(pos) else 0
        s.pos, s.day, s.sec = pos[o], day[o], sec[o]
        s.key = s.day.astype(np.int64) * 100000 + s.sec

    def counts(s):
        u, c = np.unique(s.day[s.day > 0], return_counts=True); out = {}
        for x, n in zip(u.tolist(), c.tolist()):
            try: out[datetime.date(2000 + x // 10000, x // 100 % 100, x % 100)] = n
            except ValueError: pass
        return out

    def last(s):
        m = s.day > 0
        return _dt(s.key[m].max()) if m.any() else None

    def loco_id(s, dec):
        p = int(s.fpos); return dec.decode(bytes(s.M[p // SLOTS, p % SLOTS]), 1)['Loco ID']

    def range(s, a, b):
        return int(np.searchsorted(s.key, dkey(a), 'left')), int(np.searchsorted(s.key, dkey(b), 'right'))

    def days(s): return [d.isoformat() for d in sorted(s.counts())]

    def decode(s, lo, hi, dec, ncols=None):
        r = s.pos[lo:hi]; G = s.M[r // SLOTS, r % SLOTS]; n = len(r)
        ud, i1 = np.unique(s.day[lo:hi], return_inverse=True); us, i2 = np.unique(s.sec[lo:hi], return_inverse=True)
        cols = [np.arange(lo + 1, hi + 1).astype(str).astype(object),
                np.array(['20%02d-%02d-%02d' % (x // 10000, x // 100 % 100, x % 100) for x in ud.tolist()], dtype=object)[i1],
                np.array(['%02d:%02d:%02d' % (x // 3600, x // 60 % 60, x % 60) for x in us.tolist()], dtype=object)[i2]]
        for fld, off in dec.layout:
            if ncols and len(cols) >= ncols: break
            size = fld['size']; raw = np.zeros(n, np.uint64)
            for i in range(size): raw = (raw << np.uint64(8)) | G[:, off + i].astype(np.uint64)
            u, inv = np.unique(raw, return_inverse=True); ul = u.tolist()
            if fld['display']:
                if fld['type'] == 'HexNumber': f = lambda x: '0x%0*X' % (size * 2, x)
                elif fld['type'] == 'Decimal': f = lambda x: S.fmt_decimal(x, fld['ops'], fld['decimals'])
                else: f = str
                cols.append(np.array([f(x) for x in ul], dtype=object)[inv])
            for sub in fld['subs']:
                if sub['display']: cols.append(np.array([dec.sub_value(sub, x, size) for x in ul], dtype=object)[inv])
        return cols[:ncols] if ncols else cols

def write_csv(path, dec, cols):
    n = len(cols[0])
    with open(path, 'w', newline='') as fh:
        fh.write(','.join(dec.columns) + ',\r\n')
        for i in range(0, n, 5000):
            fh.write(''.join(','.join(r) + ',\r\n' for r in zip(*(c[i:i + 5000] for c in cols))))
    return n
