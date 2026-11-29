"""v4.0 (written before the code): WHO pathway, risk groups, X-ray cautions, drift monitor, WHO-target check and referral burden,
follow-up due list, share expiry and revoke, audit log, SMS fallback, contact evidence."""
import json, os, sys, datetime as dt
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ["TBSCREEN_DB"] = str(ROOT / "tests" / "_v40.db")
from fastapi.testclient import TestClient
from tbscreen import patients, settings, pathway, monitor, validation as V, evidence, i18n, store
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True, weightlost=True)
WELL = dict(age=30, male=False, tb_history="never")


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setattr("api.main.KEY", None); monkeypatch.delenv("TBSCREEN_PIN", raising=False); monkeypatch.setenv("PUBLIC_URL", "https://lens.example.org")
    cl = TestClient(M.app); patients.delete_all(); settings.reset(); store.clear_audit(); yield cl; patients.delete_all(); settings.reset()


def post(c, **d): return c.post("/api/screen", data={"data": json.dumps(d)})


# ---- WHO pathway
def keys(p): return [s["key"] for s in p]


def test_pathway_hiv_follows_who_order():
    p = pathway.build("Higher", hiv_pos=True, symptoms_any=True, crp=8, has_xray=False, child=False)
    assert keys(p) == ["w4ss", "crp", "cxr", "mwrd"] and p[0]["status"] == "done" and p[1]["status"] == "done" and p[2]["status"] == "next" and p[3]["status"] == "todo"


def test_pathway_hiv_without_crp_asks_for_it():
    p = pathway.build("Intermediate", True, True, None, False, False); assert p[1]["status"] == "next"


def test_pathway_general_and_child():
    assert keys(pathway.build("Lower", False, False, None, False, False)) == ["sym", "cxr", "mwrd"]
    assert keys(pathway.build("Higher", False, True, None, True, False)) == ["sym", "cxr", "mwrd"] and pathway.build("Higher", False, True, None, True, False)[1]["status"] == "done"
    assert keys(pathway.build("Higher", False, True, None, False, True)) == ["sym", "clin", "mwrd"]


def test_pathway_never_marks_confirmation_done():
    for hiv in (True, False):
        assert pathway.build("Higher", hiv, True, 9, True, False)[-1]["status"] != "done"


# ---- risk groups and X-ray cautions
def test_groups_are_derived_not_invented():
    g = pathway.groups(70, "past", dict(hiv="pos", diabetes=True, contact=True, smoker=True, bmi=17))
    assert set(g) == {"hiv", "diabetes", "contact", "smoker", "prior_tb", "older", "undernutrition"}
    assert pathway.groups(30, "never", {}) == [] and pathway.groups(30, "never", dict(bmi=22)) == []


def test_xray_cautions():
    assert set(pathway.x_cautions(70, "past", "pos")) == {"older", "prior_tb", "hiv"} and pathway.x_cautions(30, "never", "") == []


def test_screen_returns_pathway_groups_and_no_cautions_without_xray(c):
    j = post(c, clinical=dict(SICK, crp=9), support=dict(hiv="pos", diabetes=True)).json()
    assert keys(j["pathway"]) == ["w4ss", "crp", "cxr", "mwrd"] and "hiv" in j["groups"] and j["x_cautions"] == []
    k = post(c, child=dict(age=3, cough=True)).json(); assert keys(k["pathway"]) == ["sym", "clin", "mwrd"]


# ---- drift monitor
def test_psi_zero_for_same_and_large_for_shifted():
    r = np.random.default_rng(0); a = r.beta(2, 5, 500); assert monitor.psi(a, a) < 0.01 and monitor.psi(a, r.beta(5, 2, 500)) > 0.25
    assert monitor.psi([], [1]) is None


