"""v3.3: QR + report link, WhatsApp number with consent, public verify page, stored PDF, validation gap warnings."""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); os.environ["TBSCREEN_DB"] = str(ROOT / "tests" / "_v33.db")
from fastapi.testclient import TestClient
from tbscreen import patients, share, validation as V
import app.main as M

SICK = dict(age=40, male=True, tb_history="never", cough=True, cough_dur=3, fever=True, weightlost=True)


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.setattr("api.main.KEY", None); monkeypatch.delenv("TBSCREEN_PIN", raising=False); monkeypatch.setenv("PUBLIC_URL", "https://lens.example.org")
    cl = TestClient(M.app); patients.delete_all(); yield cl; patients.delete_all()


def post(c, **d): return c.post("/api/screen", data={"data": json.dumps(d)})


def test_phone_validation():
    assert patients.valid_phone("+92 300-1234567") == "923001234567" and patients.valid_phone("0092 300 1234567") == "923001234567"
    for bad in ("", "12345", "0300123456x", "+0123456789", "1" * 16, "abc"):
        with pytest.raises(ValueError): patients.valid_phone(bad)


def test_save_creates_token_qr_and_pdf(c):
    j = post(c, clinical=SICK, ref="Q-1", save=True).json(); sh = j["share"]
    assert sh["url"].startswith("https://lens.example.org/v/") and sh["wa"] is None and not sh["phone_saved"]
    r = c.get(sh["qr"]); assert r.status_code == 200 and "<svg" in r.text
    r = c.get(f"/v/{sh['token']}"); body = r.text.split("<body>")[1].replace(sh["token"], ""); assert r.status_code == 200 and j["report_no"] in body and "Q-1" not in body and "Age" not in body
    r = c.get(f"/v/{sh['token']}/pdf"); assert r.content[:4] == b"%PDF" and len(r.content) > 5000


def test_unsaved_screening_has_no_share(c): assert post(c, clinical=SICK).json()["share"] is None


def test_whatsapp_needs_consent_and_save_and_valid_number(c):
    assert post(c, clinical=SICK, ref="Q-2", save=True, whatsapp="+923001234567").status_code == 422
    assert post(c, clinical=SICK, ref="Q-2", whatsapp="+923001234567", consent=True).status_code == 422
    assert post(c, clinical=SICK, ref="Q-2", save=True, whatsapp="12", consent=True).status_code == 422
    assert patients.list_patients() == []


def test_whatsapp_link_contains_report_and_url(c):
    j = post(c, clinical=SICK, ref="Q-3", save=True, whatsapp="+92 300 1234567", consent=True, lang="both").json(); sh = j["share"]
    assert sh["wa"].startswith("https://wa.me/923001234567?text=") and sh["phone_saved"]
    import urllib.parse; txt = urllib.parse.unquote(sh["wa"].split("text=")[1]); assert j["report_no"] in txt and sh["url"] in txt and "ٹی بی" in txt


def test_phone_not_exported_and_deleted_with_record(c):
    j = post(c, clinical=SICK, ref="Q-4", save=True, whatsapp="923001234567", consent=True).json(); tok = j["share"]["token"]
    assert "923001234567" not in c.get("/api/patients/export.csv").text and "923001234567" not in json.dumps(c.get("/api/patients/Q-4").json())
    assert patients.share_of_visit(j["saved"])["phone"] == "923001234567"
    c.delete("/api/patients/Q-4"); assert c.get(f"/v/{tok}").status_code == 404 and c.get(f"/v/{tok}/pdf").status_code == 404


@pytest.mark.parametrize("tok", ["x", "../etc", "a" * 50, "AAAAAAAAAAAA", "%00"])
def test_bad_tokens_404(c, tok): assert c.get(f"/v/{tok}").status_code == 404


def test_verify_page_is_public_even_with_pin(c, monkeypatch):
    tok = post(c, clinical=SICK, ref="Q-5", save=True).json()["share"]["token"]; monkeypatch.setenv("TBSCREEN_PIN", "7")
    assert c.get(f"/v/{tok}").status_code == 200 and c.get("/api/patients").status_code == 401


def test_child_report_also_gets_qr(c):
    sh = post(c, child=dict(age=4, cough=True), ref="Q-6", save=True).json()["share"]; assert c.get(sh["url"].replace("https://lens.example.org", "") + "/pdf").content[:4] == b"%PDF"


def test_qr_encodes_the_link(): assert b"PNG" in share.qr_png("https://x.org/v/abc")[:8]


def test_message_text_urdu_only():
    t = share.whatsapp_text("Higher", "TBL-2026-000001-X", "https://x/v/y", "ur"); assert "TBL-2026-000001-X" in t and "https://x/v/y" in t and "Screening aid" not in t


def test_validation_flags_enriched_samples_and_subgroup_gaps():
    r = np.random.default_rng(5); n = 800
    df = pd.DataFrame(dict(age=r.integers(18, 70, n), male=r.integers(0, 2, n), prior_tb="no", cough=r.integers(0, 2, n), fever=r.integers(0, 2, n), nightsweats=r.integers(0, 2, n), weightlost=r.integers(0, 2, n), chestpain=0, hiv=r.integers(0, 2, n)))
    df["cough_dur"] = np.where(df.cough == 1, 3, 0); z = np.where(df.hiv == 1, -1.0 + 0.2 * df.cough, -0.2 + 2.5 * df.cough + 2 * df.weightlost); df["tb"] = (r.random(n) < 1 / (1 + np.exp(-z))).astype(int)
    d = V.analyse(df.to_csv(index=False).encode())
    assert "enriched" in d["warnings"] and "HIV positive" in d["clinical"]["subgroups"] and all(k in d["clinical"]["subgroups"]["HIV positive"] for k in ("sens", "spec"))


def test_new_keys_in_both_languages():
    from tbscreen import i18n
    for k in ("wa_head", "wa_title", "wa_consent", "wa_send", "share_qr", "scan_verify", "e_phone_format", "e_consent_required", "e_save_for_share", "val_w_enriched", "val_w_subgroup_gap", "val_sg"): assert i18n.T["en"][k] and i18n.T["ur"][k]
