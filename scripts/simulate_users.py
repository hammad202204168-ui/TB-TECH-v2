"""Simulate N users against a running server and check invariants. Usage: python scripts/simulate_users.py --url http://127.0.0.1:8124 --n 1000 --out docs/SIMULATION_1000.md
Nothing here is real patient data. The checks are about the software (no crashes, rules respected, privacy kept, numbers unique), not about accuracy."""
import argparse, io, json, random, re, sys, time, collections, concurrent.futures as cf
import httpx
from PIL import Image

LEVELS = {"Lower": 0, "Intermediate": 1, "Higher": 2}


def adult(r, extreme=False):
    age = r.choice([r.randint(15, 24), r.randint(25, 49), r.randint(50, 64), r.randint(65, 95)])
    cough = r.random() < .45
    c = dict(age=age, male=r.random() < .55, tb_history=r.choices(["never", "past"], [.88, .12])[0], cough=cough, cough_dur=r.randint(1, 5) if cough else 0, fever=r.random() < .3, nightsweats=r.random() < .25, weightlost=r.random() < .3, chestpain=r.random() < .15)
    if r.random() < .3: c["crp"] = round(r.uniform(0, 120), 1)
    if r.random() < .08: c["cad"] = round(r.uniform(0, 100), 1)
    sup = {}
    if r.random() < .5:
        sup = dict(hemoptysis=r.random() < .06, diabetes=r.random() < .15, contact=r.random() < .12, smoker=r.random() < .2, hiv=r.choice(["", "", "neg", "pos"]))
        if r.random() < .3: sup["bmi"] = round(r.uniform(14, 35), 1)
        if r.random() < .15: sup["xpert"] = r.choice(["not_detected", "detected", "rif_resistant"])
    return c, sup


def child(r): return dict(age=round(r.uniform(0, 14.9), 1), male=r.random() < .5, cough=r.random() < .4, fever=r.random() < .3, poor_weight_gain=r.random() < .25, contact=r.random() < .2, hiv=r.choice(["", "", "neg", "pos"]))


BAD = [
    ("age_low", dict(clinical=dict(age=14, male=True, tb_history="never"))), ("age_high", dict(clinical=dict(age=200, male=True, tb_history="never"))), ("no_duration", dict(clinical=dict(age=30, male=True, tb_history="never", cough=True))),
    ("neg_crp", dict(clinical=dict(age=30, male=True, tb_history="never", crp=-5))), ("extra_field", dict(clinical=dict(age=30, male=True, tb_history="never", evil=1))), ("on_treatment", dict(clinical=dict(age=30, male=True, tb_history="current"))),
    ("empty", dict()), ("child_both", dict(child=dict(age=3), clinical=dict(age=30, male=True, tb_history="never"))), ("child_old", dict(child=dict(age=15))), ("bad_lang", dict(clinical=dict(age=30, male=True, tb_history="never"), lang="xx")),
    ("bad_hiv", dict(clinical=dict(age=30, male=True, tb_history="never"), support=dict(hiv="maybe"))), ("huge_ref", dict(clinical=dict(age=30, male=True, tb_history="never"), ref="A" * 500, save=True)),
    ("id_like_ref", dict(clinical=dict(age=30, male=True, tb_history="never"), ref="42101-1234567-1", save=True)), ("sql_ref", dict(clinical=dict(age=30, male=True, tb_history="never"), ref="x'; DROP TABLE visits;--", save=True)),
    ("bad_phone", dict(clinical=dict(age=30, male=True, tb_history="never"), ref="B-1", save=True, whatsapp="12", consent=True)), ("no_consent", dict(clinical=dict(age=30, male=True, tb_history="never"), ref="B-2", save=True, whatsapp="+923001234567")),
    ("phone_unsaved", dict(clinical=dict(age=30, male=True, tb_history="never"), whatsapp="+923001234567", consent=True)), ("nan", None)]


