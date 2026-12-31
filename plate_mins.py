"""Read the minimums table from an FAA d-TPP approach plate (page 1).

Returns a list of rows: {"l": label, "v": [[cats, "DA/MDA-vis", "HAT (ceil-vis)"], ...]}
cats is a string like "A-D", "A-B", "C", or "" when the plate has no category header.
Anything uncertain is dropped rather than guessed.
"""
import re

FR = {("1", "2"): "½", ("1", "4"): "¼", ("3", "4"): "¾", ("1", "8"): "⅛", ("3", "8"): "⅜", ("5", "8"): "⅝", ("7", "8"): "⅞",
      ("1", "6"): "⅙", ("2", "4"): "½"}
LABELS = [("LNAV/VNAV", r"LNAV\s*/\s*VNAV|L\s*NAV/\s*V\s*NAV"), ("LPV", r"\bLPV\b"), ("LP", r"\bLP\b"), ("LNAV", r"\bLNAV\b"),
          ("RNP", r"\bRNP\b"), ("CIRCLING", r"CIRCLING"), ("SIDESTEP", r"SIDESTEP"),
          (None, r"\bS-[A-Z]+(?: [A-Z]+)*\s*\d{1,2}[LRC]?\b|\bS-[A-Z]+\b")]
VAL = re.compile(r"(\d{3,5}|NA)(?:\s*-\s*([0-9½¼¾⅛⅜⅝⅞]+|\d+ ?[½¼¾⅛⅜⅝⅞]))?")
PAR = re.compile(r"(\d{2,4})\s*\(\s*(\d{2,4})\s*-\s*([0-9]*\s*[½¼¾⅛⅜⅝⅞]?)\s*\)")


def _chars(pg):
    import pymupdf
    H = pg.rect.height
    ch = []
    for bl in pg.get_text("rawdict")["blocks"]:
        for ln in bl.get("lines", []):
            if abs(ln["dir"][1]) > 0.01 or ln["dir"][0] < 0:
                continue
            for sp in ln["spans"]:
                for c in sp["chars"]:
                    if not c["c"].strip():
                        continue
                    x0, y0, x1, y1 = c["bbox"]
                    top = c["origin"][1] - sp["size"] * 0.75
                    if 0.55 * H < top < 0.97 * H:
                        ch.append({"text": c["c"], "x0": x0, "x1": x1, "top": top, "size": round(sp["size"], 2)})
    return ch


def _pair_fracs(ch, P0):
    used = set()
    sm = [j for j, c in enumerate(ch) if c["text"].isdigit() and c["size"] < 0.95 * P0]
    for i in sm:
        c = ch[i]
        if i in used:
            continue
        for j in sm:
            d = ch[j]
            if j == i or j in used:
                continue
            if 0.8 < d["top"] - c["top"] < 4.2 and 0.3 < d["x0"] - c["x0"] < 4.8 and abs(d["size"] - c["size"]) < 0.05 and (c["text"], d["text"]) in FR:
                c["text"] = FR[(c["text"], d["text"])]
                c["x1"] = max(c["x1"], d["x1"])
                used.add(j); used.add(i)
                break
    return [c for j, c in enumerate(ch) if j not in used or ch[j]["text"] in FR.values()]


def _p0(ch):
    ps = [c["size"] for c in ch if c["text"] == "(" and any(d["text"].isdigit() and abs(d["top"] - c["top"]) < 3 and -0.5 < d["x0"] - c["x1"] < 5 for d in ch)]
    return max(set(ps), key=ps.count) if ps else None


def _rows(ch, tol=1.8):
    ch = sorted(ch, key=lambda c: (c["top"], c["x0"]))
    rows = []
    for c in ch:
        for r in rows:
            if abs(r["t"] - c["top"]) < tol:
                r["c"].append(c)
                break
        else:
            rows.append({"t": c["top"], "c": [c]})
    for r in rows:
        r["c"].sort(key=lambda c: c["x0"])
    return sorted(rows, key=lambda r: r["t"])


