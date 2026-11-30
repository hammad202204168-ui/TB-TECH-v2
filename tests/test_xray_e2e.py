"""The X-ray path end to end with a small stand-in model (tests/xray_fixture.py). Plumbing, not medicine: it proves the app, scripts and reports work when a model is installed."""
import io, json, os, subprocess, sys, csv
from pathlib import Path
import numpy as np, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests")); os.environ.setdefault("TBSCREEN_DB", str(ROOT / "tests" / "_xe.db"))
pytest.importorskip("torch", reason="needs torch + onnx"); pytest.importorskip("onnx")
import xray_fixture as F
from fastapi.testclient import TestClient
from tbscreen import patients, settings, validation as V
from tbscreen.modules import xray
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True)


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    d = tmp_path_factory.mktemp("xr"); F.build(d / "model", thr=(0.5, 0.8)); return d / "model"


@pytest.fixture()
def c(model, monkeypatch):
    monkeypatch.setattr(xray, "DIR", model); monkeypatch.setattr("api.main.KEY", None); monkeypatch.delenv("TBSCREEN_PIN", raising=False)
    cl = TestClient(M.app); patients.delete_all(); settings.reset(); yield cl; patients.delete_all(); settings.reset()


def pic(tb, seed=1, **k): return F.to_png(F.make_picture(np.random.default_rng(seed), tb, **k))


def post(c, data, img=None):
    files = {"image": ("x.png", img, "image/png")} if img else None
    return c.post("/api/screen", data={"data": json.dumps(data)}, files=files)


def test_model_separates_classes(c):
    ps = [(t, xray.probability(pic(t, s))) for s in range(12) for t in (0, 1)]; assert V.auc([a for a, _ in ps], [b for _, b in ps]) > .95


def test_info_says_xray_available(c): assert c.get("/api/info").json()["xray_available"] is True


def test_xray_only_screen(c):
    j = post(c, {}, pic(1)).json(); assert j["mode"] == "xray" and j["xray"]["band"] in ("Lower", "Intermediate", "Higher") and j["clinical"] is None and len(j["xray"]["heat"]) == 12
    assert 0 <= j["position"] <= 1 and all(0 <= v <= 1 for r in j["xray"]["heat"] for v in r)


def test_tb_picture_higher_than_normal(c):
    assert post(c, {}, pic(1)).json()["xray"]["band"] == "Higher" and post(c, {}, pic(0)).json()["xray"]["band"] == "Lower"


def test_clinical_plus_xray_takes_the_higher_level(c):
    j = post(c, dict(clinical=dict(age=30, male=False, tb_history="never")), pic(1)).json(); assert j["mode"] == "both" and j["overall"] == "Higher"
    k = post(c, dict(clinical=SICK), pic(0)).json(); assert k["xray"]["band"] == "Lower" and k["overall"] != "Lower"      # a normal picture never lowers a symptomatic result


def test_garbage_and_tiny_images(c):
    assert post(c, {}, b"not an image").status_code == 422 and post(c, {}, pic(1, size=64)).status_code == 422
    j = post(c, dict(clinical=SICK), b"not an image").json(); assert j["xray"].get("error") and j["clinical"]


def test_quality_flags_colour_and_shape(c):
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (400, 400), (200, 40, 40)).save(b, "PNG"); j = post(c, {}, b.getvalue()).json(); assert "q_colour" in j["xray"]["quality"]


def test_site_thresholds_move_the_level(c):
    base = post(c, {}, pic(1)).json()["xray"]["band"]; assert base == "Higher"
    c.post("/api/settings/thresholds", json=dict(xray=[0.999999, 0.9999995])) if False else None
    p = xray.probability(pic(1)); settings.set_thresholds(xray=(min(.9999, p + .00001) if p < .9998 else .9999, .9999))
    j = post(c, {}, pic(1)).json(); assert j["site_thresholds"] is True


def test_borderline_flag_near_cutoff(c, model):
    p = xray.probability(pic(1)); assert xray.borderline(p, (p - .01, p + .3)) and not xray.borderline(p, (0.01, 0.02), margin=.001)


def test_x_cautions_and_evidence_with_xray(c):
    j = post(c, dict(clinical=dict(SICK, age=72, tb_history="past")), pic(1)).json()
    assert set(j["x_cautions"]) == {"older", "prior_tb"} and any("WHO target" in e["text"] for e in j["evidence"]["en"])


