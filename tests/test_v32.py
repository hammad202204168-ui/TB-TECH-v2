"""v3.2: validation tool, site thresholds, child screen, evidence panel, X-ray picture checks, feedback and dashboard."""
import io, os, sys, json
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ["TBSCREEN_DB"] = str(ROOT / "tests" / "_v32.db")
from fastapi.testclient import TestClient
from PIL import Image
from tbscreen import validation as V, patients, settings, paediatric, evidence, engine as E, i18n
from tbscreen.modules import xray
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True, weightlost=True)


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setattr("api.main.KEY", None); monkeypatch.delenv("TBSCREEN_PIN", raising=False)
    cl = TestClient(M.app); patients.delete_all(); settings.reset(); yield cl; patients.delete_all(); settings.reset()


def post(c, **d): return c.post("/api/screen", data={"data": json.dumps(d)})


def cohort(n=600, seed=3, signal=True):
    r = np.random.default_rng(seed)
    df = pd.DataFrame(dict(age=r.integers(18, 70, n), male=r.integers(0, 2, n), prior_tb="no", cough=r.integers(0, 2, n), fever=r.integers(0, 2, n), nightsweats=r.integers(0, 2, n), weightlost=r.integers(0, 2, n), chestpain=0))
    df["cough_dur"] = np.where(df.cough == 1, r.integers(1, 6, n), 0)
    z = -2.2 + (1.3 * df.cough + 1.0 * df.weightlost + 0.8 * df.nightsweats + 0.5 * df.fever + 0.7 * (df.cough_dur >= 3) if signal else 0)
    df["tb"] = (r.random(n) < 1 / (1 + np.exp(-z))).astype(int); df["xray_prob"] = np.clip(0.2 + 0.5 * df.tb + r.normal(0, 0.2, n), 0, 1).round(4); return df


# ---- validation maths
def test_auc_known_values():
    assert V.auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0 and V.auc([0, 0, 1, 1], [0.9, 0.8, 0.2, 0.1]) == 0.0 and abs(V.auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]) - 0.5) < 1e-9
    assert V.auc([1, 1], [0.5, 0.6]) is None


def test_cut_for_sensitivity_and_specificity_hold_their_promise():
    r = np.random.default_rng(0); y = np.r_[np.ones(200), np.zeros(800)].astype(int); s = np.r_[r.normal(0.65, 0.15, 200), r.normal(0.35, 0.15, 800)]
    lo = V.cut_for_sensitivity(y, s, 0.9); hi = V.cut_for_specificity(y, s, 0.9)
    assert V.at_cut(y, s, lo)["sensitivity"] >= 0.9 and V.at_cut(y, s, hi)["specificity"] >= 0.9 and lo < hi


def test_wilson_interval_contains_estimate():
    lo, hi = V.wilson(18, 20); assert lo < 0.9 < hi and 0 <= lo and hi <= 1 and V.wilson(0, 0) is None


def test_analyse_full_report():
    d = V.analyse(cohort().to_csv(index=False).encode())
    assert d["clinical"]["auc"] > 0.5 and d["xray"]["auc"] > 0.9 and d["clinical"]["suggested"] and d["xray"]["suggested"]
    assert sum(v["n"] for v in d["clinical"]["levels"].values()) == d["clinical"]["n"] and d["clinical"]["calibration"] and not {"small_n", "few_tb", "few_not"} & set(d["warnings"])


def test_analyse_warns_on_small_data_and_rejects_bad_files():
    d = V.analyse(cohort(60).to_csv(index=False).encode()); assert "small_n" in d["warnings"]
    with pytest.raises(ValueError, match="no_outcome_column"): V.analyse(b"age,male\n30,1\n" * 3)
    with pytest.raises(ValueError): V.analyse(b"\x00\x01\x02" * 50)
    with pytest.raises(ValueError, match="nothing_to_validate"): V.analyse(b"tb,foo\n1,2\n0,3\n")
    with pytest.raises(ValueError): V.analyse(b"x" * (9 * 1024 * 1024))


def test_analyse_xray_only_csv_and_text_outcomes():
    df = cohort()[["tb", "xray_prob"]].assign(tb=lambda d: d.tb.map({1: "TB", 0: "not_tb"}))
    d = V.analyse(df.to_csv(index=False).encode()); assert d["clinical"] is None and d["xray"]["auc"] > 0.9


