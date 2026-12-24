"""Split a document into passages for retrieval: paragraphs are grouped under their heading up to about TARGET words, so a passage stays on one topic and can be quoted."""
import hashlib, json, re

TARGET, MAXW = 170, 260


def parse_front(text):
    """('---\\nkey: value\\n---\\nbody') -> (dict, body). A file without a header gives ({}, text)."""
    if not text.startswith("---\n"): return {}, text
    end = text.find("\n---\n", 4)
    if end < 0: return {}, text
    meta = {}
    for ln in text[4:end].splitlines():
        if ":" not in ln: continue
        k, v = ln.split(":", 1); v = v.strip()
        if v[:1] == '"':
            try: v = json.loads(v)
            except ValueError: v = v.strip('"')
        meta[k.strip()] = v
    return meta, text[end + 5:].lstrip("\n")


def sha(text): return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _words(s): return len(s.split())


def _split_long(par):
    """A paragraph over MAXW words is cut at sentence ends."""
    out, cur, n = [], [], 0
    sents = []
    for s in re.split(r"(?<=[.!?])\s+", par):                       # a "sentence" without any full stop (tables, lists) is cut by word count
        ws = s.split()
        sents += [s] if len(ws) <= MAXW else [" ".join(ws[i:i + TARGET]) for i in range(0, len(ws), TARGET)]
    for s in sents:
        w = _words(s)
        if cur and n + w > TARGET: out.append(" ".join(cur)); cur, n = [], 0
        cur.append(s); n += w
    if cur: out.append(" ".join(cur))
    return out


def chunk(body, title=""):
    """-> list of (section, text). Skips the first '# title' line, tiny fragments and navigation junk."""
    body = re.sub(r"(?m)^(#{1,6} .*)$", r"\n\1\n", body)            # a heading is always its own block, even without blank lines around it
    section, buf, n, out = "", [], 0, []
    def flush():
        nonlocal buf, n
        t = "\n\n".join(buf).strip()
        if _words(t) >= 25: out.append((section, t))
        buf, n = [], 0
    for blk in re.split(r"\n\s*\n", body):
        blk = blk.strip()
        if not blk: continue
        m = re.match(r"^(#{1,6})\s+(.*)$", blk)
        if m:
            if m.group(2).strip() == title.strip() and not out and not buf: continue
            flush(); section = m.group(2).strip()[:120]; continue
        if blk.startswith("# "): continue
        for part in (_split_long(blk) if _words(blk) > MAXW else [blk]):
            w = _words(part)
            if buf and n + w > TARGET: flush()
            buf.append(part); n += w
    flush()
    return out
