# -*- coding: utf-8 -*-
import os, tempfile, webbrowser, datetime as dt
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import shutil
from tamam_core import (Store, TYPES, KINDS, XF, OK, DB, roll_html, permit_html, permits_html, daily_html, daily,
                        export_xlsx, import_xlsx, import_original, parse, CATS)

COLORS = {"راحة": "#e3f2fd", "فرقة": "#fff3cd", "ميدانية": "#e8f5e9", "عيادة": "#fde2e2", "سنوية": "#ede7f6", "عارضة": "#fce4ec", "مبيت": "#e0f7fa", "مندوب": "#f3e5f5"}

ARCCOLS = [("name", "الاسم", 200), ("typ", "النوع", 90), ("d1", "من", 100), ("d2", "إلى", 100), ("days", "الأيام", 60), ("permit", "رقم التصريح", 100)]

def form(parent, title, fields):
    """fields: (key, label, values|None, default) -> dict أو None"""
    w = tk.Toplevel(parent); w.title(title); w.transient(parent); w.grab_set(); w.resizable(False, False)
    vs, out = {}, {}
    for i, (k, lab, vals, dflt) in enumerate(fields):
        ttk.Label(w, text=lab).grid(row=i, column=1, padx=8, pady=4, sticky="e")
        v = tk.StringVar(value=dflt); vs[k] = v
        wid = ttk.Combobox(w, textvariable=v, values=vals, state=("normal" if k.startswith("free") else "readonly")) if vals else ttk.Entry(w, textvariable=v, justify="right")
        wid.grid(row=i, column=0, padx=8, pady=4)
    def ok():
        out.update({k: v.get().strip() for k, v in vs.items()}); w.destroy()
    ttk.Button(w, text="حفظ", command=ok).grid(row=len(fields), column=0, columnspan=2, pady=8)
    parent.wait_window(w)
    return out or None

def show_html(content):
    f = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    f.write(content); f.close(); webbrowser.open("file://" + f.name)

