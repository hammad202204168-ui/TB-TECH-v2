"""Find more open-licence TB documents and add them to knowledge/sources.json (then run scripts/fetch_knowledge.py to download them).

    python scripts/discover_knowledge.py --per-topic 3 [--dry-run]

Europe PMC: open-access papers with full text under a plain CC BY licence, 2018 or later, ranked by relevance for each topic query below (reviews and guidelines first).
CDC: every page linked from cdc.gov/tb/hcp that has enough text. Nothing is chosen by hand beyond the topic list, which is the list of what a TB assistant should know."""
import argparse, json, re, sys, time
from pathlib import Path
import requests
ROOT = Path(__file__).resolve().parent.parent; SRC = ROOT / "knowledge" / "sources.json"; UA = {"User-Agent": "TBTech-knowledge-fetch/1.0 (research)"}
SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
TOPICS = """tuberculosis pregnancy treatment safety
tuberculous meningitis treatment
HIV tuberculosis antiretroviral therapy timing
interferon gamma release assay tuberculin skin test latent tuberculosis
Xpert MTB/RIF Ultra diagnostic accuracy
BCG vaccine efficacy
tuberculosis vaccine candidates M72
malnutrition nutrition tuberculosis
adverse events hepatotoxicity anti-tuberculosis drugs
tuberculosis infection control health facilities
digital adherence technology tuberculosis treatment
tuberculosis stigma
tuberculosis prisons incarceration
tuberculosis older adults elderly
extrapulmonary tuberculosis
pleural tuberculosis diagnosis
spinal tuberculosis
bedaquiline pretomanid linezolid regimen drug-resistant tuberculosis
rifapentine isoniazid 3HP preventive treatment
COVID-19 impact on tuberculosis services
urine lipoarabinomannan LAM tuberculosis HIV
post-tuberculosis lung disease
smoking tobacco tuberculosis
alcohol use tuberculosis outcomes
mental health depression tuberculosis
immune reconstitution inflammatory syndrome tuberculosis
tuberculosis children treatment dosing
health care workers tuberculosis prevention
airborne transmission tuberculosis ventilation ultraviolet
multidrug-resistant tuberculosis XDR definitions
catastrophic costs tuberculosis social protection
vitamin D tuberculosis
global tuberculosis mortality burden
End TB Strategy targets
people who inject drugs tuberculosis
stool Xpert children tuberculosis diagnosis
point-of-care ultrasound tuberculosis
ocular tuberculosis
loss to follow-up tuberculosis treatment
tuberculosis HIV diagnosis smear-negative
tuberculous pericarditis
host blood transcriptional signature tuberculosis progression biomarker
delays care-seeking tuberculosis
congenital neonatal tuberculosis
whole genome sequencing drug resistance tuberculosis
community health worker tuberculosis screening
tuberculosis diabetes screening
tuberculosis contact investigation
tuberculosis case finding migrants refugees
latent tuberculosis infection treatment adherence completion
tuberculosis treatment outcomes success rate
tuberculosis drug susceptibility testing
tuberculosis sputum smear microscopy culture
chest radiography tuberculosis interpretation
tuberculosis in people with HIV preventive therapy
tuberculosis and silicosis occupational
tuberculosis women gender
tuberculosis adolescents
tuberculosis lymph node
abdominal tuberculosis
tuberculosis genitourinary
tuberculosis treatment shortening four-month regimen
rifampicin-resistant tuberculosis all-oral regimens
tuberculosis kidney disease dialysis
tuberculosis immunosuppression biologics TNF
tuberculosis and cancer
tuberculosis housing crowding social determinants
tuberculosis private sector engagement
tuberculosis notification reporting surveillance
tuberculosis modelling elimination
tuberculosis diagnostics point-of-care
tuberculosis pharmacokinetics drug levels
tuberculosis drug-drug interactions
tuberculosis treatment monitoring sputum culture conversion
tuberculosis relapse recurrence
tuberculosis mortality early deaths hospitalised
tuberculosis nutritional support food
tuberculosis pharmacovigilance
tuberculosis pediatric formulations
tuberculosis airborne infection control masks respirators
tuberculosis cough monitoring digital
artificial intelligence tuberculosis diagnosis""".strip().splitlines()


def epmc(topic, n):
    q = f'({topic}) AND OPEN_ACCESS:y AND HAS_FT:y AND LICENSE:"cc by" AND PUB_YEAR:[2018 TO 2026]'
    for wait in (0, 3, 8, 20):
        time.sleep(wait)
        r = requests.get(SEARCH, params=dict(query=q, format="json", pageSize=n * 3, resultType="lite"), headers=UA, timeout=60)
        if r.status_code != 503: break
    r.raise_for_status()
    out = []
    for x in r.json().get("resultList", {}).get("result", []):
        if x.get("pmcid"): out.append(dict(id=x["pmcid"], topic=topic[:90], title=x.get("title", "")[:120], review=bool(re.search(r"review|guideline|meta-analysis|consensus", (x.get("title", "") + " " + str(x.get("pubType", ""))), re.I))))
    out.sort(key=lambda d: not d["review"]); return out[:n]


def cdc_links():
    r = requests.get("https://www.cdc.gov/tb/hcp/index.html", headers=UA, timeout=60); r.raise_for_status()
    urls = sorted({"https://www.cdc.gov" + m.split("#")[0] for m in re.findall(r'href="(/tb/hcp/[a-z0-9\-/]+\.html)"', r.text)})
    return [dict(url=u, topic=u.split("/tb/")[1].replace(".html", "").replace("/", " - ")) for u in urls]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--per-topic", type=int, default=3); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    src = json.loads(SRC.read_text()); have = {e["id"] for e in src["europepmc"]}; new = []
    for t in TOPICS:
        try: found = epmc(t, a.per_topic)
        except Exception as e: print("search failed:", t, e); continue
        for d in found:
            if d["id"] not in have: have.add(d["id"]); new.append(dict(id=d["id"], topic=d["topic"])); print("+", d["id"], "|", t[:40], "|", d["title"][:60])
        time.sleep(1.0)
    cdc_have = {e["url"] for e in src["cdc"]}; ncdc = [e for e in cdc_links() if e["url"] not in cdc_have]; print(len(new), "new papers,", len(ncdc), "new CDC pages")
    if not a.dry_run: src["europepmc"] += new; src["cdc"] += ncdc; SRC.write_text(json.dumps(src, indent=2, ensure_ascii=False) + "\n")


main()
