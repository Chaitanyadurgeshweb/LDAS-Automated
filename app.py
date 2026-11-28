import os, sys, re, json, csv, datetime, hashlib, shutil
from collections import Counter
FROZEN = getattr(sys, 'frozen', False)
BASE = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
RES = getattr(sys, '_MEIPASS', BASE)
sys.path.insert(0, RES)
import shm_decode as S, faults_decode as F, cfg_decode as C, fastshm as fast
DIRS = {n: os.path.join(BASE, n) for n in ('cache', 'logs', 'config', 'Input')}
for d in DIRS.values(): os.makedirs(d, exist_ok=True)
CACHE = DIRS['cache']; MIN = datetime.datetime.min
DEF = dict(min_rows=300, shm_dir='SHM_Decoded', faults_dir='FAULTS_Decoded', summary='ICFG_MCFG_Summary.xlsx', cap=3000, cols=30, theme='dark', remember='Yes', last_root='')
SP = os.path.join(DIRS['config'], 'settings.json'); SET = dict(DEF)
try: SET.update(json.load(open(SP, encoding='utf-8')))
except Exception: pass
KINDS = {'SHM': 'SHM', 'FAULT': 'FAULTS', 'ICFG': 'ICFG', 'MCFG': 'MCFG'}
lab = lambda d: d.strftime('%d\u2011%b\u2011%y')
J = lambda n: json.load(open(os.path.join(RES, n), encoding='utf-8'))
DEC = S.Decoder(J('shm_spec.json'))
OUT = lambda: (SET['shm_dir'], SET['faults_dir'])
def save(): json.dump(SET, open(SP, 'w', encoding='utf-8'), indent=1)
def log(m):
    with open(os.path.join(DIRS['logs'], 'error_log.txt'), 'a', encoding='utf-8') as fh:
        fh.write('%s  %s\n' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), re.sub('<[^>]+>', '', m)))

def dat_files(folder):
    f = {}
    for dp, ds, fs in os.walk(folder):
        ds[:] = [d for d in ds if d not in OUT()]
        for x in fs:
            u = x.upper()
            if not u.endswith('.DAT'): continue
            for k, v in KINDS.items():
                if u.startswith(k):
                    fp = os.path.join(dp, x)
                    if v not in f or os.path.getmtime(fp) > os.path.getmtime(f[v]): f[v] = fp
    return f

def shm_list(lp):
    out = []
    for dp, ds, fs in os.walk(lp):
        ds[:] = [d for d in ds if d not in OUT()]
        out += [os.path.join(dp, x) for x in fs if x.upper().startswith('SHM') and x.upper().endswith('.DAT')]
    return out

def shm_info(path):
    idx = fast.get(path); return idx.loco_id(DEC), idx.last()

def units(root):
    """One unit per Loco ID per loco folder. If several data folders hold the same Loco ID, the latest dated one wins."""
    out = {}
    for n in sorted(os.listdir(root)):
        lp = os.path.join(root, n)
        if not os.path.isdir(lp) or n in DIRS: continue
        best = {}
        for sp in shm_list(lp):
            try: lid, last = shm_info(sp)
            except Exception: continue
            b = best.setdefault(lid, dict(n=0)); b['n'] += 1
            k = (last or MIN, os.path.getmtime(sp))
            if 'k' not in b or k > b['k']: b.update(k=k, sp=sp, last=last)
        if not best:
            out[n] = dict(lp=lp, f=dat_files(lp), id=n, fo=0, u='', multi=0); continue
        for lid, b in best.items():
            d = os.path.dirname(b['sp'])
            while True:
                f = dat_files(d)
                if len(f) > 1 or os.path.normpath(d) == os.path.normpath(lp): break
                d = os.path.dirname(d)
            f['SHM'] = b['sp']
            out['%s \u00b7 %s' % (n, lid)] = dict(lp=lp, f=f, id=lid, fo=b['n'], multi=len(best) > 1,
                u='%s \u00b7 %s' % (os.path.basename(d), lab(b['last']) if b['last'] else ''))
    return out

def shm_csv(lp, path, a, b, its=None, pre=''):
    idx = fast.get(path); lo, hi = idx.range(a, b)
    out = os.path.join(lp, SET['shm_dir']); os.makedirs(out, exist_ok=True)
    name = 'SHM_%s%s.csv' % (pre, a.date() if a.date() == b.date() else '%s_to_%s' % (a.date(), b.date()))
    fp = os.path.join(out, name); return fp, fast.write_csv(fp, DEC, idx.decode(lo, hi, DEC))

def flt(path):
    ev, codes, recs = F.read_events(path, J('faults_spec.json')); return F.build_rows(ev, codes, recs)

