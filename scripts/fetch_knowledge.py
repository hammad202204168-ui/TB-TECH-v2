"""Download the TB knowledge base used by the assistant (RAG).

    python scripts/fetch_knowledge.py            # CC BY papers (Europe PMC) + CDC pages (public domain)
    python scripts/fetch_knowledge.py --who      # also WHO guideline PDFs (CC BY-NC-SA: non-commercial use only; not committed)
    python scripts/fetch_knowledge.py --only cdc

Each document is saved as knowledge/docs/<id>.md with a header (title, source, licence, date retrieved) so every answer can cite it.
Nothing is invented: the text is what the publisher serves. Re-running refreshes the files; failures are reported, never hidden."""
import argparse, datetime as dt, html, json, re, subprocess, sys, time, xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / "knowledge" / "docs"; UA = {"User-Agent": "TBTech-knowledge-fetch/1.0 (research; contact: repo owner)"}
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/{id}/fullTextXML"


def get(url, **kw):
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            if r.status_code == 200: return r
            if r.status_code in (404, 403): break
        except requests.RequestException: pass
        time.sleep(2 * (i + 1))
    return None


def _text(el): return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def parse_jats(xml_bytes):
    """Europe PMC / JATS full text -> (meta, markdown). Tables, figures and the reference list are left out."""
    root = ET.fromstring(xml_bytes); art = root.find(".//article") if root.tag != "article" else root
    art = art if art is not None else root; front = art.find("front") if art.find("front") is not None else art
    title = _text(front.find(".//article-title")) if front.find(".//article-title") is not None else ""
    journal = _text(front.find(".//journal-title")) if front.find(".//journal-title") is not None else ""
    year = (front.find(".//pub-date/year").text if front.find(".//pub-date/year") is not None else "")
    doi = next((a.text for a in front.findall(".//article-id") if a.get("pub-id-type") == "doi"), "")
    lic = ""
    for l in front.findall(".//license"):
        lic = l.get("{http://www.w3.org/1999/xlink}href") or _text(l)[:120]; break
    parts = []
    ab = front.find(".//abstract")
    if ab is not None:
        parts.append("## Abstract\n" + "\n\n".join(_text(p) for p in ab.iter("p") if _text(p)))
    body = art.find("body")
    def walk(sec, depth):
        t = sec.find("title"); head = _text(t) if t is not None else ""
        if head and head.lower() in ("references", "acknowledgements", "acknowledgments", "funding", "conflict of interest", "conflicts of interest", "competing interests", "author contributions", "data availability", "supplementary material", "abbreviations"): return []
        out = []
        if head: out.append("#" * min(depth + 2, 4) + " " + head)
        for ch in sec:
            if ch.tag == "p":
                x = _text(ch)
                if x: out.append(x)
            elif ch.tag == "sec": out += walk(ch, depth + 1)
        return out
    if body is not None:
        for s in body.findall("sec"): parts += walk(s, 0)
        if not body.findall("sec"): parts += [_text(p) for p in body.iter("p") if _text(p)]
    return dict(title=title, journal=journal, year=year, doi=doi, licence=lic), "\n\n".join(x for x in parts if x)


class _Main(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "aside", "noscript", "svg", "form", "button"}
    def __init__(self): super().__init__(convert_charrefs=True); self.depth_skip = 0; self.in_main = False; self.out = []; self.title = ""; self._t = False; self.mdepth = 0
    def handle_starttag(self, tag, a):
        if tag == "title": self._t = True
        if tag == "main": self.in_main = True
        if tag in self.SKIP: self.depth_skip += 1
        if self.in_main and not self.depth_skip:
            if tag in ("h1", "h2", "h3", "h4"): self.out.append("\n\n" + "#" * int(tag[1]) + " ")
            elif tag in ("p", "li", "tr", "div", "br"): self.out.append("\n")
            if tag == "li": self.out.append("- ")
    def handle_endtag(self, tag):
        if tag == "title": self._t = False
        if tag in self.SKIP and self.depth_skip: self.depth_skip -= 1
        if tag == "main": self.in_main = False
    def handle_data(self, d):
        if self._t: self.title += d
        elif self.in_main and not self.depth_skip: self.out.append(d)


def parse_html(raw):
    p = _Main(); p.feed(raw); txt = re.sub(r"[ \t]+", " ", "".join(p.out)); txt = re.sub(r"\n\s*\n\s*\n+", "\n\n", txt).strip()
    return re.sub(r"\s*\|\s*.*$", "", html.unescape(p.title)).strip(), txt


