"""Report sharing: QR code, public verify link, WhatsApp message.
The link carries a random token (not the report number or the reference code). The public page shows only the report date, the result level and the report number; the PDF behind it is the full report."""
import io, os, html, urllib.parse
import segno
from .i18n import tr, APP_NAME


def public_base(request=None):
    b = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
    if b: return b
    return str(request.base_url).rstrip("/") if request is not None else "http://localhost:8000"


def verify_url(base, token): return f"{base}/v/{token}"


def qr_png(url, scale=6):
    b = io.BytesIO(); segno.make(url, error="m").save(b, kind="png", scale=scale, border=2, dark="#0B3C5D"); return b.getvalue()


def qr_svg(url):
    b = io.BytesIO(); segno.make(url, error="m").save(b, kind="svg", scale=6, border=2, dark="#0B3C5D", xmldecl=False, svgns=True); return b.getvalue().decode()


def whatsapp_text(level, report_no, url, lang="en"):
    out = []
    for L in (("en", "ur") if lang == "both" else (lang,)):
        out.append(f"{APP_NAME} — {tr(L, 'wa_head')}\n{tr(L, 'rep_no')}: {report_no}\n{tr(L, 'res_overall')}: {tr(L, 'band_' + level)}\n{tr(L, 'wa_open')}: {url}\n{tr(L, 'wa_foot')}")
    return "\n\n".join(out)


def sms_link(phone, text): return f"sms:+{phone}?body=" + urllib.parse.quote(text)


def whatsapp_link(phone, text): return f"https://wa.me/{phone}?text={urllib.parse.quote(text)}"


_CSS = """:root{--bg:#F4F8FB;--ink:#10243A;--mut:#5B6F84;--navy:#0B3C5D;--lo:#13795B;--mid:#B26A00;--hi:#B3261E}
@media(prefers-color-scheme:dark){:root{--bg:#0B1620;--ink:#E6EEF6;--mut:#9FB2C4;--navy:#7CC4F0}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,"Segoe UI",Roboto,sans-serif;display:grid;min-height:100vh;place-items:center;padding:18px}
.c{max-width:440px;width:100%;background:color-mix(in srgb,var(--bg) 40%,#fff);border:1px solid color-mix(in srgb,var(--navy) 22%,transparent);border-radius:16px;padding:26px}
h1{font-size:1.15rem;margin:0 0 4px;color:var(--navy)}.mut{color:var(--mut);font-size:.9rem}.r{font-size:1.7rem;font-weight:700;margin:14px 0 2px}
a.b{display:block;text-align:center;margin-top:18px;background:var(--navy);color:#fff;border-radius:10px;padding:12px;text-decoration:none;font-weight:600}code{font-size:.95rem}"""


def verify_page(level, report_no, date, pdf_url):
    col = {"Lower": "--lo", "Intermediate": "--mid", "Higher": "--hi"}[level]
    e = html.escape
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{e(APP_NAME)} · {e(report_no)}</title><style>{_CSS}</style></head><body><div class="c">
<h1>{e(APP_NAME)}</h1><div class="mut">Report <code>{e(report_no)}</code> · {e(date)}</div>
<div class="r" style="color:var({col})">{e(tr('en', 'band_' + level))}</div><div class="mut" dir="rtl" lang="ur">{e(tr('ur', 'band_' + level))}</div>
<p class="mut">{e(tr('en', 'wa_foot'))}</p><a class="b" href="{e(pdf_url)}">Download full report (PDF) · مکمل رپورٹ</a></div></body></html>"""
