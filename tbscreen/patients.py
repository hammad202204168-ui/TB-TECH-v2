"""Patient records: every saved screening is a visit under a clinic reference code, so a later visit can be compared with the earlier ones.
Stored: reference code, date, age, sex, TB history, symptoms, CRP, CAD, X-ray level, result levels and positions, and the laboratory outcome when entered.
Never stored: names, ID numbers (the reference code is checked) and the X-ray picture itself.
A WhatsApp number is kept only when the person typed it together with a consent tick, in its own table (shares), never in the CSV export, and it is deleted with the record."""
import json, os, re, sqlite3, secrets, datetime as dt
from . import store

REF_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,39}$")
LV = {"Lower": 0, "Intermediate": 1, "Higher": 2}


def valid_ref(ref):
    ref = (ref or "").strip()
    if not ref: raise ValueError("ref_required")
    if not REF_OK.match(ref): raise ValueError("ref_format")
    if re.search(r"\d{9,}", ref.replace("-", "").replace("/", "")) or re.search(r"\d{5}-\d{7}-\d", ref): raise ValueError("ref_looks_like_id")
    return ref


def _c():
    c = store._c()
    c.execute("""CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT NOT NULL, ts TEXT NOT NULL, age REAL, male INTEGER, tb_history TEXT,
                 symptoms TEXT, crp REAL, cad REAL, mode TEXT, tier TEXT, clinical_band TEXT, clinical_pos REAL, xray_band TEXT, xray_pos REAL,
                 overall TEXT, position REAL, outcome TEXT, version TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS visits_ref ON visits(ref, ts)")
    return c


def save_visit(ref, res, clinical_input, version):
    ref = valid_ref(ref); c_in = clinical_input or {}; cl = res.get("clinical") or {}; xr = res.get("xray") or {}
    syms = {k: bool(c_in.get(k)) for k in ("cough", "fever", "nightsweats", "weightlost", "chestpain")}
    if c_in.get("cough"): syms["cough_dur"] = c_in.get("cough_dur")
    with _c() as c:
        cur = c.execute("INSERT INTO visits(ref,ts,age,male,tb_history,symptoms,crp,cad,mode,tier,clinical_band,clinical_pos,xray_band,xray_pos,overall,position,outcome,version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?)",
                        (ref, dt.datetime.now().isoformat(timespec="seconds"), c_in.get("age"), None if not c_in else int(bool(c_in.get("male"))), c_in.get("tb_history"), json.dumps(syms),
                         c_in.get("crp"), c_in.get("cad"), res["mode"], cl.get("tier"), cl.get("band"), cl.get("position"), xr.get("band"), xr.get("position"), res["overall"], res["position"], version))
        return cur.lastrowid


def _row(r):
    d = dict(r); d["symptoms"] = json.loads(d["symptoms"] or "{}"); d["report_no"] = report_no(d); return d


def history(ref, limit=50):
    ref = (ref or "").strip()
    if not REF_OK.match(ref): return []
    with _c() as c: return [_row(r) for r in c.execute("SELECT * FROM visits WHERE ref=? ORDER BY ts DESC, id DESC LIMIT ?", (ref, limit))][::-1]


def last_visit(ref):
    h = history(ref, 1000); return h[-1] if h else None


def n_symptoms(s): return sum(bool(s.get(k)) for k in ("cough", "fever", "nightsweats", "weightlost", "chestpain"))


def trend(prev, cur):
    """Compare this result with the previous visit. cur: dict(position, overall, mode, tier, symptoms, ts). A screening score is not a measure of disease course:
    the answer is 'improving / similar / worsening score' and a prompt to confirm with the clinician and laboratory."""
    if not prev: return None
    d = round(cur["position"] - prev["position"], 3)
    label = "improving" if d <= -0.10 else "worsening" if d >= 0.10 else "similar"
    if LV[cur["overall"]] < LV[prev["overall"]]: label = "improving" if d < 0 else label
    if LV[cur["overall"]] > LV[prev["overall"]]: label = "worsening" if d > 0 else label
    days = None
    try: days = (dt.datetime.fromisoformat(cur["ts"]) - dt.datetime.fromisoformat(prev["ts"])).days
    except Exception: pass
    return dict(label=label, delta=d, prev_overall=prev["overall"], prev_ts=prev["ts"], prev_position=prev["position"], days=days,
                comparable=bool(prev.get("mode") == cur.get("mode") and prev.get("tier") == cur.get("tier")),
                symptoms_prev=n_symptoms(prev["symptoms"]), symptoms_now=n_symptoms(cur["symptoms"]), prev_outcome=prev.get("outcome"), visits=None)


def set_outcome(visit_id, outcome):
    if outcome not in ("tb", "not_tb"): raise ValueError("outcome")
    with _c() as c:
        if not c.execute("UPDATE visits SET outcome=? WHERE id=?", (outcome, visit_id)).rowcount: raise KeyError(visit_id)


def list_patients(q="", limit=200):
    q = (q or "").strip()
    with _c() as c:
        rows = c.execute("""SELECT v.ref, COUNT(*) AS visits, MAX(v.ts) AS last_ts,
                            (SELECT overall FROM visits w WHERE w.ref=v.ref ORDER BY ts DESC, id DESC LIMIT 1) AS last_overall,
                            (SELECT position FROM visits w WHERE w.ref=v.ref ORDER BY ts DESC, id DESC LIMIT 1) AS last_position
                            FROM visits v WHERE v.ref LIKE ? ESCAPE '\\' GROUP BY v.ref ORDER BY last_ts DESC LIMIT ?""", ("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%", limit)).fetchall()
    return [dict(r) for r in rows]


def delete_patient(ref):
    ref = (ref or "").strip()
    with _c() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM visits WHERE ref=?", (ref,))]
        for i in ids: _sh(c).execute("DELETE FROM shares WHERE visit_id=?", (i,))
        return c.execute("DELETE FROM visits WHERE ref=?", (ref,)).rowcount


def export_rows():
    with _c() as c: return [dict(dict(r), report_no=report_no(dict(r))) for r in c.execute("SELECT * FROM visits ORDER BY ref, ts")]


def delete_all():
    with _c() as c:
        _sh(c).execute("DELETE FROM shares"); c.execute("DELETE FROM visits"); c.execute("CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, visit_id INTEGER NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL)"); c.execute("DELETE FROM feedback")
        try: c.execute("DELETE FROM sqlite_sequence WHERE name IN ('visits','feedback')")
        except Exception: pass


# ---- report numbers: TBL-<year>-<visit id, 6 digits>-<check letter>. Derived from the saved visit, so the number and the backend record always match.
RN = re.compile(r"\bTBL-(\d{4})-(\d{6})-([A-Z])\b")


def _chk(year, vid): return chr(65 + (int(year) * 7 + int(vid) * 13) % 26)


def report_no(visit):
    y = str(visit["ts"])[:4]; return f"TBL-{y}-{int(visit['id']):06d}-{_chk(y, visit['id'])}"


def find_report_no(text):
    """First valid report number inside any text (a typed number or the text of an uploaded report), or None. A number with a wrong check letter is not accepted."""
    for m in RN.finditer((text or "").upper()):
        if _chk(m.group(1), m.group(2)) == m.group(3): return m.group(0)
    return None


def get_visit(vid):
    with _c() as c:
        r = c.execute("SELECT * FROM visits WHERE id=?", (int(vid),)).fetchone()
    return _row(r) if r else None


def by_report_no(no):
    no = find_report_no(no)
    if not no: return None
    v = get_visit(int(RN.match(no).group(2)))
    return v if v and report_no(v) == no else None


# ---- radiologist / clinician feedback on the X-ray attention map, and outcome statistics
def _fb():
    c = _c(); c.execute("CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, visit_id INTEGER NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL)"); return c


def add_feedback(visit_id, kind, value):
    if kind != "xray_heat" or value not in ("agree", "disagree", "unsure"): raise ValueError("feedback")
    if not get_visit(visit_id): raise KeyError(visit_id)
    with _fb() as c:
        c.execute("DELETE FROM feedback WHERE visit_id=? AND kind=?", (visit_id, kind))
        c.execute("INSERT INTO feedback(visit_id,ts,kind,value) VALUES(?,?,?,?)", (visit_id, dt.datetime.now().isoformat(timespec="seconds"), kind, value))


def stats():
    """Counts for the dashboard. Visits with a laboratory outcome are only a subset of the people screened (people who were tested), so the rates below
    describe tested people, not everyone screened (verification bias)."""
    rows = export_rows(); n = len(rows); refs = len({r["ref"] for r in rows})
    levels = {b: sum(r["overall"] == b for r in rows) for b in LV}
    ver = [r for r in rows if r["outcome"] in ("tb", "not_tb")]; out = {}
    for b in LV:
        g = [r for r in ver if r["overall"] == b]; k = sum(r["outcome"] == "tb" for r in g); out[b] = dict(tested=len(g), tb=k, tb_rate=None if not g else round(k / len(g), 3))
    tb = [r for r in ver if r["outcome"] == "tb"]; nt = [r for r in ver if r["outcome"] == "not_tb"]
    flagged = lambda r: r["overall"] != "Lower"
    sens = None if not tb else round(sum(map(flagged, tb)) / len(tb), 3); spec = None if not nt else round(sum(not flagged(r) for r in nt) / len(nt), 3)
    with _fb() as c: fb = {r["value"]: r["n"] for r in c.execute("SELECT value, COUNT(*) AS n FROM feedback GROUP BY value")}
    by_month = {}
    for r in rows: by_month[r["ts"][:7]] = by_month.get(r["ts"][:7], 0) + 1
    return dict(visits=n, patients=refs, levels=levels, tested=len(ver), tb_confirmed=len(tb), by_level=out, flagged_sensitivity=sens, flagged_specificity=spec, feedback=fb, by_month=dict(sorted(by_month.items())))


# ---- sharing: a random link token per saved report (QR code + link), the PDF kept for that link, and an optional WhatsApp number
def _sh(c):
    c.execute("CREATE TABLE IF NOT EXISTS shares(visit_id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, phone TEXT, pdf BLOB, created TEXT NOT NULL)")
    if "expires" not in [r[1] for r in c.execute("PRAGMA table_info(shares)")]: c.execute("ALTER TABLE shares ADD COLUMN expires TEXT")
    return c


def valid_phone(num):
    """International number, digits only (8-15 digits, country code first). A leading + or 00 is accepted. Raises ValueError('phone_format')."""
    d = re.sub(r"[\s\-().]", "", str(num or ""))
    if d.startswith("+"): d = d[1:]
    elif d.startswith("00"): d = d[2:]
    if not re.fullmatch(r"[1-9]\d{7,14}", d): raise ValueError("phone_format")
    return d


def share_days():
    try: return max(1, min(3650, int(os.environ.get("SHARE_DAYS", "90"))))
    except ValueError: return 90


def create_share(visit_id, pdf, phone=None):
    """Link token valid for SHARE_DAYS (default 90). A new token replaces the old one for the same visit."""
    tok = secrets.token_urlsafe(12); now = dt.datetime.now()
    with _c() as c:
        _sh(c).execute("INSERT OR REPLACE INTO shares(visit_id,token,phone,pdf,created,expires) VALUES(?,?,?,?,?,?)", (int(visit_id), tok, phone, pdf, now.isoformat(timespec="seconds"), (now + dt.timedelta(days=share_days())).isoformat(timespec="seconds")))
    return tok


def revoke_share(tok):
    """Delete the link and its stored PDF and number. Returns the report number, or None when the token is unknown."""
    s = share_by_token(tok)
    if not s: return None
    with _c() as c: _sh(c).execute("DELETE FROM shares WHERE token=?", (tok,))
    return s["visit"]["report_no"]


def share_by_token(tok):
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,40}", tok or ""): return None
    with _c() as c:
        r = _sh(c).execute("SELECT * FROM shares WHERE token=?", (tok,)).fetchone()
    if not r: return None
    if r["expires"] and r["expires"] < dt.datetime.now().isoformat(timespec="seconds"): return None
    v = get_visit(r["visit_id"])
    return dict(token=tok, pdf=r["pdf"], visit=v, has_phone=bool(r["phone"]), expires=r["expires"]) if v else None


def share_of_visit(vid):
    with _c() as c:
        r = _sh(c).execute("SELECT token, phone, expires FROM shares WHERE visit_id=?", (int(vid),)).fetchone()
    return dict(token=r["token"], phone=r["phone"], expires=r["expires"]) if r else None


def create_share_pdf(token, pdf):
    with _c() as c: _sh(c).execute("UPDATE shares SET pdf=? WHERE token=?", (pdf, token))


# ---- follow-up due list: the latest visit of each reference code, due 3 / 7 / 14 days after the visit by result level (Lower with no symptom: none).
FU_DAYS = {"Higher": 3, "Intermediate": 7}


def followups(today=None, ahead=7):
    today = today or dt.date.today(); out = []
    with _c() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM visits WHERE id IN (SELECT MAX(id) FROM visits GROUP BY ref)")]
    for r in rows:
        if r["outcome"] in ("tb", "not_tb"): continue
        sy = json.loads(r["symptoms"] or "{}"); days = FU_DAYS.get(r["overall"]) or (14 if any(sy.get(k) for k in ("cough", "fever", "nightsweats", "weightlost", "chestpain")) else None)
        if not days: continue
        due = dt.date.fromisoformat(r["ts"][:10]) + dt.timedelta(days=days)
        if due <= today + dt.timedelta(days=ahead): out.append(dict(ref=r["ref"], report_no=report_no(r), overall=r["overall"], due=due.isoformat(), overdue_days=(today - due).days))
    return sorted(out, key=lambda x: (-x["overdue_days"], x["ref"]))


def ics(items):
    """Calendar file with one all-day event per due follow-up (summary has the report number only)."""
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TB TECH v2//Follow-up//EN"]
    for i in items:
        d = i["due"].replace("-", ""); L += ["BEGIN:VEVENT", f"UID:{i['report_no']}@tbtech-lens", f"DTSTAMP:{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}", f"DTSTART;VALUE=DATE:{d}", f"SUMMARY:TB follow-up {i['report_no']}", f"DESCRIPTION:Reference {i['ref']} ({i['overall']})", "END:VEVENT"]
    L.append("END:VCALENDAR"); return "\r\n".join(L) + "\r\n"