def write(doc_id, meta, body, source, kind):
    head = ["---", f"id: {doc_id}", f"title: {json.dumps(meta['title'], ensure_ascii=False)}", f"source: {source}", f"kind: {kind}", f"licence: {json.dumps(meta.get('licence') or '')}",
            f"journal: {json.dumps(meta.get('journal') or '')}", f"year: {meta.get('year') or ''}", f"doi: {meta.get('doi') or ''}", f"retrieved: {dt.date.today().isoformat()}", "---", ""]
    (OUT / f"{doc_id}.md").write_text("\n".join(head) + f"# {meta['title']}\n\n" + body + "\n", encoding="utf-8")


def job_epmc(e):
    r = get(EPMC.format(id=e["id"]))
    if not r: return None, e["id"]
    try: meta, body = parse_jats(r.content)
    except ET.ParseError: return None, e["id"]
    raw_lic = (meta["licence"] or ""); lic = raw_lic.lower().replace("-", " ")
    plain_by = ("creativecommons" in lic or "creative commons" in lic) and "attribution" in lic or re.search(r"creativecommons\.org/licenses/by/", lic)
    if len(body) < 2000 or not plain_by or re.search(r"non ?commercial|no ?derivs|/nc|by nc|by nd", lic): return None, f"{e['id']} (no full text or licence not plain CC BY: {raw_lic[:80] or 'none'})"
    m = re.search(r"creativecommons\.org/licenses/by/(\d\.\d)(/igo)?", raw_lic.lower()) or re.search(r"\b(\d\.\d) international", lic); meta["licence"] = "CC BY " + (m.group(1) if m else "") + (" IGO" if m and len(m.groups()) > 1 and m.group(2) else "") if m else "CC BY (Creative Commons Attribution)"; meta["licence"] = meta["licence"].replace("  ", " ").strip()
    write(e["id"], meta, body, f"https://pmc.ncbi.nlm.nih.gov/articles/{e['id']}/", "paper"); return e["id"], meta["title"][:70]


def job_cdc(e):
    r = get(e["url"])
    if not r: return None, e["url"]
    title, txt = parse_html(r.text)
    if len(txt) < 1500: return None, e["url"] + " (too little text)"
    did = "cdc-" + re.sub(r"[^a-z0-9]+", "-", e["url"].split("/tb/")[1].replace(".html", "").lower()).strip("-")
    write(did, dict(title=title or e["topic"], licence="US Government work, public domain", journal="CDC", year=dt.date.today().year), txt, e["url"], "guideline"); return did, title[:60]


def job_who(e):
    r = get(e["url"])
    if not r: return None, e["id"]
    tmp = OUT / (e["id"] + ".pdf"); tmp.write_bytes(r.content)
    t = subprocess.run(["pdftotext", "-layout", "-nopgbrk", str(tmp), "-"], capture_output=True, text=True).stdout; tmp.unlink()
    t = re.sub(r"[ \t]+", " ", t); t = re.sub(r"\n{3,}", "\n\n", t).strip()
    write(e["id"], dict(title=e["topic"], licence=e["licence"], journal="World Health Organization", year=""), t, e["url"], "guideline"); return e["id"], f"{len(t)//1000}k chars"


def main():
    from concurrent.futures import ThreadPoolExecutor
    ap = argparse.ArgumentParser(); ap.add_argument("--who", action="store_true"); ap.add_argument("--only", choices=["europepmc", "cdc", "who"]); ap.add_argument("--refresh", action="store_true", help="download again even if the file exists"); ap.add_argument("--workers", type=int, default=6); a = ap.parse_args()
    src = json.loads((ROOT / "knowledge" / "sources.json").read_text(encoding="utf-8")); OUT.mkdir(parents=True, exist_ok=True); work = []
    if a.only in (None, "europepmc"): work += [(job_epmc, e, e["id"]) for e in src["europepmc"]]
    if a.only in (None, "cdc"): work += [(job_cdc, e, "cdc-" + re.sub(r"[^a-z0-9]+", "-", e["url"].split("/tb/")[1].replace(".html", "").lower()).strip("-")) for e in src["cdc"]]
    if a.who or a.only == "who":
        if subprocess.run(["pdftotext", "-v"], capture_output=True).returncode not in (0, 99): print("pdftotext (poppler) is needed for WHO PDFs"); sys.exit(1)
        work += [(job_who, e, e["id"]) for e in src["who"]]
    todo = [(f, e) for f, e, did in work if a.refresh or not (OUT / f"{did}.md").exists()]; print(f"{len(work) - len(todo)} already present, {len(todo)} to download", flush=True); ok = 0; failed = []
    with ThreadPoolExecutor(a.workers) as ex:
        for did, info in ex.map(lambda t: t[0](t[1]), todo):
            if did: ok += 1; print("ok", did, info, flush=True)
            else: failed.append(info)
    print(f"\n{ok} downloaded, {len(failed)} failed", flush=True); [print("  FAILED:", f) for f in failed]
    sys.exit(0 if (ok or not todo) else 1)


if __name__ == "__main__": main()