def png(r):
    b = io.BytesIO(); Image.effect_noise((256, 256), r.randint(10, 80)).save(b, "PNG"); return b.getvalue()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--url", default="http://127.0.0.1:8124"); ap.add_argument("--n", type=int, default=1000); ap.add_argument("--out", default=""); ap.add_argument("--seed", type=int, default=7); ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args(); r0 = random.Random(a.seed); base = a.url.rstrip("/")
    info = httpx.get(base + "/api/info", timeout=20).json(); xray_ok = info.get("xray_available")
    plan = []
    for i in range(a.n):
        k = r0.random()
        kind = "adult" if k < .52 else "child" if k < .62 else "invalid" if k < .72 else "saved" if k < .84 else "share" if k < .90 else "xray" if k < .94 else "report" if k < .97 else "pdf"
        plan.append((i, kind, r0.randint(0, 10**9)))
    fails, stats, lat = [], collections.Counter(), []
    saved = []   # (report_no, token, level)

    def do(item):
        i, kind, sd = item; r = random.Random(sd); t0 = time.time(); out = []
        with httpx.Client(base_url=base, timeout=60) as h:
            def screen(payload, files=None):
                rr = h.post("/api/screen", data={"data": json.dumps(payload)}, files=files); lat.append(time.time() - t0); return rr
            try:
                if kind == "adult":
                    c, sup = adult(r); p = dict(clinical=c); rr = screen(p); j = rr.json()
                    if rr.status_code != 200: return [("adult_status", i, rr.status_code, rr.text[:120])]
                    if j["overall"] not in LEVELS or not 0 <= j["position"] <= 1: out.append(("bad_result", i, j["overall"]))
                    if r.random() < .5 and sup:
                        j2 = screen(dict(clinical=c, support=sup)).json()
                        if LEVELS[j2["overall"]] < LEVELS[j["overall"]]: out.append(("support_lowered_level", i, c, sup))
                        if sup.get("hemoptysis") and j2["overall"] == "Lower": out.append(("hemoptysis_lower", i))
                        if sup.get("xpert") in ("detected", "rif_resistant") and j2["overall"] != "Higher": out.append(("xpert_pos_not_higher", i))
                    j3 = screen(p).json()
                    if (j3["overall"], round(j3["position"], 6)) != (j["overall"], round(j["position"], 6)): out.append(("not_deterministic", i))
                    # adding a symptom must never lower the score
                    for s in ("cough", "fever", "nightsweats", "weightlost"):
                        if not c[s]:
                            c2 = dict(c, **{s: True}); 
                            if s == "cough": c2["cough_dur"] = 3
                            jj = screen(dict(clinical=c2)).json()
                            if jj["position"] + 1e-9 < j["position"]: out.append(("symptom_lowered_score", i, s, c, j["position"], jj["position"]))
                            break
                    if not r.random() < 2: pass
                    if sum(bool(c[k]) for k in ("cough", "fever", "nightsweats", "weightlost")) == 0 and not c.get("crp") and not c.get("cad") and j["overall"] == "Higher": out.append(("higher_without_symptoms", i))
                    if j.get("pathway") is None or j.get("groups") is None: out.append(("no_pathway", i))
                elif kind == "child":
                    cd = child(r); rr = screen(dict(child=cd)); j = rr.json()
                    if rr.status_code != 200 or j["mode"] != "child": return [("child_status", i, rr.status_code, rr.text[:120])]
                    if (cd["cough"] or cd["fever"] or cd["poor_weight_gain"]) and cd["contact"] and j["overall"] != "Higher": out.append(("child_symptom_contact_not_higher", i))
                    if not (cd["cough"] or cd["fever"] or cd["poor_weight_gain"] or cd["contact"] or cd["hiv"] == "pos") and j["overall"] != "Lower": out.append(("child_clean_not_lower", i))
                elif kind == "invalid":
                    name, p = r.choice(BAD)
                    if p is None:
                        rr = h.post("/api/screen", data={"data": "{not json"}); name = "bad_json"
                    else: rr = screen(p)
                    if rr.status_code >= 500: out.append(("server_error_on_invalid", i, name, rr.status_code, rr.text[:120]))
                    elif rr.status_code == 200: out.append(("invalid_accepted", i, name))
                elif kind in ("saved", "share"):
                    c, sup = adult(r); ref = f"SIM-{i}"; p = dict(clinical=c, ref=ref, save=True, lang=r.choice(["en", "ur", "both"]))
                    if sup: p["support"] = sup
                    phone = None
                    if kind == "share": phone = "+92 3%02d %07d" % (r.randint(0, 49), r.randint(0, 9999999)); p.update(whatsapp=phone, consent=True)
                    rr = screen(p); j = rr.json()
                    if rr.status_code != 200: return [("save_status", i, rr.status_code, rr.text[:160])]
                    rn, sh = j["report_no"], j["share"]
                    if not re.fullmatch(r"TBL-\d{4}-\d{6}-[A-Z]", rn or ""): out.append(("bad_report_no", i, rn))
                    if not sh or not sh["token"]: out.append(("no_share", i))
                    else:
                        v = h.get(sh["url"].replace("https://", "http://") if False else "/v/" + sh["token"])
                        if v.status_code != 200 or rn not in v.text: out.append(("verify_page_bad", i, v.status_code))
                        if kind == "share" and not (sh["wa"] and sh["wa"].startswith("https://wa.me/92")): out.append(("no_wa_link", i))
                        if kind == "saved" and sh["wa"]: out.append(("wa_without_phone", i))
                        if i % 7 == 0:
                            for _ in range(20):
                                pdf = h.get("/v/" + sh["token"] + "/pdf")
                                if pdf.status_code != 503: break
                                time.sleep(1)
                            if pdf.status_code != 200 or pdf.content[:4] != b"%PDF": out.append(("pdf_bad", i))
                        saved.append((rn, sh["token"], j["overall"], bool(phone)))
                    g = h.get(f"/api/reports/{rn}")
                    if g.status_code != 200 or g.json()["visit"]["ref"] != ref: out.append(("lookup_failed", i, g.status_code))
                elif kind == "xray":
                    c, _ = adult(r); rr = screen(dict(clinical=c), files={"image": ("x.png", png(r), "image/png")})
                    if rr.status_code >= 500: out.append(("xray_500", i, rr.text[:120]))
                    elif rr.status_code == 200:
                        j = rr.json()
                        if xray_ok and not (j["xray"].get("band") or j["xray"].get("error")): out.append(("xray_no_outcome", i))
                    bad = h.post("/api/screen", data={"data": json.dumps(dict(clinical=c))}, files={"image": ("x.png", b"not an image", "image/png")})
                    if bad.status_code >= 500: out.append(("garbage_image_500", i, bad.text[:120]))
                elif kind == "report":
                    body = r.choice([b"CRP 12 mg/L\nESR 55 mm/hr\nHb 9.8 g/dL", b"\x00\x01garbage", b"Xpert MTB detected, Rifampicin resistance not detected", b"", b"x" * 3000])
                    rr = h.post("/api/extract", files={"file": ("r.txt", body, "text/plain")})
                    if rr.status_code >= 500: out.append(("extract_500", i, rr.text[:120]))
                elif kind == "pdf":
                    c, sup = adult(r); lang = r.choice(["en", "ur", "both"]); rr = h.post("/api/report", data={"data": json.dumps(dict(clinical=c, support=sup or None, lang=lang))})
                    if rr.status_code != 200 or rr.content[:4] != b"%PDF": out.append(("pdf_status", i, lang, rr.status_code, rr.text[:100]))
            except Exception as e: out.append(("exception", i, kind, repr(e)[:160]))
        return out

    t0 = time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for res in ex.map(do, plan):
            for f in res: fails.append(f)
    dur = time.time() - t0
    # global checks after the run
    with httpx.Client(base_url=base, timeout=60) as h:
        rns = [s[0] for s in saved]
        if len(set(rns)) != len(rns): fails.append(("duplicate_report_numbers", len(rns) - len(set(rns))))
        csv = h.get("/api/patients/export.csv").text
        if re.search(r"\+?92\s?3\d{2}\s?\d{7}|923\d{9}", csv): fails.append(("phone_in_export",))
        st = h.get("/api/stats").json(); exp_visits = len(saved)
        if st["visits"] != exp_visits: fails.append(("visit_count_mismatch", st["visits"], exp_visits))
        mon = h.get("/api/monitor").json(); fu = h.get("/api/followups").status_code
        if fu != 200: fails.append(("followups_status", fu))
    cnt = collections.Counter(p[1] for p in plan); lat.sort()
    p = lambda q: round(lat[int(q * (len(lat) - 1))] * 1000) if lat else None
    lines = [f"# Simulation of {a.n} users", "", f"Server: {base}. Seed {a.seed}. {a.workers} parallel workers. Run time {dur:.1f} s. X-ray model available: {bool(xray_ok)}.", "",
             "| User type | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(cnt.items())]
    lines += ["", f"Screen request latency (ms): median {p(.5)}, 95th percentile {p(.95)}, slowest {p(1)}.", f"Reports saved: {len(saved)}; unique report numbers: {len(set(rns))}; monitor status: {mon['status']}.", "", f"## Failures: {len(fails)}", ""]
    byk = collections.Counter(f[0] for f in fails)
    lines += [f"- {k}: {v}" for k, v in byk.items()] or ["None."]
    if fails: lines += ["", "First examples:", ""] + [f"- `{json.dumps(f, default=str)[:300]}`" for f in fails[:15]]
    txt = "\n".join(lines) + "\n"; print(txt)
    if a.out: open(a.out, "w").write(txt)
    sys.exit(1 if fails else 0)


if __name__ == "__main__": main()