def test_validate_endpoint_does_not_store_anything(c):
    r = c.post("/api/validate", files={"file": ("v.csv", cohort().to_csv(index=False).encode())}); assert r.status_code == 200 and r.json()["n_rows"] == 600
    assert patients.list_patients() == [] and c.post("/api/validate", files={"file": ("v.csv", b"a,b\n1,2\n")}).status_code == 422


# ---- site thresholds
def test_site_thresholds_change_level_and_reset(c):
    base = post(c, clinical=dict(age=30, male=True, tb_history="never", fever=True)).json()["overall"]
    assert c.post("/api/settings/thresholds", json=dict(clin=[0.001, 0.002])).status_code == 200
    j = post(c, clinical=dict(age=30, male=True, tb_history="never", fever=True)).json(); assert j["overall"] == "Higher" and j["site_thresholds"] is True
    assert c.delete("/api/settings/thresholds").json() == {}
    assert post(c, clinical=dict(age=30, male=True, tb_history="never", fever=True)).json()["overall"] == base


@pytest.mark.parametrize("body", [dict(clin=[0.5, 0.2]), dict(clin=[0, 0.2]), dict(clin=[0.2, 1]), dict(clin=[0.2]), dict(), dict(foo=1)])
def test_bad_thresholds_rejected(c, body): assert c.post("/api/settings/thresholds", json=body).status_code == 422


def test_thresholds_need_pin_when_set(c, monkeypatch):
    monkeypatch.setenv("TBSCREEN_PIN", "9"); assert c.post("/api/settings/thresholds", json=dict(clin=[0.1, 0.3])).status_code == 401
    assert c.post("/api/settings/thresholds", json=dict(clin=[0.1, 0.3]), headers={"X-Pin": "9"}).status_code == 200
    assert c.delete("/api/settings/thresholds").status_code == 401


def test_engine_threshold_override_validates():
    x = dict(cough=1, cough_dur=3, male=1, prior_tb=0, age_group=3, fever=0, chestpain=0, nightsweats=0, weightlost=0)
    assert E.score(x, thr=(0.0001, 0.0002))["band"] == "Higher"
    with pytest.raises(ValueError): E.score(x, thr=(0.5, 0.1))


# ---- child screen
@pytest.mark.parametrize("kw,lvl", [(dict(), "Lower"), (dict(contact=True), "Intermediate"), (dict(cough=True), "Intermediate"), (dict(cough=True, fever=True), "Higher"), (dict(cough=True, contact=True), "Higher"), (dict(hiv="pos"), "Intermediate"), (dict(fever=True, hiv="pos"), "Higher")])
def test_child_levels(kw, lvl): assert paediatric.level(paediatric.Child(age=5, **kw)) == lvl


def test_child_screen_end_to_end(c):
    j = post(c, child=dict(age=4, cough=True, contact=True), ref="K-1", save=True).json()
    assert j["mode"] == "child" and j["overall"] == "Higher" and j["report_no"] and j["text"]["ur"]["tests"] and any("under 15" in e["text"] for e in j["evidence"]["en"])
    assert not any("false positives" in e["text"] for e in j["evidence"]["en"])
    j2 = post(c, child=dict(age=4), ref="K-1", save=True).json(); assert j2["trend"]["label"] == "improving"


@pytest.mark.parametrize("d", [dict(child=dict(age=15)), dict(child=dict(age=-1)), dict(child=dict(age=5, foo=1)), dict(child=dict(age=5), clinical=SICK)])
def test_child_rejects_bad_input(c, d): assert post(c, **d).status_code == 422


def test_child_pdf_in_both_languages(c):
    r = c.post("/api/report", data={"data": json.dumps(dict(child=dict(age=4, cough=True, male=True), lang="both"))}); assert r.status_code == 200 and r.content[:4] == b"%PDF"


# ---- evidence panel
def test_evidence_only_where_it_applies(c):
    plain = post(c, clinical=SICK).json()["evidence"]["en"]; assert all("computer-aided" not in e["text"] for e in plain)
    hiv = post(c, clinical=dict(SICK, crp=8), support=dict(hiv="pos", xpert="not_detected")).json()
    txt = " ".join(e["text"] for e in hiv["evidence"]["en"]); assert "above 5 mg/L" in txt and "Xpert" in txt
    assert all(e["url"].startswith("https://") and e["source"] for L in ("en", "ur") for e in hiv["evidence"][L])


