# -*- coding: utf-8 -*-
import sqlite3, os, sys, datetime as dt, html, hashlib, secrets, re

TYPES = ["راحة", "فرقة", "ميدانية", "عيادة", "سنوية", "عارضة", "مبيت", "مندوب", "أ. حربي", "مأمورية"]
KINDS = ["فرع", "طقم"]
CATS = ["ضباط", "ضباط صف", "جنود"]
XF = ["housing", "promo", "disc", "c", "tests"]
ANNUAL, CASUAL, OK = 15, 7, "موجود"
BASE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
DB = os.path.join(BASE, "tamam.db")

def parse(s):
    return dt.datetime.strptime(s.strip(), "%Y-%m-%d").date()

class Store:
    def __init__(self, path=DB):
        self.path = path; self.quiet = False; self.undo_stack = []
        self.c = sqlite3.connect(path)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
        CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT DEFAULT 'فرع', cat TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, gid INTEGER, rank TEXT, name TEXT UNIQUE,
            housing TEXT DEFAULT '', promo TEXT DEFAULT '', disc TEXT DEFAULT '', c TEXT DEFAULT '', tests TEXT DEFAULT '', pos INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts TEXT, act TEXT, det TEXT);
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS leaves(id INTEGER PRIMARY KEY, pid INTEGER, d1 TEXT, d2 TEXT, typ TEXT, permit TEXT);""")
        self._migrate()

    def _migrate(self):
        for sql in ("ALTER TABLE people ADD COLUMN pos INTEGER DEFAULT 0", "ALTER TABLE groups ADD COLUMN cat TEXT DEFAULT ''"):
            try: self.c.execute(sql)
            except sqlite3.OperationalError: pass
        self.c.execute("UPDATE people SET pos=id WHERE pos=0 OR pos IS NULL"); self.c.commit()

    def log(self, act, det=""):
        if self.quiet: return
        self.x("INSERT INTO log(ts,act,det) VALUES(?,?,?)", dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), act, det)
    def logs(self, n=300): return self.q("SELECT * FROM log ORDER BY id DESC LIMIT ?", n)

    def q(self, sql, *a):
        return self.c.execute(sql, a).fetchall()

    def x(self, sql, *a):
        cur = self.c.execute(sql, a); self.c.commit(); return cur.lastrowid

    # ---- بيانات أساسية
    def groups(self): return self.q("SELECT * FROM groups ORDER BY id")
    def add_group(self, name, kind="فرع", cat=""):
        self.log("إضافة مجموعة", name); return self.x("INSERT INTO groups(name,kind,cat) VALUES(?,?,?)", name, kind, cat)
    def update_group(self, gid, name, kind, cat):
        self.log("تعديل مجموعة", f"{name} | {kind} | {cat}"); self.x("UPDATE groups SET name=?, kind=?, cat=? WHERE id=?", name, kind, cat, gid)
    def snapshot(self):
        self.undo_stack.append({t: [tuple(r) for r in self.q(f"SELECT * FROM {t}")] for t in ("groups", "people", "leaves")})
        del self.undo_stack[:-30]
    def undo(self):
        if not self.undo_stack: return False
        snap = self.undo_stack.pop()
        for t, rows in snap.items():
            self.c.execute(f"DELETE FROM {t}")
            if rows: self.c.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(rows[0]))})", rows)
        self.c.commit(); self.log("تراجع", "استرجاع آخر عملية"); return True
    def people(self):
        return self.q("SELECT p.*, g.name gname FROM people p JOIN groups g ON g.id=p.gid ORDER BY g.id, p.pos, p.id")
    def add_person(self, gid, rank, name):
        pid = self.x("INSERT INTO people(gid,rank,name) VALUES(?,?,?)", gid, rank, name)
        self.x("UPDATE people SET pos=? WHERE id=?", pid, pid); self.log("إضافة فرد", name); return pid
    def get_person(self, pid): return self.q("SELECT * FROM people WHERE id=?", pid)[0]
    def update_person(self, pid, **f):
        old = self.get_person(pid); ch = []
        for k, v in f.items():
            if k in ("gid", "rank", "name") + tuple(XF):
                if str(old[k]) != str(v): ch.append(f"{k}: {old[k]} ← {v}")
                self.x(f"UPDATE people SET {k}=? WHERE id=?", v, pid)
        if ch: self.log("تعديل فرد", old["name"] + " | " + " ; ".join(ch))
    def del_person(self, pid):
        self.log("حذف فرد", self.get_person(pid)["name"])
        self.x("DELETE FROM leaves WHERE pid=?", pid); self.x("DELETE FROM people WHERE id=?", pid)
    def add_leave(self, pid, d1, d2, typ, permit=""):
        if parse(d2) < parse(d1): raise ValueError("تاريخ النهاية قبل البداية")
        self.log("إضافة أجازة", f"{self.get_person(pid)['name']} | {typ} | {d1.strip()} → {d2.strip()}")
        return self.x("INSERT INTO leaves(pid,d1,d2,typ,permit) VALUES(?,?,?,?,?)", pid, d1.strip(), d2.strip(), typ, permit)
    def overlaps(self, pid, d1, d2):
        return self.q("SELECT * FROM leaves WHERE pid=? AND d1<=? AND d2>=?", pid, d2.strip(), d1.strip())
    def after_balance(self, pid, typ, d1, d2):
        a, c = self.balance(pid); n = (parse(d2) - parse(d1)).days + 1
        return a - n if typ == "سنوية" else c - n if typ == "عارضة" else None
    def has_pw(self): return bool(self.q("SELECT v FROM settings WHERE k='pw'"))
    def _h(self, pw, salt): return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100000).hex()
    def set_pw(self, pw):
        if not pw: return self.x("DELETE FROM settings WHERE k='pw'")
        salt = secrets.token_hex(8)
        self.x("INSERT OR REPLACE INTO settings(k,v) VALUES('pw',?)", salt + ":" + self._h(pw, salt))
    def check_pw(self, pw):
        r = self.q("SELECT v FROM settings WHERE k='pw'")
        if not r: return True
        salt, h = r[0]["v"].split(":")
        return secrets.compare_digest(h, self._h(pw, salt))
    def del_leave(self, lid):
        r = self.q("SELECT l.*, p.name FROM leaves l JOIN people p ON p.id=l.pid WHERE l.id=?", lid)
        if r: self.log("حذف أجازة", f"{r[0]['name']} | {r[0]['typ']} | {r[0]['d1']} → {r[0]['d2']}")
        self.x("DELETE FROM leaves WHERE id=?", lid)
    def move_person(self, pid, d):
        peers = self.q("SELECT id,pos FROM people WHERE gid=? ORDER BY pos,id", self.get_person(pid)["gid"])
        ids = [r["id"] for r in peers]; i = ids.index(pid); j = i + d
        if not 0 <= j < len(ids): return
        pa, pb = peers[i]["pos"], peers[j]["pos"]
        self.x("UPDATE people SET pos=? WHERE id=?", pb, ids[i]); self.x("UPDATE people SET pos=? WHERE id=?", pa, ids[j])
    def returning(self, day):
        return self.q("SELECT p.name,p.rank,l.typ FROM leaves l JOIN people p ON p.id=l.pid WHERE l.d2=? ORDER BY p.pos", day)
    def stats(self, p1, p2):
        rows = self.q("""SELECT p.name, g.name gname, l.typ, SUM(julianday(MIN(l.d2,?))-julianday(MAX(l.d1,?))+1) n
            FROM leaves l JOIN people p ON p.id=l.pid JOIN groups g ON g.id=p.gid
            WHERE l.d1<=? AND l.d2>=? GROUP BY p.id, l.typ ORDER BY g.id, p.pos""", p2, p1, p2, p1)
        out = {}
        for r in rows:
            o = out.setdefault(r["name"], dict(name=r["name"], group=r["gname"], total=0, types={}))
            o["total"] += int(r["n"]); o["types"][r["typ"]] = int(r["n"])
        return list(out.values())
    def auto_backup(self, keep=10):
        if self.path == ":memory:": return
        self.c.commit(); d = os.path.join(os.path.dirname(os.path.abspath(self.path)), "backups"); os.makedirs(d, exist_ok=True)
        dst = sqlite3.connect(os.path.join(d, "tamam_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S") + ".db")); self.c.backup(dst); dst.close()
        for f in sorted(os.listdir(d))[:-keep]: os.remove(os.path.join(d, f))
    def archive(self):
        return self.q("""SELECT l.*, p.name, p.rank, g.cat, CAST(julianday(d2)-julianday(d1)+1 AS INT) days
                         FROM leaves l JOIN people p ON p.id=l.pid JOIN groups g ON g.id=p.gid ORDER BY d1 DESC, l.id DESC""")

    # ---- منطق التمام (نفس منطق الشيت)
    def status(self, pid, day):
        r = self.q("SELECT typ,d1,d2 FROM leaves WHERE pid=? AND d1<=? AND d2>=? ORDER BY d2 DESC LIMIT 1", pid, day, day)
        return (r[0]["typ"], r[0]["d1"], r[0]["d2"]) if r else (OK, "", "")

    def balance(self, pid):
        def used(t):
            return self.q("SELECT COALESCE(SUM(julianday(d2)-julianday(d1)+1),0) s FROM leaves WHERE pid=? AND typ=?", pid, t)[0]["s"]
        return int(ANNUAL - used("سنوية")), int(CASUAL - used("عارضة"))

    def roll(self, day):
        out = []
        for g in self.groups():
            rows = []
            for i, p in enumerate([p for p in self.people() if p["gid"] == g["id"]], 1):
                st, d1, d2 = self.status(p["id"], day)
                rows.append((i, p["rank"], p["name"], st, d1, d2, p["id"]))
            pres = sum(1 for r in rows if r[3] == OK)
            out.append(dict(group=g["name"], kind=g["kind"], rows=rows, strength=len(rows), present=pres, out=len(rows) - pres))
        return out

# ---- صفحات الطباعة (HTML عربي RTL يفتح في المتصفح)
CSS = "@page{size:A4 landscape;margin:10mm}.cols{column-count:2;column-gap:20px}.blk{break-inside:avoid}body{font-family:Arial;direction:rtl;margin:20px}table{border-collapse:collapse;width:100%;margin-bottom:14px}td,th{border:1px solid #000;padding:4px 8px;text-align:center}th{background:#ddd}h3{margin:10px 0 4px}"

def roll_html(store, day):
    h = [f"<html dir=rtl><meta charset=utf-8><style>{CSS}</style><body><h2>التمام — {html.escape(day)}</h2><div class=cols>"]
    T = [0, 0, 0]
    for g in store.roll(day):
        T[0] += g["strength"]; T[1] += g["present"]; T[2] += g["out"]
        h.append(f"<div class=blk><h3>{html.escape(g['group'])} — قوة {g['strength']} | موجود {g['present']} | خارج {g['out']}</h3>")
        h.append("<table><tr><th>م<th>الرتبة<th>الاسم<th>التمام<th>من<th>إلى</tr>")
        for n, rk, nm, st, d1, d2, _ in g["rows"]:
            h.append(f"<tr><td>{n}<td>{html.escape(rk)}<td>{html.escape(nm)}<td>{html.escape(st)}<td>{d1}<td>{d2}</tr>")
        h.append("</table></div>")
    h.append("</div>")
    for k in KINDS:
        gs = [g for g in store.roll(day) if g["kind"] == k]
        if len(gs) > 0 and len({g["kind"] for g in store.roll(day)}) > 1:
            h.append(f"<h3>إجمالي {k} — قوة {sum(g['strength'] for g in gs)} | موجود {sum(g['present'] for g in gs)} | خارج {sum(g['out'] for g in gs)}</h3>")
    h.append(f"<h3>الإجمالي — قوة {T[0]} | موجود {T[1]} | خارج {T[2]}</h3></body></html>")
    return "".join(h)

def permit_html(store, lid):
    r = store.q("SELECT l.*, p.name, p.rank FROM leaves l JOIN people p ON p.id=l.pid WHERE l.id=?", lid)[0]
    e = html.escape
    return (f"<html dir=rtl><meta charset=utf-8><style>{CSS}div{{border:2px solid #000;padding:20px;width:420px;margin:30px auto;line-height:2.2}}</style><body>"
            f"<div><h2 style='text-align:center'>تصريح غياب عن الوحدة</h2>درجة: {e(r['rank'])}<br>إسم: {e(r['name'])}<br>"
            f"يصرح للمذكور بالغياب في الفترة<br>من: {r['d1']} &nbsp; إلى: {r['d2']}<br>نوع الأجازة: {e(r['typ'])} &nbsp; رقم التصريح: {e(r['permit'] or '')}"
            f"<br><br><b>يعتمـــد</b></div></body></html>")


# ---- اليومية العددية: قوة/موجود/خارج + تفصيل الخارج بالنوع لكل مجموعة
def daily(store, day):
    rows = []
    for g in store.roll(day):
        cnt = {}
        for r in g["rows"]:
            if r[3] != OK: cnt[r[3]] = cnt.get(r[3], 0) + 1
        rows.append((g["group"], g["kind"], g["strength"], g["present"], g["out"], cnt))
    types = sorted({t for r in rows for t in r[5]})
    return rows, types

def daily_html(store, day):
    rows, types = daily(store, day)
    h = [f"<html dir=rtl><meta charset=utf-8><style>{CSS}</style><body><h2>يومية عددية — {day}</h2><table><tr><th>المجموعة<th>النوع<th>قوة<th>موجود<th>خارج" + "".join(f"<th>{html.escape(t)}" for t in types) + "</tr>"]
    tot = [0, 0, 0]; tt = {t: 0 for t in types}
    for g, k, a, b, c, cnt in rows:
        tot = [tot[0]+a, tot[1]+b, tot[2]+c]
        for t in types: tt[t] += cnt.get(t, 0)
        h.append(f"<tr><td>{html.escape(g)}<td>{k}<td>{a}<td>{b}<td>{c}" + "".join(f"<td>{cnt.get(t,0)}" for t in types) + "</tr>")
    h.append(f"<tr><th>الإجمالي<th><th>{tot[0]}<th>{tot[1]}<th>{tot[2]}" + "".join(f"<th>{tt[t]}" for t in types) + "</tr></table></body></html>")
    return "".join(h)

def permits_html(store, day):
    """كل تصاريح الأجازات السارية في اليوم، 3 في الصف (زي شيت التصريح)"""
    ls = store.q("""SELECT l.*, p.name, p.rank FROM leaves l JOIN people p ON p.id=l.pid
                    WHERE d1<=? AND d2>=? ORDER BY p.id""", day, day)
    e = html.escape
    cells = [f"<td style='vertical-align:top;border:2px solid #000;width:33%;line-height:2'><b>تصريح غياب عن الوحدة</b><br>درجة: {e(r['rank'])}<br>إسم: {e(r['name'])}<br>"
             f"يصرح بالغياب من {r['d1']} إلى {r['d2']}<br>النوع: {e(r['typ'])} — رقم: {e(r['permit'] or '')}<br><br><b>يعتمـــد</b></td>" for r in ls]
    while len(cells) % 3: cells.append("<td></td>")
    body = "".join("<tr>" + "".join(cells[i:i+3]) + "</tr>" for i in range(0, len(cells), 3))
    return f"<html dir=rtl><meta charset=utf-8><style>{CSS}</style><body><table style='border:0'>{body}</table></body></html>"

# ---- إكسل: تصدير التمام / استيراد أفراد وأجازات
def export_xlsx(store, day, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active; ws.title = "التمام"; ws.sheet_view.rightToLeft = True
    ws.append(["المجموعة", "النوع", "م", "الرتبة", "الاسم", "التمام", "من", "إلى"])
    for c in ws[1]: c.font = Font(bold=True, name="Arial")
    for g in store.roll(day):
        for n, rk, nm, st, d1, d2, _ in g["rows"]: ws.append([g["group"], g["kind"], n, rk, nm, st, d1, d2])
        ws.append([g["group"], "", "", "قوة/موجود/خارج", "", f"{g['strength']}/{g['present']}/{g['out']}"])
    w2 = wb.create_sheet("الأرشيف"); w2.sheet_view.rightToLeft = True
    w2.append(["الاسم", "الرتبة", "النوع", "من", "إلى", "الأيام", "رقم التصريح"])
    for r in store.archive(): w2.append([r["name"], r["rank"], r["typ"], r["d1"], r["d2"], r["days"], r["permit"]])
    wb.save(path)

def import_xlsx(store, path):
    """أعمدة الصف الأول: المجموعة | الرتبة | الاسم | [من | إلى | النوع]  → (أفراد، أجازات)"""
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True).active
    np_ = nl = 0
    ds = lambda v: v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v or "").strip()[:10]
    for row in list(ws.iter_rows(values_only=True))[1:]:
        if not row or not row[2]: continue
        g, rk, nm = (str(row[0] or "عام").strip(), str(row[1] or "").strip(), str(row[2]).strip())
        gr = store.q("SELECT id FROM groups WHERE name=?", g)
        gid = gr[0]["id"] if gr else store.add_group(g)
        pr = store.q("SELECT id FROM people WHERE name=?", nm)
        pid = pr[0]["id"] if pr else store.add_person(gid, rk, nm); np_ += 0 if pr else 1
        if len(row) >= 6 and row[3] and row[4]:
            store.add_leave(pid, ds(row[3]), ds(row[4]), str(row[5] or "راحة")); nl += 1
    return np_, nl


# ---- استيراد من الشيت الأصلي مباشرة (Lr + أطقم + شيتات الأرشيف)
_HDR = {"م", "رتبة/ درجة", "رتبه/ درجة", "الدرجة", "درجة", "رتبة", "رتبه", "أسم", "الأسم", "الإسم", "الاسم", "اسم", "من", "إلي", "إلى",
        "ع.أ.الأجازة", "تمام", "التمام", "التسكين", "رصيد السنوية", "رصيد العارضة", "عدد.أ.أجازة", "رقم التصريح", "تسريح", "C", "تحاليل",
        "القوة", "الموجود", "الخارج", "البيان", "إجمالي", "الإجمالي", "الإجمالى", "قوة", "موجود", "خارج", "الموافق"}

def _s(v):
    v = getattr(v, "text", v)
    if not isinstance(v, str) or v.startswith("="): return ""
    return " ".join(v.split())

def _d(v):
    return v.strftime("%Y-%m-%d") if isinstance(v, dt.date) and v.year >= 2000 else None

def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)

def import_original(store, path):
    from openpyxl import load_workbook
    wf = load_workbook(path); wv = load_workbook(path, data_only=True)
    res = dict(groups=0, people=0, leaves=0, skipped=0, notes=[])
    used, dflt, pcat = {}, [0], {}
    store.quiet = True

    def group(name, kind):
        n = used.get((name, kind), 0) + 1; used[(name, kind)] = n
        full = name if n == 1 else f"{name} ({n})"
        r = store.q("SELECT id FROM groups WHERE name=?", full)
        if r: return r[0]["id"]
        res["groups"] += 1; return store.add_group(full, kind)

    def newdef(kind):
        dflt[0] += 1; return group(f"مجموعة {dflt[0]}" if kind == "فرع" else f"طقم {dflt[0]}", kind)

    def person(gid, rank, name, **x):
        r = store.q("SELECT id FROM people WHERE name=?", name)
        if r: return r[0]["id"]
        pid = store.add_person(gid, rank, name); res["people"] += 1
        x = {k: v for k, v in x.items() if v}
        if x: store.update_person(pid, **x)
        return pid

    def leave(pid, d1, d2, typ, permit=""):
        if not d1 or not d2 or d2 < d1: return
        if store.q("SELECT 1 FROM leaves WHERE pid=? AND d1=? AND d2=? AND typ=?", pid, d1, d2, typ): return
        store.add_leave(pid, d1, d2, typ, permit); res["leaves"] += 1

    names = {n.strip().lower(): n for n in wf.sheetnames}
    try:
        # --- Lr: الأفراد + الأجازة الحالية (نوعها بيتقرا من صيغة عمود التمام)
        if "lr" in names:
            ws = wf[names["lr"]]; cur = None; last = None
            for r in range(1, ws.max_row + 1):
                A, name = ws.cell(r, 1).value, _s(ws.cell(r, 3).value)
                if _s(A) == "م": cur = None; last = None; continue
                if name and _num(A) and name not in _HDR:
                    if cur is None or (A == 1 and last is not None and last >= 1): cur = newdef("فرع")
                    last = A
                    gv = ws.cell(r, 7).value; m = re.search(r'>=\s*1\s*,\s*"([^"]+)"', str(getattr(gv, "text", gv) or ""))
                    L, M = ws.cell(r, 12).value, ws.cell(r, 13).value
                    pid = person(cur, _s(ws.cell(r, 2).value), name, housing=_s(ws.cell(r, 8).value),
                                 promo=_s(L) if isinstance(L, str) and "ترقي" in L else "", disc=_d(M) or _s(M),
                                 c=_s(ws.cell(r, 14).value), tests=_s(ws.cell(r, 15).value))
                    leave(pid, _d(ws.cell(r, 4).value), _d(ws.cell(r, 5).value), m.group(1) if m else "راحة", str(int(L)) if _num(L) else "")
                elif not name and not _num(A):
                    for col in (6, 7):
                        t = _s(ws.cell(r, col).value)
                        if t and t not in _HDR: cur = group(t, "فرع"); last = None; break
        # --- أطقم: اسم الطقم من الخلية المدموجة في عمود A
        if "أطقم" in names:
            ws = wf[names["أطقم"]]; amap = {}
            for mr in ws.merged_cells.ranges:
                if mr.min_col == 1 and mr.max_col == 1:
                    for r in range(mr.min_row, mr.max_row + 1): amap[r] = _s(ws.cell(mr.min_row, 1).value) or f"طقم {mr.min_row}"
            gcache = {}
            for r in range(1, ws.max_row + 1):
                name = _s(ws.cell(r, 4).value)
                if not name or name in _HDR or not _num(ws.cell(r, 2).value): continue
                gn = amap.get(r, "طقم (غير محدد)")
                if gn not in gcache: gcache[gn] = group(gn, "طقم")
                K = ws.cell(r, 11).value
                pid = person(gcache[gn], _s(ws.cell(r, 3).value), name)
                leave(pid, _d(ws.cell(r, 5).value), _d(ws.cell(r, 6).value), _s(ws.cell(r, 12).value) or "راحة", str(int(K)) if _num(K) else "")
        # --- شيتات الأرشيف: كل الأجازات القديمة (بتحدد رصيد السنوية والعارضة)
        other = None
        for sn in wf.sheetnames:
            if "أرشيف" not in sn: continue
            cat = "جنود" if "جنود" in sn else "ضباط صف" if "صف" in sn else "ضباط"
            ws = wv[sn]
            for r in range(2, ws.max_row + 1):
                name = _s(ws.cell(r, 3).value); d1, d2 = _d(ws.cell(r, 4).value), _d(ws.cell(r, 5).value)
                if not name or not d1 or not d2 or d2 < d1: continue
                typ = _s(ws.cell(r, 7).value)
                if not typ:
                    days = (parse(d2) - parse(d1)).days
                    typ = "ميدانية" if cat == "جنود" else ("راحة" if days <= 4 else "ميدانية") if cat == "ضباط صف" else "راحة"
                if not store.q("SELECT 1 FROM people WHERE name=?", name) and other is None: other = group("غير مصنّف", "فرع")
                pid = person(other, _s(ws.cell(r, 2).value), name); pcat[pid] = cat
                leave(pid, d1, d2, typ)
        # فئة كل مجموعة = الأكتر تكراراً بين أفرادها في شيتات الأرشيف
        per = {}
        for pid, cat in pcat.items():
            g = store.get_person(pid)["gid"]; per.setdefault(g, {}); per[g][cat] = per[g].get(cat, 0) + 1
        for g, cnt in per.items():
            if not store.q("SELECT cat FROM groups WHERE id=?", g)[0]["cat"]:
                store.x("UPDATE groups SET cat=? WHERE id=?", max(cnt, key=cnt.get), g)
        if res["groups"]: res["notes"].append("أسماء المجموعات اتاخدت من عناوين الشيت (محور/ملحق...) أو اتسمّت تلقائي — عدّلها من تبويب الأفراد.")
    finally:
        store.quiet = False
    store.log("استيراد من الشيت الأصلي", f"{res['people']} فرد، {res['leaves']} أجازة")
    return res