def flt_xlsx(lp, rows, tag, pre=''):
    import openpyxl
    out = os.path.join(lp, SET['faults_dir']); os.makedirs(out, exist_ok=True); p = os.path.join(out, 'FAULTS_%s%s.xlsx' % (pre, tag))
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Summary - 1'; ws.append(F.SUM_COLS)
    for r in F.build_summary(rows): ws.append(r)
    ws = wb.create_sheet('Log - 1'); ws.append(F.LOG_COLS)
    for r in rows: ws.append(r)
    wb.save(p); return p

def cfg(kind, path):
    sp = J('cfg_spec.json')[kind]
    fr = C.find_frames(open(path, 'rb').read(), sp['frame_len'], sp['time_off'])
    return sp, sorted(fr, key=lambda x: (x[0], x[1]))

def summary(root, rows):
    import openpyxl
    p = os.path.join(root, SET['summary'])
    if os.path.exists(p): wb = openpyxl.load_workbook(p); ws = wb.active
    else:
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Summary'
        ws.append(['Date', 'Loco ID', 'ICFG Last Date', 'MCFG Last Date'])
    old = {(r[0], r[1]): k for k, r in enumerate(ws.iter_rows(values_only=True), 1)}
    for r in rows:
        k = old.get((r[0], r[1]))
        if k:
            for j, v in enumerate(r): ws.cell(k, j + 1, v)
        else: ws.append(r)
    wb.save(p); return p

