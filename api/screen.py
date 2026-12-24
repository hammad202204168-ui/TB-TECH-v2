"""Screening endpoints for the web page. Three ways in: clinical data only, chest X-ray only, or both (the higher level sets the overall result)."""
import json, os, datetime as dt
from typing import Optional
from fastapi import Body, BackgroundTasks, APIRouter, HTTPException, UploadFile, File, Form, Depends, Header, Request as HttpRequest
from fastapi.responses import Response, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import time, hashlib, contextvars
from tbscreen import analytics, jobs, db, obs, share, pathway, monitor, store, engine as E, advice, patients, supporting, extract, settings, auth, evidence, paediatric, __version__
from tbscreen.i18n import T, tr, APP_NAME
from tbscreen.modules import xray

router = APIRouter()
_HIST = contextvars.ContextVar("hist_allowed", default=False)     # earlier visits of a reference code are shown only to callers who passed the PIN check (open dev mode counts as passed)
MAX_IMAGE = 12 * 2**20; MAX_JSON = 24_000
LV = {"Lower": 0, "Intermediate": 1, "Higher": 2}; NAME = {v: k for k, v in LV.items()}


class Clinical(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: float = Field(..., ge=15, le=110)
    male: bool
    tb_history: str = Field("never", pattern="^(never|past|current)$")
    cough: bool = False
    cough_dur: int = Field(0, ge=0, le=5)
    fever: bool = False
    chestpain: bool = False
    nightsweats: bool = False
    weightlost: bool = False
    crp: Optional[float] = Field(None, ge=0, le=900)
    cad: Optional[float] = Field(None, ge=0, le=100)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clinical: Optional[Clinical] = None
    ref: str = Field("", max_length=100)
    save: bool = False
    visit_id: Optional[int] = Field(None, ge=1)
    support: Optional[supporting.Support] = None
    child: Optional[paediatric.Child] = None
    lang: str = Field("en", pattern="^(en|ur|both)$")
    whatsapp: str = Field("", max_length=30)
    consent: bool = False


@router.get("/api/i18n")
def i18n(): return T


@router.get("/api/info")
def info(): return dict(xray_available=xray.available(), name=APP_NAME, pin_required=bool(os.environ.get("TBSCREEN_PIN") or os.environ.get("TBSCREEN_STAFF_PIN")), accounts=auth.has_users(), version=__version__)


@router.get("/api/mascot/{level}", include_in_schema=False)
def mascot_svg(level: str, bg: int = 1):
    from tbscreen import mascot
    if level not in ("Lower", "Intermediate", "Higher"): raise HTTPException(404, "not_found")
    return Response(mascot.svg(level, 240, bool(bg)), media_type="image/svg+xml")


def parse(data):
    try: return Request(**json.loads(data))
    except (ValueError, TypeError, ValidationError) as e:
        raise HTTPException(422, "invalid data: " + ("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:300] if isinstance(e, ValidationError) else "unreadable"))


def _finish(req, res, inner, sa, c, tier, a, text, extra, child=None):
    """Shared by adult and child screens: comparison with the previous visit, notes on extra findings, report number, evidence."""
    overall, pos, mode, xr = res["overall"], res["position"], res["mode"], res["xray"]
    ref = (req.ref or "").strip(); res["ref"] = ref; res["trend"] = None; res["history"] = []
    if ref:
        try: patients.valid_ref(ref)
        except ValueError as e: raise HTTPException(422, str(e))
        h = patients.history(ref) if _HIST.get() else []; res["history"] = [dict(id=v["id"], ts=v["ts"], overall=v["overall"], position=v["position"], mode=v["mode"], outcome=v["outcome"]) for v in h]
        if h:
            cs = {k: bool(getattr(c, k)) for k in ("cough", "fever", "nightsweats", "weightlost", "chestpain")} if c else ({"cough": child.cough, "fever": child.fever, "weightlost": child.poor_weight_gain} if child else {})
            tr_ = patients.trend(h[-1], dict(position=pos, overall=overall, mode=mode, tier=tier, symptoms=cs, ts=dt.datetime.now().isoformat(timespec="seconds")))
            if tr_: tr_["visits"] = len(h); res["trend"] = tr_
    res["support_notes"] = {L: dict(zip(("notes", "urgent"), advice.support_notes(sa, L))) for L in ("en", "ur")}
    res["trend_text"] = {L: advice.trend_lines(res["trend"], L, lambda b, L=L: tr(L, "band_" + b)) for L in ("en", "ur")}
    sp = req.support
    sup = sp.model_dump() if sp else ({"hiv": child.hiv, "contact": child.contact} if child else {})
    age = c.age if c else (child.age if child else None); th = c.tb_history if c else "never"; sym_any = bool(c and (c.cough or c.fever or c.nightsweats or c.weightlost or c.chestpain)) or bool(child and (child.cough or child.fever or child.poor_weight_gain))
    res["groups"] = pathway.groups(age, th, sup)
    res["pathway"] = pathway.build(overall, sup.get("hiv") == "pos", sym_any, c.crp if c else None, bool(xr.get("band")), child is not None)
    res["x_cautions"] = pathway.x_cautions(age, th, sup.get("hiv", "")) if xr.get("band") else []
    res["evidence"] = evidence.for_result(xray=bool(xr.get("band")), crp_hiv=bool(sp and sp.hiv == "pos" and c is not None and c.crp is not None and c.crp > 5), hiv_sym=bool(sp and sp.hiv == "pos"),
                                          xpert=bool(sp and sp.xpert), child=child is not None, contact=bool(sup.get("contact")), undernutrition="undernutrition" in res["groups"])
    res["site_thresholds"] = bool(settings.clin_thr() or settings.xray_thr())
    res["report_no"] = None
    if req.visit_id and not _HIST.get(): raise HTTPException(401, "pin_required")
    if req.visit_id:
        v = patients.get_visit(req.visit_id)
        if not v or v["ref"] != ref: raise HTTPException(422, "visit_not_found")
        res["report_no"] = patients.report_no(v)
    inner["report_no"] = res["report_no"]
    inner.update(support_notes=res["support_notes"], overall=overall, a=a, text=text, mode=mode, xray=xr, extra=extra, trend=res["trend"], trend_text=res["trend_text"], history=res["history"], lang=req.lang, evidence=res["evidence"])
    return res, inner


def _analyze_child(req):
    ch = req.child; lvl = paediatric.level(ch); pos = paediatric.POS[lvl]; inner = dict(ref=req.ref, child=ch.model_dump(), support=None)
    text, extra = {}, {}
    for L in ("en", "ur"): text[L], extra[L] = paediatric.compose(ch, L); extra[L]["about"] = advice.about(L)
    clin = dict(band=lvl, position=pos, tier="child", reasons=[])
    res = dict(mode="child", overall=lvl, position=pos, clinical=clin, xray=dict(provided=False, available=xray.available()), text=text, extra=extra, warnings=[])
    inner["clinical_input"] = dict(age=ch.age, male=ch.male, tb_history="never", cough=ch.cough, fever=ch.fever, weightlost=ch.poor_weight_gain, nightsweats=False, chestpain=False)
    a = dict(overall=lvl)
    return _finish(req, res, inner, supporting.assess(None, False), None, "child", a, text, extra, child=ch)


def analyze(req, raw):
    if req.child is not None:
        if req.clinical is not None or raw: raise HTTPException(422, "child_only")
        return _analyze_child(req)
    """Returns (result for the screen, internals for the PDF)."""
    c = req.clinical; clin = None; xr = dict(provided=False, available=xray.available()); inner = dict(ref=req.ref)
    if c is None and not raw: raise HTTPException(422, "nothing_to_check")
    if c is not None:
        if c.tb_history == "current": raise HTTPException(422, "on_tb_treatment")
        if c.cough and c.cough_dur == 0: raise HTTPException(422, "cough_dur")
        x = c.model_dump(); x["age_group"] = E.age_to_group(c.age); x["prior_tb"] = c.tb_history == "past"; x["cough_dur"] = c.cough_dur if c.cough else 0
        r = E.score(x, thr=settings.clin_thr()); clin = dict(band=r["band"], position=r["position"], tier=r["tier"], p=round(r["probability"], 4), base_p=round(r["base_probability"], 4), conformal=r.get("conformal"),
                    waterfall=[dict(feature=n, effect=round(v, 3)) for n, v in r["shap"] if abs(v) > 0.005][:8], reasons=[dict(feature=n, effect=round(v, 3)) for n, v in r["shap"][:6] if abs(v) > 0.01])
        inner.update(clinical_input=c.model_dump(), shap=r["shap"], features=r["features"], who_positive=r["who_positive"], cough_2w=r["cough_2w"], warnings=r["warnings"], tier=r["tier"])
    if raw:
        if not xray.available():
            if c is None: raise HTTPException(422, "xray_not_installed")
            xr["error"] = "not_installed"
        else:
            try:
                xray.check_image(raw); q = xray.quality(raw); oc = xray.occlusion(raw); pr = oc["prob"]
                xt = settings.xray_thr(); xr.update(provided=True, band=xray.finding(pr, xt), position=xray.position(pr, xt), borderline=xray.borderline(pr, xt), heat=oc["heat"], grid=oc["grid"], conformal=xray.conformal(pr), peak=oc["peak"], quality=q["issues"]); inner["image"] = raw
            except ValueError as e:
                if c is None: raise HTTPException(422, "x-ray: " + str(e))
                xr["error"] = str(e)
    levels = [LV[b] for b in (clin and clin["band"], xr.get("band")) if b]; overall = NAME[max(levels)]
    pos = max([p for p in (clin and clin["position"], xr.get("position")) if p is not None])
    sym_any = bool(c and (c.cough or c.fever or c.nightsweats or c.weightlost or c.chestpain))
    sa = supporting.assess(req.support, sym_any, c.crp if c else None)
    if sa["min_level"] > LV[overall]:
        overall = NAME[sa["min_level"]]; pos = max(pos, 0.67 if sa["min_level"] == 2 else 0.34)
    elif sa["min_level"] == 2: pos = max(pos, 0.67)
    inner["support"] = req.support.model_dump() if req.support else None
    a = dict(overall=overall, clinical=clin and clin["band"], xray=xr if xr.get("band") else None, f=inner.get("features"), who_positive=inner.get("who_positive"), cough_2w=inner.get("cough_2w"),
             reasons=inner.get("shap", []), crp=c.crp if c else None, support_urgent=sa["urgent"], hiv=req.support.hiv if req.support else "")
    text = {L: advice.compose(a, L, lambda b, L=L: tr(L, "band_" + b), lambda n, L=L: tr(L, "f_" + n)) for L in ("en", "ur")}
    mode = "both" if (clin and xr.get("band")) else "clinical" if clin else "xray"
    sym = sym_any
    extra = {L: dict(followup=advice.followup(overall, sym, L), about=advice.about(L), factors=advice.patient_factors(a, L)) for L in ("en", "ur")}
    res = dict(mode=mode, overall=overall, position=pos, clinical=clin, xray=xr, text=text, extra=extra, warnings=inner.get("warnings", []))
    return _finish(req, res, inner, sa, c, clin and clin["tier"], a, text, extra)


@router.post("/api/extract")
async def extract_report(file: UploadFile = File(...)):
    raw = await file.read(extract.MAX_BYTES + 1)
    try:
        out = extract.extract(raw, file.filename or ""); out["report_no"] = patients.find_report_no(out.pop("text", ""))
        return out
    except ValueError as e: raise HTTPException(422, str(e))
    except Exception: raise HTTPException(422, "unreadable_file")


def role_of(x_pin, authorization=None):
    """'admin', 'staff', 'viewer' or None: PINs (TBSCREEN_PIN / TBSCREEN_STAFF_PIN), or a login token (Authorization: Bearer ...). With no PIN and no user the app is open (development) and everyone is admin."""
    from tbscreen import auth
    return auth.role_for(x_pin, authorization)


def pin_ok(x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
    """Staff or admin: saving visits, records, follow-ups."""
    r = role_of(x_pin, authorization)
    if r is None: raise HTTPException(401, "pin_required", headers={"WWW-Authenticate": "Bearer"})
    if r == "viewer": raise HTTPException(403, "staff_required")


def admin_ok(x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
    """Admin only: deleting patients, thresholds, revoking links, backups, exports, webhook, users."""
    r = role_of(x_pin, authorization)
    if r is None: raise HTTPException(401, "pin_required", headers={"WWW-Authenticate": "Bearer"})
    if r != "admin": raise HTTPException(403, "admin_required")


def viewer_ok(x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
    """Any signed-in role (viewer, staff, admin): assistant and read-only pages."""
    if role_of(x_pin, authorization) is None: raise HTTPException(401, "pin_required", headers={"WWW-Authenticate": "Bearer"})


async def read_image(image):
    raw = await image.read(MAX_IMAGE + 1) if image is not None and image.filename else b""
    if len(raw) > MAX_IMAGE: raise HTTPException(413, "file_too_large")
    return raw


def _store_pdf(tok, res, inner):
    from tbscreen.clinical_report import make_report
    try: patients.create_share_pdf(tok, make_report(res, inner, "both"))
    except Exception: pass


def _make_share(request, req, res, inner, phone, bg):
    """Token + QR link for a saved visit; the PDF (both languages) is kept for the link; optional WhatsApp message link."""
    base = share.public_base(request); tok = patients.create_share(res["saved"], b"", phone); url = share.verify_url(base, tok)
    inner["verify_url"] = url
    bg.add_task(_store_pdf, tok, res, inner)      # the PDF is built after the answer has been sent; /v/<token>/pdf says "preparing" until it exists
    sh = patients.share_of_visit(res["saved"])
    out = dict(token=tok, url=url, pdf_url=url + "/pdf", qr=f"/api/qr/{tok}.svg", phone_saved=bool(phone), wa=None, sms=None, expires=sh["expires"] if sh else None)
    if phone:
        txt = share.whatsapp_text(res["overall"], res["report_no"], url, req.lang); out["wa"] = share.whatsapp_link(phone, txt); out["sms"] = share.sms_link(phone, txt)
    return out


def build(auth):
    @router.post("/api/screen", dependencies=[Depends(auth)])
    async def screen(request: HttpRequest, bg: BackgroundTasks, data: str = Form(...), image: Optional[UploadFile] = File(None), x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None), idempotency_key: Optional[str] = Header(default=None)):
        raw = await read_image(image); _HIST.set(role_of(x_pin, authorization) is not None)
        req = parse(data)
        phone = None
        if req.whatsapp.strip():
            if not req.save: raise HTTPException(422, "save_for_share")
            if not req.consent: raise HTTPException(422, "consent_required")
            try: phone = patients.valid_phone(req.whatsapp)
            except ValueError: raise HTTPException(422, "phone_format")
        if req.save: pin_ok(x_pin, authorization)
        idem = idempotency_key if (idempotency_key and req.save and obs.RID.match(idempotency_key)) else None
        fp = hashlib.sha256((data + "|" + str(role_of(x_pin, authorization)) + "|" + str(len(raw))).encode()).hexdigest()
        if idem:                                                          # a retried save (flaky network) returns the first answer instead of creating a second visit
            hit = db.conn().execute("SELECT response FROM idempotency WHERE key=? AND route='/api/screen'", (idem,)).fetchone()
            if hit:
                stored = json.loads(hit[0])
                if stored.get("fp") != fp: raise HTTPException(422, "idempotency_key_reused")      # same key, different request: never hand out another patient's answer
                return JSONResponse(stored["res"], headers={"Idempotent-Replay": "true"})
        t0 = time.perf_counter(); res, inner = analyze(req, raw); ms = (time.perf_counter() - t0) * 1000
        res["saved"] = None; res["share"] = None
        if req.save:
            try: res["saved"] = patients.save_visit(req.ref, res, inner.get("clinical_input"), __version__)
            except ValueError as e: raise HTTPException(422, str(e))
            res["report_no"] = patients.report_no(patients.get_visit(res["saved"])); inner["report_no"] = res["report_no"]
            res["share"] = _make_share(request, req, res, inner, phone, bg)
            try: jobs.notify_visit(res["saved"], res["report_no"], res["overall"], res["mode"])
            except Exception as e: obs.log("webhook_queue_error", error=type(e).__name__)
        try: analytics.log_prediction(res, ms, req.lang, bool(res["saved"]))
        except Exception as e: obs.log("prediction_log_error", error=type(e).__name__)
        obs.count("predictions", band=str(res["overall"]), mode=str(res["mode"]))
        if idem:
            keep = json.loads(json.dumps(res, default=str))
            if keep.get("share"): keep["share"]["wa"] = keep["share"]["sms"] = None            # phone-number links are never kept in the replay cache
            with db.conn() as cx: cx.execute("INSERT OR IGNORE INTO idempotency(key,route,response,created) VALUES(?,?,?,?)", (idem, "/api/screen", json.dumps(dict(fp=fp, res=keep)), jobs.now()))
        return res

    @router.post("/api/whatif", dependencies=[Depends(auth)])
    async def whatif(body: dict = Body(...)):
        """Live what-if: the same engine as a real screen, nothing saved and nothing logged as a patient. Used by the sliders on the result page."""
        if len(json.dumps(body, default=str)) > MAX_JSON: raise HTTPException(413, "payload_too_large")
        _HIST.set(False); body = dict(body); body["save"] = False; body["whatsapp"] = ""; body["consent"] = False; body["visit_id"] = None; body.pop("child", None)
        req = parse(json.dumps(body))
        if req.clinical is None: raise HTTPException(422, "nothing_to_check")
        res, _ = analyze(req, b""); cl = res["clinical"]; obs.count("whatif")
        return dict(overall=res["overall"], position=res["position"], clinical=dict(band=cl["band"], position=cl["position"], tier=cl["tier"], p=cl["p"], base_p=cl["base_p"], conformal=cl.get("conformal"), waterfall=cl.get("waterfall")), pathway=res.get("pathway"))

    @router.get("/api/qr/{token}.svg", include_in_schema=False)
    def qr(token: str, request: HttpRequest):
        if not patients.share_by_token(token): raise HTTPException(404, "not_found")
        return Response(share.qr_svg(share.verify_url(share.public_base(request), token)), media_type="image/svg+xml")

    @router.get("/v/{token}", include_in_schema=False)
    def verify(token: str, request: HttpRequest):
        s = patients.share_by_token(token)
        if not s: raise HTTPException(404, "not_found")
        v = s["visit"]; url = share.verify_url(share.public_base(request), token)
        return HTMLResponse(share.verify_page(v["overall"], v["report_no"], v["ts"][:10], url + "/pdf"), headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    @router.get("/v/{token}/pdf", include_in_schema=False)
    def verify_pdf(token: str):
        s = patients.share_by_token(token)
        if not s: raise HTTPException(404, "not_found")
        if not s["pdf"]: return Response("The report is being prepared. Please try again in a few seconds.", status_code=503, headers={"Retry-After": "3"})
        return Response(s["pdf"], media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="%s.pdf"' % s["visit"]["report_no"], "Cache-Control": "no-store"})

    @router.post("/api/report", dependencies=[Depends(auth)])
    async def report(request: HttpRequest, data: str = Form(...), image: Optional[UploadFile] = File(None), x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
        from tbscreen.clinical_report import make_report
        raw = await read_image(image); _HIST.set(role_of(x_pin, authorization) is not None)
        req = parse(data); res, inner = analyze(req, raw)
        sh = patients.share_of_visit(req.visit_id) if req.visit_id else None
        if sh: inner["verify_url"] = share.verify_url(share.public_base(request), sh["token"])
        return Response(make_report(res, inner, req.lang), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="report_%s.pdf"' % req.lang})

    @router.get("/api/patients", dependencies=[Depends(auth), Depends(pin_ok)])
    def plist(q: str = ""): return patients.list_patients(q)

    @router.get("/api/patients/export.csv", dependencies=[Depends(auth), Depends(admin_ok)])
    def pexport():
        from tbscreen import store
        import pandas as pd
        rows = patients.export_rows()
        return Response(store.safe_csv(pd.DataFrame(rows or [{"ref": ""}])), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="visits.csv"'})

    @router.post("/api/validate", dependencies=[Depends(auth)])
    async def validate(file: UploadFile = File(...)):
        from tbscreen import validation
        raw = await file.read(8 * 1024 * 1024 + 1)
        try: return validation.analyse(raw)
        except ValueError as e: raise HTTPException(422, str(e))

    class Thr(BaseModel):
        model_config = ConfigDict(extra="forbid")
        clin: Optional[list[float]] = Field(None, min_length=2, max_length=2)
        xray: Optional[list[float]] = Field(None, min_length=2, max_length=2)

    @router.get("/api/settings", dependencies=[Depends(auth)])
    def get_settings():
        c = xray._cfg() if xray.available() else {}
        return dict(site=settings.get(), model_defaults=dict(xray=[c.get("thr_low"), c.get("thr_high")] if c else None))

    @router.post("/api/settings/thresholds", dependencies=[Depends(auth), Depends(admin_ok)])
    def set_thr(t: Thr):
        if t.clin is None and t.xray is None: raise HTTPException(422, "nothing_to_check")
        try: settings.set_thresholds(t.clin, t.xray)
        except ValueError: raise HTTPException(422, "bad_thresholds")
        store.log_audit("thresholds_set", f"clin={t.clin} xray={t.xray}")
        return settings.get()

    @router.delete("/api/settings/thresholds", dependencies=[Depends(auth), Depends(admin_ok)])
    def reset_thr():
        settings.reset(); store.log_audit("thresholds_reset"); return settings.get()

    @router.delete("/api/share/{token}", dependencies=[Depends(auth), Depends(admin_ok)])
    def revoke(token: str):
        rn = patients.revoke_share(token)
        if not rn: raise HTTPException(404, "not_found")
        store.log_audit("share_revoked", rn); return dict(revoked=rn)

    @router.get("/api/audit", dependencies=[Depends(auth), Depends(admin_ok)])
    def audit(): return store.audit(100)

    @router.get("/api/monitor", dependencies=[Depends(auth), Depends(pin_ok)])
    def mon(): return monitor.report()

    @router.get("/api/followups", dependencies=[Depends(auth), Depends(pin_ok)])
    def fu(ahead: int = 7): return patients.followups(ahead=max(0, min(60, ahead)))

    @router.get("/api/followups.ics", dependencies=[Depends(auth), Depends(pin_ok)])
    def fu_ics(ahead: int = 7): return Response(patients.ics(patients.followups(ahead=max(0, min(60, ahead)))), media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="followups.ics"'})

    class FB(BaseModel):
        model_config = ConfigDict(extra="forbid")
        visit_id: int = Field(..., ge=1)
        value: str = Field(..., pattern="^(agree|disagree|unsure)$")

    @router.post("/api/feedback", dependencies=[Depends(auth), Depends(pin_ok)])
    def feedback(f: FB):
        try: patients.add_feedback(f.visit_id, "xray_heat", f.value)
        except KeyError: raise HTTPException(404, "not_found")
        return dict(ok=True)

    @router.get("/api/stats", dependencies=[Depends(auth), Depends(pin_ok)])
    def stats(): return patients.stats()

    @router.get("/api/reports/{no}", dependencies=[Depends(auth), Depends(pin_ok)])
    def report_lookup(no: str):
        v = patients.by_report_no(no)
        if not v: raise HTTPException(404, "not_found")
        return dict(report_no=patients.report_no(v), visit=v, visits=patients.history(v["ref"]))

    @router.get("/api/patients/{ref:path}", dependencies=[Depends(auth), Depends(pin_ok)])
    def pget(ref: str):
        try: patients.valid_ref(ref)
        except ValueError as e: raise HTTPException(422, str(e))
        h = patients.history(ref)
        if not h: raise HTTPException(404, "not_found")
        return dict(ref=ref, visits=h)

    @router.delete("/api/patients/{ref:path}", dependencies=[Depends(auth), Depends(admin_ok)])
    def pdel(ref: str):
        n = patients.delete_patient(ref)
        if not n: raise HTTPException(404, "not_found")
        return dict(deleted=n)

    class Outcome(BaseModel):
        model_config = ConfigDict(extra="forbid")
        outcome: str = Field(..., pattern="^(tb|not_tb)$")

    @router.post("/api/visits/{vid}/outcome", dependencies=[Depends(auth), Depends(pin_ok)])
    def vout(vid: int, o: Outcome):
        try: patients.set_outcome(vid, o.outcome)
        except KeyError: raise HTTPException(404, "not_found")
        return dict(ok=True)
    return router