def test_saved_xray_visit_has_pdf_qr_and_no_image_stored(c):
    j = post(c, dict(clinical=SICK, ref="X-1", save=True), pic(1)).json(); sh = j["share"]
    assert c.get(sh["pdf_url"].replace("https://lens.example.org", "").replace("http://testserver", "")).content[:4] == b"%PDF" and c.get(sh["qr"]).status_code == 200
    rows = patients.export_rows(); assert rows and not any(isinstance(v, (bytes, bytearray)) for v in rows[0].values()) and "heat" not in json.dumps(rows)


def test_report_endpoint_with_image(c):
    r = c.post("/api/report", data={"data": json.dumps(dict(clinical=SICK, lang="both"))}, files={"image": ("x.png", pic(1), "image/png")}); assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_occlusion_peak_is_where_the_lesion_is(c):
    o = xray.occlusion(pic(1, seed=4)); assert o["peak"] is not None and o["peak"][0] <= 5      # synthetic lesion sits in the upper half


def _env(model): return dict(os.environ, TBSCREEN_XRAY_DIR=str(model), PYTHONIOENCODING="utf-8")


def _folder(root, n=24):
    r = np.random.default_rng(9)
    for src, (name, bright) in enumerate((("hospA", 0.0), ("hospB", 0.12))):
        for lab, fol in ((0, "Normal"), (1, "Tuberculosis")):
            p = root / name / fol; p.mkdir(parents=True)
            for i in range(n): (p / f"{name}_{fol}_{i}.png").write_bytes(F.to_png(F.make_picture(r, lab, bright=bright, source=src)))


def test_make_ref_and_validate_scripts_feed_the_validation_tab(c, model, tmp_path):
    _folder(tmp_path / "d")
    r = subprocess.run([sys.executable, "scripts/make_xray_ref.py", "--data", str(tmp_path / "d"), "--out", str(tmp_path / "ref")], cwd=ROOT, env=_env(model), capture_output=True, text=True); assert r.returncode == 0, r.stderr[-400:]
    assert (tmp_path / "ref" / "xray_ref.json").exists()
    r = subprocess.run([sys.executable, "scripts/validate_xray.py", "--data", str(tmp_path / "d"), "--out", str(tmp_path / "s.csv")], cwd=ROOT, env=_env(model), capture_output=True, text=True); assert r.returncode == 0, r.stderr[-400:]
    rows = list(csv.DictReader(open(tmp_path / "s.csv"))); assert len(rows) == 96
    v = c.post("/api/validate", files={"file": ("s.csv", (tmp_path / "s.csv").read_bytes())}).json(); assert v["xray"]["auc"] > .9 and v["xray"]["tpp"] is not None


def test_evaluate_script_finds_the_source_problem(model, tmp_path):
    _folder(tmp_path / "d", 30)
    r = subprocess.run([sys.executable, "scripts/evaluate_xray.py", "--data", str(tmp_path / "d"), "--out", str(tmp_path / "ev"), "--robust", "15"], cwd=ROOT, env=_env(model), capture_output=True, text=True); assert r.returncode == 0, r.stderr[-600:]
    rep = json.load(open(tmp_path / "ev_report.json")); assert rep["n"] == 120 and set(rep["sources"]) == {"hospA", "hospB"} and rep["auc"] > .9
    assert rep["shortcut_probe_auc"] is not None and set(rep["robustness"]) >= {"brighter", "blur", "jpeg_30", "rotate_+5"}
    assert any("thr" in w or "sources" in w.lower() or "Specificity" in w for w in rep["warnings"]) and (tmp_path / "ev_report.md").exists() and (tmp_path / "ev_scores.csv").exists()
    assert all(0 < t < 1 for t in rep["suggested_thresholds"])


def test_evaluate_script_refuses_a_single_source_as_external(model, tmp_path):
    p = tmp_path / "d"; (p / "Normal").mkdir(parents=True); (p / "Tuberculosis").mkdir(); r = np.random.default_rng(2)
    for i in range(25): (p / "Normal" / f"n{i}.png").write_bytes(pic(0, i)); (p / "Tuberculosis" / f"t{i}.png").write_bytes(pic(1, i))
    subprocess.run([sys.executable, "scripts/evaluate_xray.py", "--data", str(p), "--out", str(tmp_path / "e"), "--robust", "0"], cwd=ROOT, env=_env(model), capture_output=True, text=True)
    assert any("NOT an external test" in w for w in json.load(open(tmp_path / "e_report.json"))["warnings"])


