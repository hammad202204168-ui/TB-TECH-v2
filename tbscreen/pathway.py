"""WHO-style next-step pathway, risk groups and X-ray cautions. Pure rules; nothing here changes a result level.
Sources: WHO TB screening recommendations (https://tbksp.who.int/en/node/2771; undernutrition https://tbksp.who.int/en/node/3180)."""


def build(level, hiv_pos, symptoms_any, crp, has_xray, child):
    """Ordered steps. The first step not yet done is 'next'. Laboratory confirmation (mwrd) is never marked done by this app."""
    if child: steps = [("sym", True), ("clin", False), ("mwrd", False)]
    elif hiv_pos: steps = [("w4ss", True), ("crp", crp is not None), ("cxr", bool(has_xray)), ("mwrd", False)]
    else: steps = [("sym", True), ("cxr", bool(has_xray)), ("mwrd", False)]
    out, nxt = [], False
    for k, done in steps:
        if done: st = "done"
        elif not nxt and not (level == "Lower" and not symptoms_any): st, nxt = "next", True
        else: st = "todo"
        out.append(dict(key=k, status=st))
    return out


def groups(age, tb_history, support):
    s = support or {}; g = []
    if s.get("hiv") == "pos": g.append("hiv")
    if s.get("diabetes"): g.append("diabetes")
    if s.get("contact"): g.append("contact")
    if s.get("smoker"): g.append("smoker")
    if tb_history == "past": g.append("prior_tb")
    if age is not None and age >= 65: g.append("older")
    if s.get("bmi") is not None and s["bmi"] < 18.5: g.append("undernutrition")
    return g


def x_cautions(age, tb_history, hiv):
    """Where chest X-ray software is known to be less reliable (more false positives after earlier TB; lower sensitivity in older adults and people with HIV)."""
    return [k for k, on in (("older", age is not None and age >= 65), ("prior_tb", tb_history == "past"), ("hiv", hiv == "pos")) if on]