class App(tk.Tk):
    def __init__(s):
        super().__init__(); s.title("برنامج التمام"); s.geometry("1050x640"); s.st = Store(); s.login()
        top = ttk.Frame(s); top.pack(fill="x", padx=8, pady=6)
        s.day = tk.StringVar(value=str(dt.date.today() + dt.timedelta(days=1)))  # زي الشيت: اليوم + 1
        ttk.Label(top, text="تمام يوم (YYYY-MM-DD):").pack(side="right")
        ttk.Entry(top, textvariable=s.day, width=12, justify="center").pack(side="right", padx=4)
        ttk.Button(top, text="تحديث", command=s.refresh).pack(side="right")
        ttk.Button(top, text="تراجع (Ctrl+Z)", command=lambda: s.guard(s.undo)).pack(side="left")
        ttk.Button(top, text="الراجعين", command=lambda: s.guard(s.returning)).pack(side="left", padx=4)
        s.bind("<Control-z>", lambda e: s.guard(s.undo))
        mb = tk.Menu(s); s.config(menu=mb)
        mf = tk.Menu(mb, tearoff=0); mb.add_cascade(label="ملف", menu=mf)
        for lab, cmd in (("استيراد من الشيت الأصلي", s.imp_orig), ("استيراد Excel بسيط", s.imp), ("تصدير Excel", s.export), ("نسخة احتياطية", s.backup), ("كلمة السر", s.set_pw)):
            mf.add_command(label=lab, command=lambda c=cmd: s.guard(c))
        mp = tk.Menu(mb, tearoff=0); mb.add_cascade(label="طباعة", menu=mp)
        for lab, fn in (("التمام", roll_html), ("اليومية العددية", daily_html), ("تصاريح اليوم", permits_html)):
            mp.add_command(label=lab, command=lambda f=fn: s.guard(lambda: show_html(f(s.st, s.dkey()))))
        nb = ttk.Notebook(s); nb.pack(fill="both", expand=True, padx=8, pady=4)
        s.t1, s.t2, s.t3, s.t4, s.t5, s.t6 = [ttk.Frame(nb) for _ in range(6)]
        for t, n in ((s.t1, "التمام"), (s.t2, "الأفراد والمجموعات"), (s.t3, "أرشيف الأجازات"), (s.t4, "اليومية العددية"), (s.t5, "إحصائيات"), (s.t6, "سجل التعديلات")): nb.add(t, text=n)
        s.q1, s.q2 = tk.StringVar(), tk.StringVar()
        for t_, v_ in ((s.t1, s.q1), (s.t3, s.q2)):
            f_ = ttk.Frame(t_); f_.pack(fill="x", padx=4, pady=2)
            ttk.Label(f_, text="بحث:").pack(side="right"); ttk.Entry(f_, textvariable=v_, justify="right").pack(side="right", fill="x", expand=True, padx=4)
            v_.trace_add("write", lambda *x: s.refresh())
        s.roll = s.mk(s.t1, [("grp", "المجموعة", 120), ("n", "م", 40), ("rank", "الرتبة", 110), ("name", "الاسم", 220), ("st", "التمام", 100), ("d1", "من", 100), ("d2", "إلى", 100)])
        s.roll.tag_configure("out", background="#fde2e2")
        for t_, col in COLORS.items(): s.roll.tag_configure(t_, background=col)
        s.sum = ttk.Label(s.t1, font=("Arial", 11, "bold")); s.sum.pack(pady=4)
        s.btns(s.t1, [("إضافة أجازة للمحدد", s.add_leave)])
        s.ppl = s.mk(s.t2, [("grp", "المجموعة", 120), ("rank", "الرتبة", 110), ("name", "الاسم", 220), ("ann", "رصيد السنوية", 90), ("cas", "رصيد العارضة", 90), ("housing", "التسكين", 80), ("promo", "ترقي", 80), ("disc", "تسريح", 80), ("c", "C", 50), ("tests", "تحاليل", 70)])
        s.btns(s.t2, [("مجموعة جديدة", s.add_group), ("فرد جديد", s.add_person), ("تعديل المجموعة", s.edit_group), ("تعديل الفرد المحدد", s.edit_person), ("حذف الفرد المحدد", s.del_person), ("▲ فوق", lambda: s.move(-1)), ("▼ تحت", lambda: s.move(1))])
        s.anb = ttk.Notebook(s.t3); s.anb.pack(fill="both", expand=True); s.arcs = {}
        for c_ in ["الكل"] + CATS + ["أخرى"]:
            fr = ttk.Frame(s.anb); s.anb.add(fr, text=c_); s.arcs[c_] = s.mk(fr, ARCCOLS)
        s.btns(s.t3, [("طباعة تصريح المحدد", s.print_permit), ("حذف الأجازة المحددة", s.del_leave)])
        s.dly = s.mk(s.t4, [("grp", "المجموعة", 140), ("kind", "النوع", 60), ("a", "قوة", 60), ("b", "موجود", 60), ("c", "خارج", 60), ("det", "تفصيل الخارج", 400)])
        s.stv = tk.StringVar(value=dt.date.today().strftime("%Y-%m"))
        f = ttk.Frame(s.t5); f.pack(fill="x", pady=4)
        ttk.Label(f, text="الفترة (2026 أو 2026-12):").pack(side="right")
        ttk.Entry(f, textvariable=s.stv, width=10, justify="center").pack(side="right", padx=4)
        ttk.Button(f, text="حساب", command=s.refresh).pack(side="right")
        s.sta = s.mk(s.t5, [("name", "الاسم", 200), ("grp", "المجموعة", 120), ("tot", "إجمالي الأيام", 90), ("det", "التفصيل", 400)])
        s.lg = s.mk(s.t6, [("ts", "الوقت", 150), ("act", "الإجراء", 140), ("det", "التفاصيل", 500)])
        s.protocol("WM_DELETE_WINDOW", s.on_close)
        s.refresh()

    def on_close(s):
        try: s.st.auto_backup()
        except Exception: pass
        s.destroy()

    def period(s):
        import calendar
        v = s.stv.get().strip()
        if len(v) == 4: return f"{v}-01-01", f"{v}-12-31"
        y, m = map(int, v.split("-")); return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"

    def move(s, d):
        pid = s.sel(s.ppl); s.st.snapshot(); s.st.move_person(pid, d); s.refresh(); s.ppl.selection_set(str(pid))

    def returning(s):
        d = s.dkey(); rs = s.st.returning(d)
        messagebox.showinfo("الراجعين", (f"أجازاتهم بتنتهي يوم {d}:\n" + "\n".join(f"{r['rank']} {r['name']} ({r['typ']})" for r in rs)) if rs else "مفيش أجازات بتنتهي في اليوم ده")

    def mk(s, parent, cols):
        t = ttk.Treeview(parent, columns=[c[0] for c in cols], show="headings", displaycolumns=[c[0] for c in cols][::-1])
        for k, lab, wd in cols: t.heading(k, text=lab); t.column(k, width=wd, anchor="center")
        t.pack(fill="both", expand=True, padx=4, pady=4); return t

    def btns(s, parent, items):
        f = ttk.Frame(parent); f.pack(fill="x", pady=4)
        for lab, cmd in items: ttk.Button(f, text=lab, command=lambda c=cmd: s.guard(c)).pack(side="right", padx=4)

    def guard(s, fn):
        try: fn()
        except Exception as e: messagebox.showerror("خطأ", str(e))

    def dkey(s): return str(parse(s.day.get()))

    def sel(s, tree):
        x = tree.selection()
        if not x: raise ValueError("اختار صف الأول")
        return int(x[0])

    def refresh(s):
        for t in (s.roll, s.ppl, s.dly, s.sta, s.lg, *s.arcs.values()): t.delete(*t.get_children())
        try: d = s.dkey()
        except Exception: return messagebox.showerror("خطأ", "التاريخ لازم يبقى بالشكل 2026-12-19")
        T = [0, 0, 0]; parts = []; q1 = s.q1.get().strip(); q2 = s.q2.get().strip()
        for g in s.st.roll(d):
            for n, rk, nm, st, d1, d2, pid in g["rows"]:
                if q1 and q1 not in f"{nm} {rk} {st} {g['group']}": continue
                s.roll.insert("", "end", iid=str(pid), values=(g["group"], n, rk, nm, st, d1, d2), tags=("" if st == OK else (st if st in COLORS else "out"),))
            parts.append(f"{g['group']}: قوة {g['strength']} / موجود {g['present']} / خارج {g['out']}")
            T = [T[0] + g["strength"], T[1] + g["present"], T[2] + g["out"]]
        s.sum.config(text="   |   ".join(parts + [f"الإجمالي: قوة {T[0]} / موجود {T[1]} / خارج {T[2]}"]))
        for p in s.st.people():
            a, c = s.st.balance(p["id"]); s.ppl.insert("", "end", iid=str(p["id"]), values=(p["gname"], p["rank"], p["name"], a, c, p["housing"], p["promo"], p["disc"], p["c"], p["tests"]))
        try:
            for i, o in enumerate(s.st.stats(*s.period())):
                s.sta.insert("", "end", iid=str(i), values=(o["name"], o["group"], o["total"], "، ".join(f"{t}: {n}" for t, n in o["types"].items())))
        except Exception: pass
        for r in s.st.logs(): s.lg.insert("", "end", iid="l" + str(r["id"]), values=(r["ts"], r["act"], r["det"]))
        for i, (g, k, a, b, c, cnt) in enumerate(daily(s.st, d)[0]):
            s.dly.insert("", "end", iid=str(i), values=(g, k, a, b, c, "، ".join(f"{t}: {n}" for t, n in cnt.items())))
        for r in s.st.archive():
            if q2 and q2 not in f"{r['name']} {r['typ']} {r['rank']} {r['permit'] or ''}": continue
            v = (r["name"], r["typ"], r["d1"], r["d2"], r["days"], r["permit"] or "")
            s.arcs["الكل"].insert("", "end", iid=str(r["id"]), values=v)
            s.arcs[r["cat"] if r["cat"] in CATS else "أخرى"].insert("", "end", iid=str(r["id"]), values=v)

    def add_group(s):
        r = form(s, "مجموعة جديدة", [("n", "اسم المجموعة", None, ""), ("k", "النوع (فرع/طقم)", KINDS, KINDS[0]), ("free_c", "الفئة (للأرشيف)", [""] + CATS, "")])
        if r and r["n"]: s.st.snapshot(); s.st.add_group(r["n"], r["k"], r["free_c"]); s.refresh()

    def edit_group(s):
        gs = {g["name"]: g for g in s.st.groups()}
        if not gs: raise ValueError("مفيش مجموعات")
        sel = form(s, "اختار المجموعة", [("g", "المجموعة", list(gs), list(gs)[0])])
        if not sel: return
        g = gs[sel["g"]]
        r = form(s, "تعديل المجموعة", [("n", "الاسم", None, g["name"]), ("k", "النوع (فرع/طقم)", KINDS, g["kind"]), ("free_c", "الفئة (للأرشيف)", [""] + CATS, g["cat"] or "")])
        if r and r["n"]: s.st.snapshot(); s.st.update_group(g["id"], r["n"], r["k"], r["free_c"]); s.refresh()

    def add_person(s):
        gs = {g["name"]: g["id"] for g in s.st.groups()}
        if not gs: raise ValueError("أضف مجموعة الأول")
        r = form(s, "فرد جديد", [("g", "المجموعة", list(gs), list(gs)[0]), ("rk", "الرتبة/الدرجة", None, ""), ("n", "الاسم", None, "")] + s.xfields({}))
        if r and r["n"]:
            s.st.snapshot(); pid = s.st.add_person(gs[r["g"]], r["rk"], r["n"]); s.st.update_person(pid, **{k: r[k] for k in XF}); s.refresh()

    def xfields(s, p):
        return [(k, lab, None, p[k] if p else "") for k, lab in (("housing", "التسكين"), ("promo", "ترقي"), ("disc", "تسريح"), ("c", "C"), ("tests", "تحاليل"))]

    def edit_person(s):
        pid = s.sel(s.ppl); p = s.st.get_person(pid)
        gs = {g["name"]: g["id"] for g in s.st.groups()}; cur = [n for n, i in gs.items() if i == p["gid"]][0]
        r = form(s, "تعديل فرد", [("g", "المجموعة", list(gs), cur), ("rk", "الرتبة/الدرجة", None, p["rank"]), ("n", "الاسم", None, p["name"])] + s.xfields(p))
        if r and r["n"]:
            s.st.snapshot(); s.st.update_person(pid, gid=gs[r["g"]], rank=r["rk"], name=r["n"], **{k: r[k] for k in XF}); s.refresh()

    def export(s):
        f = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")], initialfile="tamam.xlsx")
        if f: export_xlsx(s.st, s.dkey(), f); messagebox.showinfo("تم", "اتصدّر الملف")

    def imp(s):
        f = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx")])
        if f:
            s.st.snapshot(); a, b = import_xlsx(s.st, f); s.refresh(); messagebox.showinfo("تم", f"أفراد جدد: {a} | أجازات: {b}\n(الأعمدة: المجموعة، الرتبة، الاسم، من، إلى، النوع)")

    def imp_orig(s):
        f = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx *.xlsm")])
        if not f: return
        s.st.snapshot(); r = import_original(s.st, f); s.refresh()
        messagebox.showinfo("تم الاستيراد", f"مجموعات: {r['groups']}\nأفراد: {r['people']}\nأجازات: {r['leaves']}\n" + "\n".join(r["notes"]) + "\n\nتقدر تتراجع بـ Ctrl+Z.")

    def cur_arc(s):
        return list(s.arcs.values())[s.anb.index(s.anb.select())]

    def undo(s):
        if s.st.undo(): s.refresh()
        else: messagebox.showinfo("تراجع", "مفيش عمليات للتراجع عنها")

    def backup(s):
        f = filedialog.asksaveasfilename(defaultextension=".db", initialfile="tamam_backup.db")
        if f: s.st.c.commit(); shutil.copy(DB, f); messagebox.showinfo("تم", "اتعملت نسخة احتياطية")

    def del_person(s):
        pid = s.sel(s.ppl)
        if messagebox.askyesno("تأكيد", "حذف الفرد وكل أجازاته؟"): s.st.snapshot(); s.st.del_person(pid); s.refresh()

    def add_leave(s):
        ids = [int(i) for i in s.roll.selection()]
        if not ids: raise ValueError("اختار فرد أو أكتر الأول (ممكن تحدد أكتر من واحد)")
        d = s.dkey()
        r = form(s, f"أجازة جديدة ({len(ids)} فرد)", [("free_t", "النوع", TYPES, TYPES[0]), ("a", "من", None, d), ("b", "إلى", None, d), ("p", "رقم التصريح", None, "")])
        if not r: return
        a, b, t = r["a"], r["b"], r["free_t"]
        if parse(b) < parse(a): raise ValueError("تاريخ النهاية قبل البداية")
        ok, skip, warn = [], [], []
        for pid in ids:
            nm = s.st.get_person(pid)["name"]
            if s.st.overlaps(pid, a, b): skip.append(nm); continue
            left = s.st.after_balance(pid, t, a, b)
            if left is not None and left < 0: warn.append(f"{nm} (الرصيد هيبقى {left})")
            ok.append(pid)
        if warn and not messagebox.askyesno("تنبيه رصيد", "الرصيد هيبقى بالسالب:\n" + "\n".join(warn) + "\nتكمّل؟"): return
        s.st.snapshot()
        for pid in ok: s.st.add_leave(pid, a, b, t, r["p"])
        s.refresh()
        if skip: messagebox.showwarning("اتخطّى", "فيه أجازة متداخلة عند:\n" + "\n".join(skip))

    def login(s):
        if not s.st.has_pw(): return
        for _ in range(3):
            pw = simpledialog.askstring("دخول", "كلمة السر:", show="*", parent=s)
            if pw is None: break
            if s.st.check_pw(pw): return
            messagebox.showerror("خطأ", "كلمة السر غلط")
        s.destroy(); raise SystemExit

    def set_pw(s):
        pw = simpledialog.askstring("كلمة السر", "اكتب كلمة سر جديدة (سيبها فاضية للإلغاء):", show="*", parent=s)
        if pw is not None: s.st.set_pw(pw); messagebox.showinfo("تم", "اتحفظت كلمة السر" if pw else "اتلغت كلمة السر")

    def del_leave(s):
        lid = s.sel(s.cur_arc())
        if messagebox.askyesno("تأكيد", "حذف الأجازة؟"): s.st.snapshot(); s.st.del_leave(lid); s.refresh()

    def print_permit(s): show_html(permit_html(s.st, s.sel(s.cur_arc())))

if __name__ == "__main__":
    App().mainloop()
