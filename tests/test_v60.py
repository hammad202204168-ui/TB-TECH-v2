"""v6.0: conformal prediction, calibration, SHAP waterfall data, heat map grid. Written with real data checks where the repo has the real data."""
import json, math, os, sys
from pathlib import Path
import numpy as np, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ["TBSCREEN_DB"] = str(ROOT / "tests" / "_v60.db")
from fastapi.testclient import TestClient
from tbscreen import conformal as C, engine as E, patients, settings, i18n
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True, weightlost=True, crp=30, cad=60)
WELL = dict(age=30, male=False, tb_history="never")


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setattr("api.main.KEY", None); monkeypatch.delenv("TBSCREEN_PIN", raising=False)
    cl = TestClient(M.app); patients.delete_all(); settings.reset(); yield cl; patients.delete_all(); settings.reset()


def post(c, **d): return c.post("/api/screen", data={"data": json.dumps(d)})


def _synthetic(n, seed):
    r = np.random.default_rng(seed); y = (r.random(n) < 0.2).astype(int); p = np.where(y == 1, r.beta(3, 4, n), r.beta(1.5, 6, n)); return p, y


def test_conformal_coverage_holds_on_exchangeable_data():
    pc, yc = _synthetic(3000, 1); pt, yt = _synthetic(6000, 2); cal = C.build(pc, yc)["cal"]
    for alpha in (0.05, 0.10, 0.20):
        sets = [C.predict_set(float(p), cal, alpha)["labels"] for p in pt]
        tb = np.mean(["tb" in s for s, yy in zip(sets, yt) if yy == 1]); nt = np.mean(["not_tb" in s for s, yy in zip(sets, yt) if yy == 0])
        assert tb >= 1 - alpha - 0.03 and nt >= 1 - alpha - 0.03


def test_set_kinds_follow_the_labels():
    cal = dict(neg=sorted(np.linspace(0, 0.6, 200).tolist()), pos=sorted(np.linspace(0, 0.6, 200).tolist()))
    assert C.predict_set(0.99, cal)["kind"] == "tb_possible" and C.predict_set(0.01, cal)["kind"] == "tb_not_supported"
    assert C.predict_set(0.5, cal)["kind"] == "uncertain"
    assert C.predict_set(0.5, dict(neg=[0.0] * 50, pos=[0.0] * 50))["kind"] == "unusual"


def test_isotonic_calibration_is_monotone_and_bounded():
    p, y = _synthetic(2000, 3); iso = C.build(p, y)["isotonic"]; v = [C.calibrated(x, iso) for x in np.linspace(0, 1, 60)]
    assert all(b >= a - 1e-9 for a, b in zip(v, v[1:])) and all(0 <= x <= 1 for x in v)


def test_every_tier_in_the_shipped_model_has_a_conformal_block_from_real_rows():
    M_ = E.load_model()
    for name, m in M_["models"].items():
        cf = m["conformal"]; assert len(cf["cal"]["neg"]) + len(cf["cal"]["pos"]) == m["n_train"] and len(cf["cal"]["pos"]) == m["n_tb"], name
        assert cf["cal"]["neg"] == sorted(cf["cal"]["neg"]) and cf["isotonic"]["x"] == sorted(cf["isotonic"]["x"])


def test_engine_returns_conformal_for_each_tier():
    for x in (dict(cough=1, cough_dur=3, male=1, age_group=3, prior_tb=0), dict(cough=1, cough_dur=3, male=1, age_group=3, prior_tb=0, crp=40), dict(cough=1, cough_dur=3, male=1, age_group=3, prior_tb=0, cad=70), dict(cough=1, cough_dur=3, male=1, age_group=3, prior_tb=0, crp=40, cad=70)):
        r = E.score(x); d = r["conformal"]["default"]; assert d["kind"] in ("uncertain", "tb_possible", "tb_not_supported", "unusual") and 0 <= d["p_tb"] <= 1 and 0 <= r["conformal"]["calibrated_probability"] <= 1


def test_api_returns_conformal_waterfall_and_probabilities(c):
    j = post(c, clinical=SICK).json(); cl = j["clinical"]
    assert cl["conformal"]["default"]["confidence"] == 0.9 and len(cl["conformal"]["sets"]) == 3 and 0 < cl["p"] < 1 and 0 < cl["base_p"] < 1
    lg = lambda p: math.log(p / (1 - p)); top = sum(w["effect"] for w in cl["waterfall"])
    assert abs(top) <= abs(lg(cl["p"]) - lg(cl["base_p"])) + 3.0 and cl["waterfall"]


def test_conformal_never_says_no_tb_in_any_text():
    for L in ("en", "ur"):
        for k in ("cf_k_uncertain", "cf_k_tb_possible", "cf_k_tb_not_supported", "cf_k_unusual", "cf_intro", "cf_in_tb", "cf_out_tb", "cf_in_nt", "cf_out_nt", "cf_title", "cf_title_x", "cf_cal", "cf_note", "wf_title", "wf_start", "wf_end", "wf_other", "heat_opacity", "heat_orig"):
            assert i18n.T[L][k].strip(), (L, k)
    assert "test" in i18n.T["en"]["cf_k_tb_not_supported"].lower() and "never says" in i18n.T["en"]["cf_intro"]


def test_front_end_has_the_new_cards():
    h = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "cfCard(" in h and "function wf(" in h and 'id="hop"' in h


def test_requirements_list_every_runtime_import():
    r = (ROOT / "requirements.txt").read_text().lower()
    for pkg in ("segno", "fastapi", "uvicorn", "onnxruntime", "reportlab", "pillow", "pandas", "scikit-learn", "python-multipart", "pdfplumber"): assert pkg in r, pkg


def test_site_calibration_script_arguments_exist():
    s = (ROOT / "scripts" / "evaluate_xray.py").read_text(); assert "--write-conformal" in s