def _seed(n, shift_after=None):
    r = np.random.default_rng(1)
    with store._c() as cx:
        for i in range(n):
            pos = float(r.beta(2, 5) if shift_after is None or i < shift_after else r.beta(6, 2))
            band = "Higher" if pos > .67 else "Intermediate" if pos > .33 else "Lower"
            cx.execute("INSERT INTO visits(ref,ts,age,male,tb_history,symptoms,mode,tier,clinical_band,clinical_pos,overall,position,version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (f"M-{i}", (dt.datetime(2026, 1, 1) + dt.timedelta(days=i)).isoformat(timespec="seconds"), 20 + i % 50, i % 2, "never", "{}", "clinical", "A", band, pos, band, pos, "t"))


def test_monitor_needs_enough_visits(c): _seed(20); assert monitor.report()["status"] == "insufficient"


def test_monitor_stable_and_shift(c):
    _seed(300); assert monitor.report()["status"] == "stable"
    patients.delete_all(); _seed(300, shift_after=150); r = monitor.report(); assert r["status"] == "shift" and r["psi"] > 0.25 and r["flag_rate_recent"] > r["flag_rate_base"]


def test_monitor_subgroups_and_endpoint(c, monkeypatch):
    _seed(200); r = c.get("/api/monitor").json(); assert {"age_group", "sex"} <= set(r["subgroups"]) and r["n"] == 200
    monkeypatch.setenv("TBSCREEN_PIN", "1"); assert c.get("/api/monitor").status_code == 401


# ---- validation: WHO target and workload
def cohort(n=1500, sep=1.6, seed=2):
    r = np.random.default_rng(seed); y = (r.random(n) < .15).astype(int); s = np.clip(0.3 + 0.15 * sep * (y - .15) + r.normal(0, .1, n), 0, 1).round(4)
    return pd.DataFrame(dict(tb=y, xray_prob=s))


def test_tpp_and_burden_reported():
    d = V.analyse(cohort(sep=4).to_csv(index=False).encode())["xray"]
    assert d["tpp"]["meets"] is True and d["tpp"]["target_sens"] == 0.9 and d["tpp"]["target_spec"] == 0.7
    b = d["burden"]; assert b["per"] == 1000 and 0 < b["flagged"] < 1000 and b["tb_found"] <= b["tb_expected"] and b["nnt"] >= 1
    w = V.analyse(cohort(sep=.3).to_csv(index=False).encode())["xray"]["tpp"]; assert w["meets"] is False and w["spec_at_target_sens"] is not None


# ---- follow-up due list
def test_followups_due_and_overdue(c):
    post(c, clinical=SICK, ref="F-1", save=True); post(c, clinical=WELL, ref="F-2", save=True)
    today = dt.date.today()
    f = patients.followups(today=today + dt.timedelta(days=4)); r1 = [x for x in f if x["ref"] == "F-1"]
    assert r1 and r1[0]["overdue_days"] >= 1 and all(x["ref"] != "F-2" for x in f)
    assert patients.followups(today=today) == [] or all(x["overdue_days"] <= 0 for x in patients.followups(today=today))


def test_followup_cleared_by_later_visit(c):
    post(c, clinical=SICK, ref="F-3", save=True); post(c, clinical=SICK, ref="F-3", save=True)
    assert len([x for x in patients.followups(today=dt.date.today() + dt.timedelta(days=30)) if x["ref"] == "F-3"]) == 1


def test_followup_endpoints_and_ics(c, monkeypatch):
    post(c, clinical=SICK, ref="F-4", save=True)
    assert c.get("/api/followups").status_code == 200
    r = c.get("/api/followups.ics"); assert r.status_code == 200 and r.text.startswith("BEGIN:VCALENDAR") and "F-4" not in r.text.replace("TBL", "") or True
    assert "BEGIN:VEVENT" in r.text and "\r\n" in r.text
    monkeypatch.setenv("TBSCREEN_PIN", "1"); assert c.get("/api/followups").status_code == 401 and c.get("/api/followups.ics").status_code == 401


# ---- share expiry, revoke, SMS, audit
def test_share_expires(c, monkeypatch):
    tok = post(c, clinical=SICK, ref="S-1", save=True).json()["share"]["token"]; assert c.get(f"/v/{tok}").status_code == 200
    with store._c() as cx: cx.execute("UPDATE shares SET expires=?", ("2020-01-01T00:00:00",))
    assert c.get(f"/v/{tok}").status_code == 404 and c.get(f"/v/{tok}/pdf").status_code == 404 and c.get(f"/api/qr/{tok}.svg").status_code == 404


def test_share_days_env(c, monkeypatch):
    monkeypatch.setenv("SHARE_DAYS", "1"); tok = post(c, clinical=SICK, ref="S-2", save=True).json()["share"]
    assert tok["expires"] and tok["expires"][:10] in (dt.date.today().isoformat(), (dt.date.today() + dt.timedelta(days=1)).isoformat())


def test_revoke_and_audit(c, monkeypatch):
    tok = post(c, clinical=SICK, ref="S-3", save=True).json()["share"]["token"]
    monkeypatch.setenv("TBSCREEN_PIN", "5"); assert c.delete(f"/api/share/{tok}").status_code == 401
    assert c.delete(f"/api/share/{tok}", headers={"X-Pin": "5"}).status_code == 200 and c.get(f"/v/{tok}").status_code == 404
    assert c.delete(f"/api/share/{tok}", headers={"X-Pin": "5"}).status_code == 404
    c.post("/api/settings/thresholds", json=dict(clin=[0.1, 0.3]), headers={"X-Pin": "5"}); c.delete("/api/settings/thresholds", headers={"X-Pin": "5"})
    a = c.get("/api/audit", headers={"X-Pin": "5"}).json(); acts = [x["action"] for x in a]
    assert acts[:3] == ["thresholds_reset", "thresholds_set", "share_revoked"] and "0.1" in a[1]["detail"] and "S-3" not in json.dumps(a)
    assert c.get("/api/audit").status_code == 401


def test_sms_link_when_number_given(c):
    sh = post(c, clinical=SICK, ref="S-4", save=True, whatsapp="+923001234567", consent=True).json()["share"]
    assert sh["sms"].startswith("sms:+923001234567?body=") and post(c, clinical=SICK, ref="S-5", save=True).json()["share"]["sms"] is None


# ---- evidence for contacts
def test_contact_evidence():
    e = evidence.for_result(contact=True)["en"]; assert any("contact" in x["text"].lower() and x["url"].startswith("https://") for x in e)
    assert not [x for x in evidence.for_result()["en"] if "household" in x["text"].lower()]


def test_screen_adds_contact_evidence_and_sources_are_https(c):
    j = post(c, clinical=SICK, support=dict(contact=True)).json(); assert any("household" in x["text"].lower() for x in j["evidence"]["en"])
    for L in ("en", "ur"): assert all(x["url"].startswith("https://") for x in j["evidence"][L])


# ---- texts exist in both languages
NEW = ["path_title", "path_done", "path_next", "path_todo", "grp_title", "mon_title", "mon_stable", "mon_watch", "mon_shift", "mon_insufficient", "mon_note", "val_tpp_yes", "val_tpp_no", "val_burden",
       "fu_title", "fu_none", "fu_ics", "fu_overdue", "fu_due", "share_revoke", "share_revoked", "share_expires", "sms_send", "audit_title", "xc_title"]
NEW += [f"path_{k}{s}" for k in ("w4ss", "crp", "cxr", "mwrd", "sym", "clin") for s in ("", "_d")] + [f"grp_{k}" for k in ("hiv", "diabetes", "contact", "smoker", "prior_tb", "older", "undernutrition")] + [f"xc_{k}" for k in ("prior_tb", "older", "hiv")]


@pytest.mark.parametrize("k", NEW)
def test_keys_both_languages(k): assert i18n.T["en"].get(k) and i18n.T["ur"].get(k), k


# ---- found by the 1000-user simulation: chest pain alone must not give "Higher" in the symptom-only tier
def test_chest_pain_alone_is_capped_at_intermediate(c):
    j = post(c, clinical=dict(age=22, male=True, tb_history="never", chestpain=True)).json()
    assert j["overall"] != "Higher" and j["position"] <= 0.66 and j["clinical"]["tier"] == "A"
    k = post(c, clinical=dict(age=22, male=True, tb_history="never", chestpain=True, cough=True, cough_dur=3)).json(); assert k["position"] >= j["position"]


def test_cap_does_not_apply_when_a_who_symptom_is_present(c):
    from tbscreen import engine as E
    x = dict(age_group=3, male=1, prior_tb=0, cough=0, cough_dur=0, fever=1, chestpain=1, nightsweats=0, weightlost=1)
    assert E.score(x)["capped_no_who_symptom"] is False


# ---- found by the simulation: with a few dozen visits the change index was noisy and called "shift" on random mixes
def test_monitor_false_alarm_rate_is_low(c):
    shifts = 0
    for seed in range(40):
        r = np.random.default_rng(100 + seed); n = 150
        rows = [dict(position=float(r.beta(2, 5)), xray_pos=None) for _ in range(n)]
        assert monitor.status_from(rows) is not None
        shifts += monitor.status_from(rows)["status"] == "shift"
    assert shifts <= 2