class Api:
    def __init__(s): s._w = None; s._l = {}
    def _prog(s, i, n, name):
        if s._w: s._w.evaluate_js('onProg(%d,%d,%s)' % (i, n, json.dumps(name)))
    def get_settings(s):
        d = dict(SET); d['last_root'] = d['last_root'] or DIRS['Input']; return d
    def save_settings(s, d):
        for k in DEF:
            if k in d and k != 'last_root': SET[k] = int(d[k]) if k in ('min_rows', 'cap', 'cols') else d[k]
        save(); return 'Settings saved'
    def reset_settings(s):
        SET.update({k: v for k, v in DEF.items() if k != 'last_root'}); save(); return s.get_settings()
    def open_log(s):
        if hasattr(os, 'startfile'): os.startfile(DIRS['logs'])
    def browse(s):
        import webview
        k = getattr(webview, 'FileDialog', None)
        r = s._w.create_file_dialog(k.FOLDER if k else webview.FOLDER_DIALOG); return r[0] if r else ''
    def scan(s, root):
        s._l = units(root); SET['last_root'] = root; save(); return list(s._l)
    def auto(s, root):
        s._l = units(root); SET['last_root'] = root; save(); minr = int(SET['min_rows'])
        res, al, srows, n = [], [], [], len(s._l); now = datetime.datetime.now().strftime('%d\u2011%b\u2011%y %H:%M')
        for i, (key, u) in enumerate(s._l.items(), 1):
            s._prog(i - 1, n, key); lp, f, lid = u['lp'], u['f'], u['id']; pre = lid + '_' if u['multi'] else ''
            r = dict(key=key, id=lid, fo=u['fo'], u=u['u'], n=0, fn=0, s='\u2014', k='None', f='\u2014', i='No file', m='No file', ok=1, err='', iso='')
            if u['fo'] > 1: al.append(dict(c='in', t='<b>%s</b> \u00b7 %d data folders share this Loco ID \u00b7 latest dated folder used (%s)' % (lid, u['fo'], u['u'])))
            try:
                sp = f.get('SHM')
                if not sp: raise ValueError('SHM file missing')
                c = fast.get(sp).counts()
                good = [d for d in sorted(c, reverse=True) if c[d] >= minr]
                if not good: raise ValueError('no date with at least %d SHM rows' % minr)
                day = good[0]; sk = [d for d in sorted(c, reverse=True) if d > day]
                a = datetime.datetime.combine(day, datetime.time.min); b = datetime.datetime.combine(day, datetime.time(23, 59, 59))
                _, r['n'] = shm_csv(lp, sp, a, b, None, pre); r['s'] = lab(day); r['iso'] = str(day)
                if sk:
                    r['k'] = '%s \u00b7 %d rows' % (lab(sk[0]), c[sk[0]])
                    al.append(dict(c='in', t='<b>%s</b> \u00b7 skipped %s (%d rows, below %d)' % (lid, lab(sk[0]), c[sk[0]], minr)))
                fp = f.get('FAULTS')
                if not fp: r['ok'] = 0; al.append(dict(c='wn', t='<b>%s</b> \u00b7 FAULTS file missing' % lid))
                else:
                    fr = [x for x in flt(fp) if x[1] == str(day)]; r['f'] = lab(day)
                    if not fr:
                        r['ok'] = 0; al.append(dict(c='wn', t='<b>%s</b> \u00b7 no faults found for %s (SHM date) \u00b7 logged %s' % (lid, lab(day), now)))
                    else: r['fn'] = sum(x[8] == 'FAULT' for x in fr); flt_xlsx(lp, fr, str(day), pre)
            except Exception as e:
                r['ok'] = 0; r['err'] = str(e); al.append(dict(c='er', t='<b>%s</b> \u00b7 %s' % (lid, e)))
            for k in ('ICFG', 'MCFG'):
                try:
                    if f.get(k): r[k[0].lower()] = lab(cfg(k, f[k])[1][-1][0].date())
                except Exception as e: al.append(dict(c='er', t='<b>%s</b> \u00b7 %s: %s' % (lid, k, e)))
            srows.append([r['s'], lid, r['i'], r['m']]); res.append(r)
        if srows: summary(root, srows)
        for x in al:
            if x['c'] != 'ok': log(x['t'])
        al.append(dict(c='ok', t='%d of %d locomotives decoded without warnings' % (sum(x['ok'] for x in res), n)))
        s._prog(n, n, 'done'); return dict(locos=res, alerts=al, msg='Decoded %d locomotives' % n)
    def rows(s, key, kind, a, b):
        u = s._l[key]; p = u['f'].get(kind)
        if not p: return dict(h=[], r=[], n=0, days=[], msg='%s file not found for %s' % (kind, u['id']))
        if kind == 'SHM': idx = fast.get(p); days = idx.days()
        elif kind == 'FAULTS': allr = flt(p); days = sorted({r[1] for r in allr})
        else: sp, fr = cfg(kind, p); days = sorted({x[0].strftime('%Y-%m-%d') for x in fr})
        if not days: return dict(h=[], r=[], n=0, days=[], msg='no records')
        a = a or days[-1] + 'T00:00'; b = b or days[-1] + 'T23:59'; cap = int(SET['cap']); n = 0
        if kind == 'SHM':
            lo, hi = idx.range(datetime.datetime.strptime(a, '%Y-%m-%dT%H:%M'), datetime.datetime.strptime(b, '%Y-%m-%dT%H:%M').replace(second=59))
            n = hi - lo; cols = idx.decode(lo, min(hi, lo + cap), DEC, int(SET['cols'])); h = DEC.columns[:len(cols)]
            out = [list(r) for r in zip(*cols)] if n else []
        elif kind == 'FAULTS':
            h = F.LOG_COLS; out = [r for r in allr if a <= r[1] + 'T' + r[2] <= b + ':59']; n = len(out)
        else:
            sel = [x for x in fr if a <= x[0].strftime('%Y-%m-%dT%H:%M:%S') <= b + ':59'] or fr[-1:]
            t, _, fb = sel[-1]; v = C.decode_row(fb, sp, fr.index(sel[-1]) + 1, t)
            nm = ['Sl No', 'Date', 'Time'] + [c['name'] for c in sp['cols']] + [x for g in sp['flags'] for x in [g['name']] + [q['name'] for q in g['bits']]]
            return dict(h=['Parameter', 'Value'], r=[[x, y] for x, y in zip(nm, v)], n=len(nm), days=days, a=a, b=b, msg='%s record of %s %s (latest in range, else last logged)' % (kind, t.date(), t.time()))
        return dict(h=h, r=out[:cap], n=n, days=days, a=a, b=b, msg=('Showing the first %s of %s rows' % (format(cap, ','), format(n, ','))) if n > cap else '')
    def export(s, key, kind, a, b):
        u = s._l[key]; p = u['f'].get(kind); pre = u['id'] + '_' if u['multi'] else ''
        if kind in ('ICFG', 'MCFG'): return kind + ' files are not saved (their dates go to the summary sheet)'
        if not p: return kind + ' file not found'
        A = datetime.datetime.strptime(a, '%Y-%m-%dT%H:%M'); B = datetime.datetime.strptime(b, '%Y-%m-%dT%H:%M').replace(second=59)
        if kind == 'SHM': fp, n = shm_csv(u['lp'], p, A, B, None, pre)
        else:
            lo, hi = A.strftime('%Y-%m-%dT%H:%M:%S'), B.strftime('%Y-%m-%dT%H:%M:%S')
            fr = [x for x in flt(p) if lo <= x[1] + 'T' + x[2] <= hi]
            fp = flt_xlsx(u['lp'], fr, str(A.date()) if A.date() == B.date() else '%s_to_%s' % (A.date(), B.date()), pre); n = len(fr)
        return 'Saved %d rows to %s' % (n, fp)
    def clear_cache(s):
        fast.clear(); shutil.rmtree(CACHE, ignore_errors=True); os.makedirs(CACHE, exist_ok=True); return 'Cache cleared'

if __name__ == '__main__':
    import webview
    api = Api()
    api._w = webview.create_window('Loco Log Studio', os.path.join(RES, 'ui', 'index.html'), js_api=api, width=1600, height=900, min_size=(1280, 720), background_color='#080F1C')
    webview.start()
