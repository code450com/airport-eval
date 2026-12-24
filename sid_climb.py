#!/usr/bin/env python3
"""SID climb gradients read from the FAA d-TPP departure (DP) charts (Steven 2026-12-24: "show the SID climb gradients on the obstacle chart").

Each SID chart has a TAKEOFF MINIMUMS box, for example (KLAX KYLOW ONE):
    Rwy 24L: Standard with minimum climb of 280' per NM to 628.
    Rwys 6L/R, 7L/R: NA-Operational.
The box can be on the first page or the CONT.1 page, and on many charts the page is drawn turned 90 degrees, so the
reader works in "reading" coordinates (the text's own direction), finds the TAKEOFF MINIMUMS heading and takes the
text lines under it until a gap, a number-only line (chart drawing) or the next heading.

read_pdf(path) -> (status, lines): status "ok" (box found), "none" (chart has text but no box), "img" (the chart's
words are drawn as shapes, so there is no text to read; the page says "couldn't read").
parse(lines) -> [[runways, kind, segments, text]]: kind s = standard, g = minimum climb (segments [[ft/NM, to MSL or fix, 1 if it's an ATC climb]]),
a = ATC climb, m = higher weather minimums only, n = NA (text = reason), ? = not understood (text shown as printed).
runways = ["24L", "6L", ...] or ["ALL"]. Called by build_data.py (add_sidclimb). Tested on 300 real charts of cycle 2613.
"""
import re

STOP = re.compile(r"(DEPARTURE ROUTE|LOST COMM|TOP ALTITUDE|TAKEOFF OBSTACLE|NOTES?:|DEPARTURE PROCEDURE|[A-Z ]+TRANSITION|TAKEOFF RUNWAY|TRANSITION)")


def _items(pg):
    """Words joined into runs per text line, as [text, x0, y0, x1, y1, dir] in the line's own reading frame."""
    W, H = pg.rect.width, pg.rect.height
    def tr(b, d):
        x0, y0, x1, y1 = b
        if d == (1, 0): return (x0, y0, x1, y1)
        if d == (0, -1): return (H - y1, x0, H - y0, x1)
        if d == (0, 1): return (y0, W - x1, y1, W - x0)
        return (W - x1, H - y1, W - x0, H - y0)
    tp = pg.get_textpage()
    DIR = {}
    for bi, b in enumerate(pg.get_text("dict", textpage=tp)["blocks"]):
        for li, l in enumerate(b.get("lines", [])):
            DIR[(b.get("number", bi), li)] = (round(l["dir"][0]), round(l["dir"][1]))
    L = {}
    for x0, y0, x1, y1, t, bn, ln, wn in pg.get_text("words", textpage=tp):
        if x0 > W - 21 or x1 < 21: continue  # the "SW-3, 24 DEC 2026 to 21 JAN 2027" margin stamps
        d = DIR.get((bn, ln), (1, 0))
        L.setdefault((bn, ln), []).append([t, *tr((x0, y0, x1, y1), d), d])
    out = []
    for ws in L.values():
        ws.sort(key=lambda w: w[1]); cur = None
        for w in ws:
            if cur and w[1] - cur[3] < 12:
                cur[0] += " " + w[0]; cur[3] = max(cur[3], w[3]); continue
            if cur: out.append(cur)
            cur = list(w)
        if cur: out.append(cur)
    return out


def _blocks(pg):
    I, res = _items(pg), []
    for h in I:
        if not re.match(r"TAKE-?OFF\b", h[0]): continue
        if "MINIMUMS" in h[0]: hr = h[3]
        else:
            m = [w for w in I if w[5] == h[5] and w[0].startswith("MINIMUMS") and abs(w[2] - h[2]) < 2 and -2 < w[1] - h[3] < 12]
            if not m: continue
            hr = m[0][3]
        hx, hy = h[1], h[4]
        J = sorted((w for w in I if w[5] == h[5] and hy - 1 <= w[2] <= hy + 260), key=lambda w: (w[2], w[1]))
        R = []
        for w in J:
            if R and w[2] - R[-1][0] < 1.6: R[-1][1].append(w)
            else: R.append([w[2], [w]])
        lines, last = [], hy
        tail = sorted((w for w in I if w[5] == h[5] and abs(w[2] - h[2]) < 2 and w[1] >= hr - 1 and w is not h), key=lambda w: w[1])
        t, px = [], hr
        for w in tail:
            if w[1] - px > 14: break
            t.append(w[0]); px = w[3]
        if t: lines.append(" ".join(t))
        for y, ws in R:
            if y < hy - 0.5: continue
            ws.sort(key=lambda w: w[1])
            cont = lines and not re.search(r"[.:]$", lines[-1])  # a sentence carries on: allow the hanging indent
            st = [w for w in ws if hx - 4 <= w[1] <= hx + (120 if cont else 45)]
            if not st: continue
            if y - last > 13: break
            s = st[0]; seq = [s]; px = s[3]
            for w in ws:
                if w[1] <= s[1]: continue
                if w[1] - px > 12: break
                seq.append(w); px = w[3]
            txt = re.sub(r"\s+", " ", " ".join(w[0] for w in seq)).strip()
            if not re.search(r"[A-Za-z]{2}", txt) or STOP.match(txt): break
            lines.append(txt); last = y
        if lines: res.append(lines)
    return res