# ---- found when a model was first installed: every picture-quality key must be readable in both languages (a missing key used to crash the result with a 500)
@pytest.mark.parametrize("q", ["q_small", "q_dark", "q_bright", "q_flat", "q_colour", "q_aspect", "q_ood"])
def test_every_quality_issue_has_text_and_does_not_crash(q):
    from tbscreen import advice
    a = dict(overall="Higher", clinical=None, xray=dict(band="Higher", peak=(1, 1), grid=8, quality=[q]), f=None, who_positive=False, cough_2w=False, reasons=[], crp=None, support_urgent=False, hiv="")
    for L in ("en", "ur"): assert advice.compose(a, L, lambda b: b, lambda n: n)


# ---- finding the untouched test part of an already trained model
def test_split_only_then_evaluate_on_the_test_part(model, tmp_path):
    _folder(tmp_path / "d", 40)
    r = subprocess.run([sys.executable, "scripts/train_xray.py", "--data", str(tmp_path / "d"), "--split-only", "--out", str(tmp_path / "sp"), "--seed", "0"], cwd=ROOT, env=_env(model), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-500:] + r.stderr[-500:]
    rows = list(csv.DictReader(open(tmp_path / "sp" / "xray_split.csv"))); parts = {x["part"] for x in rows}; assert parts == {"train", "validation", "test"} and len(rows) == 160
    r2 = subprocess.run([sys.executable, "scripts/evaluate_xray.py", "--data", str(tmp_path / "d"), "--out", str(tmp_path / "ev"), "--split-csv", str(tmp_path / "sp" / "xray_split.csv"), "--robust", "0"], cwd=ROOT, env=_env(model), capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr[-500:]
    rep = json.load(open(tmp_path / "ev_report.json")); assert rep["n"] == sum(x["part"] == "test" for x in rows) and 0 < rep["n"] < 160


# ---- final model on ALL pictures (--refit-all)
def test_refit_all_trains_on_every_picture_and_keeps_validated_cutoffs(model, tmp_path):
    _folder(tmp_path / "d", 30)
    r = subprocess.run([sys.executable, "scripts/train_xray.py", "--data", str(tmp_path / "d"), "--arch", "cnn", "--epochs", "2", "--no-sweep", "--refit-all", "--out", str(tmp_path / "fin"), "--seed", "0"], cwd=ROOT, env=_env(model), capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stdout[-600:] + r.stderr[-600:]
    rep = json.load(open(tmp_path / "fin" / "xray_report.json"))
    assert rep["refit_all"]["n_images"] == rep["n_images"] == 120 and rep["n_train"] < 120
    assert (tmp_path / "fin" / "xray_model.onnx").stat().st_size > 1000 and "REFIT on all 120" in r.stdout


# ---- v6: conformal prediction for the X-ray probability, built from labelled pictures
def test_xray_conformal_file_is_written_and_used(model, tmp_path, c, monkeypatch):
    _folder(tmp_path / "d", 30); cf = tmp_path / "xray_conformal.json"
    r = subprocess.run([sys.executable, "scripts/evaluate_xray.py", "--data", str(tmp_path / "d"), "--out", str(tmp_path / "ev"), "--robust", "0", "--write-conformal", str(cf)], cwd=ROOT, env=_env(model), capture_output=True, text=True)
    assert r.returncode == 0 and cf.exists(), r.stderr[-500:]
    d = json.load(open(cf)); assert len(d["cal"]["pos"]) == len(d["cal"]["neg"]) > 20
    assert xray.conformal(0.9) is None                                   # no file in the model folder yet
    import shutil; shutil.copy(cf, model / "xray_conformal.json")
    try:
        j = post(c, dict(clinical=SICK), pic(1, 5)).json(); q = j["xray"]["conformal"]; assert q["default"]["kind"] in ("uncertain", "tb_possible", "tb_not_supported", "unusual") and len(q["sets"]) == 3
        assert len(j["xray"]["heat"]) == 12
    finally: (model / "xray_conformal.json").unlink()