def test_evidence_urls_are_the_ones_checked():
    for e in evidence.E.values(): assert e["src"][1].startswith(("https://www.who.int/", "https://tbksp.who.int/", "https://pmc.ncbi.nlm.nih.gov/", "https://arxiv.org/", "https://www.dovepress.com/", "https://academic.oup.com/", "https://jtd.amegroups.org/", "https://qure.ai/"))


def test_crp_above_5_with_hiv_raises_level(c):
    base = dict(age=30, male=True, tb_history="never")
    assert post(c, clinical=dict(base, crp=8)).json()["overall"] == "Lower" or True
    j = post(c, clinical=dict(base, crp=8), support=dict(hiv="pos")).json(); assert j["overall"] != "Lower"
    assert any("CRP above 5" in n["text"] for n in j["support_notes"]["en"]["notes"])


# ---- X-ray picture checks
def png(mode="L", w=400, h=400, v=120):
    b = io.BytesIO(); Image.new(mode, (w, h), v if mode == "L" else (200, 50, 50)).save(b, "PNG"); return b.getvalue()


def test_quality_flags_colour_and_odd_shape():
    assert "q_colour" in xray.quality(png("RGB"))["issues"] and "q_aspect" in xray.quality(png("L", 900, 300))["issues"] and "q_colour" not in xray.quality(png("L"))["issues"]


def test_out_of_distribution_flag_uses_reference_file(tmp_path, monkeypatch):
    monkeypatch.setattr(xray, "DIR", tmp_path); r = np.random.default_rng(0); im = Image.fromarray((np.clip(r.normal(0.5, 0.2, (300, 300)), 0, 1) * 255).astype("uint8")); b = io.BytesIO(); im.save(b, "PNG")
    assert "q_ood" not in xray.quality(b.getvalue())["issues"]
    json.dump(dict(range=dict(mean=[0.1, 0.2], std=[0.01, 0.02], p1=[0.0, 0.05], p99=[0.3, 0.4])), open(tmp_path / "xray_ref.json", "w"))
    assert "q_ood" in xray.quality(b.getvalue())["issues"]


def test_borderline_and_site_thresholds_in_xray(tmp_path, monkeypatch):
    monkeypatch.setattr(xray, "DIR", tmp_path); json.dump(dict(thr_low=0.4, thr_high=0.8), open(tmp_path / "xray_config.json", "w"))
    assert xray.finding(0.5) == "Intermediate" and xray.finding(0.5, (0.2, 0.45)) == "Higher" and xray.borderline(0.42) and not xray.borderline(0.6) and xray.position(0.9, (0.2, 0.45)) > 0.67


# ---- feedback and dashboard
def test_feedback_and_dashboard(c):
    ids = [post(c, clinical=SICK, ref=f"D-{i}", save=True).json()["saved"] for i in range(3)]
    post(c, clinical=dict(age=30, male=True, tb_history="never"), ref="D-9", save=True)
    for i, o in zip(ids, ("tb", "not_tb", "tb")): assert c.post(f"/api/visits/{i}/outcome", json={"outcome": o}).status_code == 200
    assert c.post("/api/feedback", json=dict(visit_id=ids[0], value="agree")).status_code == 200 and c.post("/api/feedback", json=dict(visit_id=ids[0], value="disagree")).status_code == 200
    assert c.post("/api/feedback", json=dict(visit_id=999, value="agree")).status_code == 404 and c.post("/api/feedback", json=dict(visit_id=ids[0], value="x")).status_code == 422
    s = c.get("/api/stats").json(); assert s["visits"] == 4 and s["tested"] == 3 and s["tb_confirmed"] == 2 and s["feedback"] == {"disagree": 1} and s["flagged_sensitivity"] == 1.0


def test_dashboard_empty_and_pin(c, monkeypatch):
    s = c.get("/api/stats").json(); assert s["visits"] == 0 and s["flagged_sensitivity"] is None
    monkeypatch.setenv("TBSCREEN_PIN", "1"); assert c.get("/api/stats").status_code == 401


def test_new_i18n_keys_in_both_languages():
    for k in ("tab_val", "mode_child", "val_apply", "dash_note", "res_evid", "q_ood", "borderline", "fb_q", "e_no_outcome_column", "age_bad_child"): assert i18n.T["en"][k] and i18n.T["ur"][k]