def read_pdf(path):
    import pymupdf
    lines, text = [], 0
    with pymupdf.open(path) as d:
        for pg in d:
            text += len(re.sub(r"[A-Z]{2,4}-\d,?\s+\d{1,2} [A-Z]{3} \d{4}\s+to\s+\d{1,2} [A-Z]{3} \d{4}|\s", "", pg.get_text()))
            for b in _blocks(pg): lines += b
    if lines: return "ok", lines
    return ("none" if text > 150 else "img"), []


RW = r"\d{1,2}[LRC]?(?:/[LRC])*"
LAB = re.compile(r"(?:(?<=\s)|^)(All\s+(?:Rwys|Runways)|(?:Rwys?|Runways?|Waterways?)\s+" + RW + r"(?:\s*(?:,|and|&)\s*(?:Rwys?\s+)?" + RW + r")*)\s*(?:[:,]|-(?=\s*NA))", re.I)
SEG = re.compile(r"(\d{3,4})\s*(?:'|’|feet|ft)?\s*(?:/|per)\s*NM\s+to\s+(\d{3,5}|[A-Z]{5}\b)", re.I)


def _rwys(lab):
    if re.match(r"All", lab, re.I): return ["ALL"]
    if re.match(r"Waterway", lab, re.I): return None
    out = []
    for m in re.finditer(RW, lab):
        s = m.group(0); base = re.match(r"\d+", s).group(0).lstrip("0") or "0"
        out += [base + x for x in (re.findall(r"[LRC]", s) or [""])]
    return out


def parse(lines):
    t = re.sub(r"\s+", " ", " ".join(lines))
    t = re.sub(r"\bNOTE:.*$", "", t).strip()
    ms, R = list(LAB.finditer(t)), []
    for i, m in enumerate(ms):
        body = t[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(t)].strip()
        body = re.sub(r"(?<=\s)\d{1,2}(?=\s|$)", "", body)  # chart drawing numbers that fall inside the box
        body = re.sub(r"\s+", " ", body).strip()
        k = body.rfind(". ")
        if k > 0 and re.fullmatch(r"(?:\s*(?:\d+|[A-Z]{2,6}|\W))+", body[k + 1:]): body = body[:k]
        body = body.strip(" .")
        rw = _rwys(m.group(1))
        if rw is None: continue
        if re.search(r"\bNA\b", body):
            R.append([rw, "n", [], re.sub(r"^[-:\s]*NA\s*[-:]?\s*", "", body).strip(" .")]); continue
        alts = re.split(r",?\s+or\s+", body)
        std = [a for a in alts if re.match(r"(?:a\s+)?standard", a.strip(), re.I)]
        src = std[0] if std else body
        segs = [[int(m.group(1)), int(m.group(2)) if m.group(2).isdigit() else m.group(2).upper()] + ([1] if re.search(r"\bATC\b[^,;]{0,12}$", src[max(0, m.start() - 20):m.start()]) else [])
                for m in SEG.finditer(src)]
        if segs:
            R.append([rw, "a" if all(len(x) > 2 for x in segs) else "g", segs, body]); continue
        if re.fullmatch(r"(?:a\s+)?standard", body, re.I): R.append([rw, "s", [], ""]); continue
        if re.fullmatch(r"\d{3,4}-\d[\d/½¼¾]*", body): R.append([rw, "m", [], body]); continue
        R.append([rw, "?", [], body])
    if not R and t: R.append([["ALL"], "?", [], t[:400]])
    return R


if __name__ == "__main__":
    import sys, json
    for f in sys.argv[1:]:
        st, L = read_pdf(f)
        print(f, st, json.dumps(parse(L)))