def _text(cs):
    s, px = "", None
    for c in cs:
        if px is not None and c["x0"] - px > 1.0:
            s += " "
        s += c["text"]
        px = c["x1"]
    return re.sub(r"\s+", " ", s).strip()


def _tmap(cs, sp=True):
    t, mp, px = "", [], None
    for c in sorted(cs, key=lambda c: c["x0"]):
        if sp and px is not None and c["x0"] - px > 1.0:
            t += " "; mp.append(c)
        t += c["text"]; mp.append(c); px = c["x1"]
    return t, mp


def _groups(cs, gap=7.0):
    out, cur, px = [], [], None
    for c in cs:
        if px is not None and c["x0"] - px > gap:
            out.append(cur)
            cur = []
        cur.append(c)
        px = c["x1"]
    if cur:
        out.append(cur)
    return out


def _sym_data(pg):
    """What the expanded-circling symbol (white C in a black box, FAA 2012 criteria) can look like on page 1:
    a white "C" glyph, and small filled dark squares. Unverified on real plates from this workspace; the daily job logs the count."""
    wc, sq = [], []
    try:
        for bl in pg.get_text("rawdict")["blocks"]:
            for ln in bl.get("lines", []):
                for sp in ln["spans"]:
                    col = sp.get("color", 0)
                    white = ((col >> 16) & 255) > 225 and ((col >> 8) & 255) > 225 and (col & 255) > 225
                    for c in sp["chars"]:
                        if c["c"] == "C" and white:
                            x0, y0, x1, y1 = c["bbox"]
                            wc.append((x0, y0, x1, y1))
        for d in pg.get_drawings():
            f = d.get("fill")
            if not f or max(f) > 0.25:
                continue
            r = d["rect"]
            if 4 <= r.width <= 14 and 4 <= r.height <= 14 and 0.7 <= r.width / r.height <= 1.4:
                sq.append((r.x0, r.y0, r.x1, r.y1))
    except Exception:
        pass
    return {"wc": wc, "sq": sq}


def _boxed_c(S, q, cat):
    """True when the symbol sits in the CIRCLING label cell (label column, the label's lines +-8 pt)."""
    if not S:
        return False
    y0, y1, xr = q["a"] - 8, q["b"] + 12, cat["lab_right"] + 6
    hit = lambda b: b[1] < y1 and b[3] > y0 and b[0] < xr
    if any(hit(b) for b in S["wc"]):
        return True
    return any(hit(b) for b in S["sq"])


