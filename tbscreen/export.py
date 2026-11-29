"""Data export for the clinic: CSV, NDJSON, and a FHIR R4 Bundle of RiskAssessment resources (qualitative risk only; a screening result, not a diagnosis)."""
import json
from . import db, store
import pandas as pd

COLS = "id,ref,ts,age,male,tb_history,symptoms,crp,cad,mode,tier,clinical_band,clinical_pos,xray_band,xray_pos,overall,position,outcome,version"
RISK = {"Lower": ("low", "Low"), "Intermediate": ("moderate", "Moderate"), "Higher": ("high", "High")}


def visits(since=None):
    q = f"SELECT {COLS} FROM visits" + (" WHERE ts>=?" if since else "") + " ORDER BY id"
    return [dict(r) for r in db.conn().execute(q, (since,) if since else ())]


def as_csv(rows): return store.safe_csv(pd.DataFrame(rows, columns=COLS.split(",")))


def as_ndjson(rows): return "\n".join(json.dumps(r, default=str) for r in rows) + ("\n" if rows else "")


def as_fhir(rows):
    ent = []
    for r in rows:
        code, txt = RISK.get(r["overall"], ("negligible", str(r["overall"])))
        res = dict(resourceType="RiskAssessment", id=f"visit-{r['id']}", status="final", subject=dict(identifier=dict(system="urn:tbtech:clinic-reference", value=r["ref"])), occurrenceDateTime=r["ts"],
                   method=dict(text=f"TB TECH v2 screening ({r['mode']}), model {r['version']}"),
                   prediction=[dict(outcome=dict(text="Possible active TB (screening level, not a diagnosis)"), qualitativeRisk=dict(coding=[dict(system="http://terminology.hl7.org/CodeSystem/risk-probability", code=code, display=txt)], text=txt))])
        if r["outcome"]: res["note"] = [dict(text=f"Confirmed outcome recorded: {r['outcome']}")]
        ent.append(dict(fullUrl=f"urn:uuid:visit-{r['id']}", resource=res))
    return dict(resourceType="Bundle", type="collection", total=len(ent), entry=ent)
