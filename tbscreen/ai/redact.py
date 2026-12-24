"""Remove obvious personal identifiers from text before it is sent to an outside language model. Names cannot be found reliably by patterns, so the page also tells staff not to type them."""
import re

PATTERNS = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("cnic", re.compile(r"\b\d{5}-?\d{7}-?\d\b")),                                        # Pakistani national ID
    ("phone", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?)\d{3,4}[\s-]?\d{3,4}(?!\w)")),
    ("url", re.compile(r"https?://\S+")),
]


def redact(text):
    """-> (clean_text, number_of_replacements). Numbers like ages, CRP values or '2 weeks' are kept: phones need 9+ digits."""
    n = 0
    for name, rx in PATTERNS:
        def sub(m, name=name):
            nonlocal n
            digits = re.sub(r"\D", "", m.group(0))
            if name == "phone" and len(digits) < 9: return m.group(0)
            n += 1; return f"[{name} removed]"
        text = rx.sub(sub, text)
    return text, n