def parse(path, known=None):
    import pymupdf
    with pymupdf.open(path) as doc:
        ch = _chars(doc[0])
        full = re.sub(r"\s+", " ", doc[0].get_text())
        doc_pg = _sym_data(doc[0])
    P0g = _p0(ch)
    if not P0g:
        return None
    ch = _pair_fracs(ch, P0g)
    rows = _rows(ch)
    # category header: the word CATEGORY, then standalone letters A, B, C, D (E) to its right on about the same line
    cat = None
    for r in rows:
        tx, mp = _tmap(r["c"], sp=False)
        k = tx.find("CATEGORY")
        if k < 0:
            continue
        cw0, cw1 = mp[k], mp[k + 7]
        near = sorted([c for c in ch if abs(c["top"] - cw0["top"]) < 4 and c["x0"] > cw1["x1"] + 3], key=lambda c: c["x0"])
        heads = [c for c in near if c["text"] in "ABCDE" and not any(o is not c and o["text"].isalnum() and abs(o["top"] - c["top"]) < 2 and (abs(o["x0"] - c["x1"]) < 2 or abs(c["x0"] - o["x1"]) < 2) for o in near)]
        seq, h2 = "ABCDE", []
        for h in heads:
            if (not h2 and h["text"] == "A") or (h2 and seq.index(h["text"]) == seq.index(h2[-1]["text"]) + 1):
                h2.append(h)
        if 3 <= len(h2) <= 5:
            cat = {"top": max(cw0["top"], max(h["top"] for h in h2)), "cols": [((h["x0"] + h["x1"]) / 2, h["text"]) for h in h2],
                   "lab_right": h2[0]["x0"] - 18, "lx": cw0["x0"]}
            break
    if not cat:
        return None
    colx = [x for x, _ in cat["cols"]]
    names = [n for _, n in cat["cols"]]
    out = []
    below = [c for c in ch if c["top"] > cat["top"] + 3]
    tab = [c for c in below if c["x0"] >= cat["lab_right"]]
    # a wide Category A value (e.g. "2362 (2400-1¾)") starts left of lab_right: take back digits that touch a table character (self-check 2026-12-31: ASE, SUN, TEX lost the leading 2)
    for _ in range(2):
        tb = [c for c in below if cat["lab_right"] - 14 <= c["x0"] < cat["lab_right"] and c["text"].isdigit() and c not in tab
              and any(abs(d["top"] - c["top"]) < 1 and -0.3 <= d["x0"] - c["x1"] < 1.2 and abs(d["size"] - c["size"]) < 0.05 for d in tab)]
        if not tb: break
        tab += tb
    ps = [round(c["size"], 2) for c in tab if c["text"] == "(" and any(d["text"].isdigit() and abs(d["top"] - c["top"]) < 3 and -0.5 < d["x0"] - c["x1"] < 5 for d in tab)]
    if not ps:
        return None
    P0 = max(set(ps), key=ps.count)
    FRS = "½¼¾⅛⅜⅝⅞⅙"
    isbig = lambda c: (c["size"] >= 0.8 * P0) if c["text"] in FRS else (P0 + 0.5 <= c["size"] < P0 * 1.6)
    big = [c for c in tab if isbig(c) and (c["text"].isdigit() or c["text"] in FRS + "-/NA")]
    small = [c for c in tab if not isbig(c) and c["size"] <= P0 + 0.1]
    # label blocks in the table's left column
    lx = cat["lx"] - 9
    lrows = _rows([c for c in below if lx <= c["x0"] and c["x1"] < cat["lab_right"] + 4], tol=1.0)
    blocks = []
    for rr in lrows:
        if blocks and rr["t"] - blocks[-1]["b"] < 5.5:
            blocks[-1]["t"] += " " + _text(rr["c"]); blocks[-1]["b"] = rr["t"]
        else:
            blocks.append({"t": _text(rr["c"]), "a": rr["t"], "b": rr["t"]})
    lab = []
    for q in blocks:
        q["m"] = (q["a"] + q["b"]) / 2
        lt = q["t"]
        label = None
        if re.search(r"VNAV", lt.replace(" ", "")):
            label = "LNAV/VNAV DA"
        else:
            for nm, rx in LABELS:
                mm = re.search(rx, lt)
                if mm:
                    label = nm or re.sub(r"\s+", " ", mm.group(0))
                    if nm == "RNP":
                        rn = re.search(r"RNP\s*(\d?\.\d{1,2})", lt)
                        label = f"RNP {rn.group(1)} DA" if rn else "RNP DA"
                    elif nm == "LPV" or (nm == "LP" and " DA" in f" {lt}"):
                        label += " DA"
                    elif nm in ("LNAV", "LP"):
                        label += " MDA"
                    break
        if label:
            q["l"] = label
            lab.append(q)
        elif lab and re.search(r"[A-Z]{3}", lt):
            break  # table ended (a block with no word, e.g. a stray "0" from the FAF-to-MAP time table, is skipped: HPN lost its CIRCLING row, 2026-12-31)
    if not lab:
        return None
    # all HAT matches and all DA/MDA matches below the header
    hats, das = [], []
    for r in _rows(small):
        tx, mp = _tmap(r["c"])
        for p in re.finditer(r"(\d{2,4})\s*\(\s*(\d{2,4})\s*-\s*(\d?\s*[½¼¾⅛⅜⅝⅞]?|\d)\s*\)|\bNA\b", tx):
            c0, c1 = mp[p.start()], mp[p.end() - 1]
            hats.append({"t": r["t"], "x0": c0["x0"], "x1": c1["x1"], "h": "NA" if p.group(0) == "NA" else f"{p.group(1)} ({p.group(2)}-{p.group(3).replace(' ', '')})",
                         "hat": None if p.group(0) == "NA" else int(p.group(1)), "ceil": None if p.group(0) == "NA" else int(p.group(2)), "vis": None if p.group(0) == "NA" else p.group(3).replace(" ", "")})
    for r in _rows(big, tol=3.0):
        tx, mp = _tmap(r["c"])
        for m in re.finditer(r"(\d{3,5})(?:([½¼¾⅛⅜⅝⅞])?\s?-\s?(\d?\s?[½¼¾⅛⅜⅝⅞]?)|/(\d{2}))(?=\s|$)|\bNA\b", tx):
            c0, c1 = mp[m.start()], mp[m.end() - 1]
            if m.group(0) == "NA":
                v, n, vis = "NA", None, None
            elif m.group(4):
                v, n, vis = f"{m.group(1)}/{m.group(4)}", int(m.group(1)), "RVR" + m.group(4)
            else:
                vis = ((m.group(3) or "") + (m.group(2) or "")).replace(" ", "")
                if not vis:
                    continue
                v, n = f"{m.group(1)}-{vis}", int(m.group(1))
            das.append({"t": r["t"], "x0": c0["x0"], "x1": c1["x1"], "m": v, "n": n, "vis": vis})
    out = []
    bottom = lab[-1]["m"] + 16
    for i, q in enumerate(lab):
        y0 = (lab[i - 1]["m"] + q["m"]) / 2 if i else cat["top"] + 2
        y1 = (q["m"] + lab[i + 1]["m"]) / 2 if i + 1 < len(lab) else bottom
        H = sorted([h for h in hats if y0 <= h["t"] < y1], key=lambda h: h["x0"])
        Dd = [d for d in das if y0 - 4 <= d["t"] < y1]
        if not H:
            continue
        used, vals = set(), []
        for h in H:
            hx = (h["x0"] + h["x1"]) / 2
            best = None
            for j, d in enumerate(Dd):
                if j in used:
                    continue
                dy = h["t"] - d["t"]
                if not (-3 <= dy <= 13):
                    continue
                dx = abs((d["x0"] + d["x1"]) / 2 - hx) if dy > 4 else (h["x0"] - d["x1"] if h["x0"] >= d["x1"] - 2 else 999)
                if dx > 45:
                    continue
                if best is None or dx < best[0]:
                    best = (dx, j)
            d = Dd[best[1]] if best else None
            if best:
                used.add(best[1])
            x0 = min(h["x0"], d["x0"]) if d else h["x0"]
            x1 = max(h["x1"], d["x1"]) if d else h["x1"]
            vals.append({"x": (x0 + x1) / 2, "h": h, "d": d})
        n, k2 = len(colx), len(vals)
        if k2 > n:
            continue
        best = None

        def splits(start, left):
            if left == 1:
                yield [(start, n - 1)]
                return
            for e in range(start, n - left + 1):
                for rest in splits(e + 1, left - 1):
                    yield [(start, e)] + rest
        for sp in splits(0, k2):
            err = sum(abs(v["x"] - (colx[a] + colx[b]) / 2) for v, (a, b) in zip(vals, sp))
            if best is None or err < best[0]:
                best = (err, sp)
        row = []
        for v, (a, b) in zip(vals, best[1]):
            row.append({"c": names[a] if a == b else f"{names[a]}-{names[b]}", "m": v["d"]["m"] if v["d"] else "", "h": v["h"]["h"],
                        "n": v["d"]["n"] if v["d"] else None, "hat": v["h"]["hat"], "ceil": v["h"]["ceil"], "dv": v["d"]["vis"] if v["d"] else None, "hv": v["h"]["vis"], "_ab": (a, b), "_x": v["x"]})
        o = {"l": q["l"], "v": row}
        if q["l"] == "CIRCLING" and _boxed_c(doc_pg, q, cat):
            o["x"] = 1
        out.append(o)
    # consistency checks: DA/MDA - HAT must equal TDZE, threshold or airport elevation; ceiling and visibility must agree
    elevs = set(known or ())
    for m in re.finditer(r"TDZE\s*(-?\d{1,5})\b", full):
        elevs.add(int(m.group(1)))
    # RVR (hundreds of ft) -> the visibilities the plate may print in the parentheses. Exact tokens only: "1" in "1¼" passed before (MIA S-LOC 8R, 2026-12-31)
    RV = {"16": ["¼"], "18": ["½", "⅜"], "20": ["⅜", "½"], "24": ["½"], "30": ["⅝"], "32": ["⅝"], "35": ["⅝", "¾"], "40": ["¾"], "45": ["⅞"], "50": ["1"], "55": ["1", "1⅛"], "60": ["1¼"]}
    VIS = {"¼", "⅜", "½", "⅝", "¾", "⅞", "1", "1⅛", "1¼", "1⅜", "1½", "1⅝", "1¾", "1⅞", "2", "2¼", "2½", "2¾", "3", "3½", "4", "5", "6", "7"}
    mil = "E" in names
    labs = [x["l"] for x in out]
    edges = [(colx[i] + colx[i + 1]) / 2 for i in range(len(colx) - 1)]
    lo_e = lambda a: edges[a - 1] if a > 0 else -1e9
    hi_e = lambda b: edges[b] if b < len(edges) else 1e9
    for x in out:
        dupl = labs.count(x["l"]) > 1
        for v in x["v"]:
            a, b = v.pop("_ab")
            inside = lo_e(a) - 4 <= v.pop("_x") <= hi_e(b) + 4
            ok = v["n"] is not None and v["hat"] is not None and bool(elevs)
            if ok:
                ok = any(abs(v["n"] - v["hat"] - e) <= 1 for e in elevs)
            if ok:
                ok = v["ceil"] % 100 == 0 and abs(v["ceil"] - v["hat"]) < 100
            if ok and v["dv"]:
                ok = v["hv"] in RV.get(v["dv"][3:], []) if v["dv"].startswith("RVR") else v["dv"] == v["hv"]
            if ok:  # plausibility: a known visibility, HAT/HAA 200 ft or more (CAT I and better plates are separate), DA/MDA above the field
                ok = v["hv"] in VIS and v["hat"] >= 200 and v["hat"] < 6000
            v["ok"] = bool(ok and inside and not dupl and not mil)
        # categories go A to E: a faster category never has a lower DA/MDA or a lower visibility than a slower one in the same row
        vrank = lambda t: (int(re.match(r"\d*", t).group(0) or 0) + {"": 0, "¼": .25, "⅜": .375, "½": .5, "⅝": .625, "¾": .75, "⅞": .875, "⅛": .125}.get(re.sub(r"^\d+", "", t), 0)) if t else None
        real = [v for v in x["v"] if v["n"] is not None]
        for p_, q_ in zip(real, real[1:]):
            if q_["n"] < p_["n"] or (vrank(q_["hv"] or "") or 0) < (vrank(p_["hv"] or "") or 0):
                p_["ok"] = q_["ok"] = False
        if not mil and not dupl:
            for v in x["v"]:
                if v["h"] == "NA" and any(w["ok"] for w in x["v"] if w is not v):
                    v["ok"] = True
    return out or None


if __name__ == "__main__":
    import sys, json
    for f in sys.argv[1:]:
        print(f, json.dumps(parse(f), ensure_ascii=False))
