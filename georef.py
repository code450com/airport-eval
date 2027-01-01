#!/usr/bin/env python3
"""Georeference FAA d-TPP airport diagrams and approach plate plan views, for the "you are here" dot (Steven picked T2 + A2, 2026-12-15).

Runs in the daily GitHub Action after build_data.py. Reads data.js (runway ends, diagram PDFs, d-TPP cycle), checks.js (plate lists),
procs.js (CIFP fix positions) and mins_cache.json (plate amendment keys). Writes geo/<LID>.json (one small file per airport, loaded only
when a chart is opened) and geo_cache.json (so unchanged charts are not downloaded again). Both are owned by the Action.

Diagrams: the runway shapes drawn on the PDF are matched to the NASR runway ends (similarity fit, north-up in any of the four page
orientations), then the latitude/longitude grid lines printed on the diagram are found and used for the final fit. A diagram gets a fit only
when every matched runway end lands within DG_TOL_FT of its NASR position; otherwise no dot is shown on it.

Plates: fix names printed in the plan view are matched to CIFP fix positions and their chart symbols, and a north-up similarity is fitted
(RANSAC). A plate gets a fit only when at least 3 fixes agree within PL_TOL_NM. The dot is limited to the plan view, inside the area the fixes
cover, and never in a NOT TO SCALE inset, the profile or the minimums.

geo/<LID>.json: {"wn": [taxiway names on the FAA diagram], "d": {"pdf": "05715AD.PDF", "t": T, "w": [[name, lat, lon], ...], "s": [[spot label, lat, lon, leader 0/1], ...]}, "p": {"05715R35R.PDF": {"t": T, "b": [u0, v0, u1, v1], "x": [[u0, v0, u1, v1], ...],
"f": [[ident, lat, lon], ...]}}}
T = [lat0, lon0, a, b, c, d, e, f]: page fraction u = c + a*(lon-lon0) + b*(lat-lat0), v = f + d*(lon-lon0) + e*(lat-lat0)
(u, v from the top-left corner of the page as PDF.js draws it, 0..1).
"""
import cmath, concurrent.futures, json, math, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (G500 pavement tool data builder)"}
GV = "4"                 # bump to refit everything
DG_TOL_FT = 100          # diagram: every matched runway end within this of NASR
DG_SIM_TOL_FT = 60       # diagram without a usable grid: runway-only fit, at least 2 runways
PL_TOL_NM = 0.2          # plate: inlier fixes within this
PL_ROT = 10              # plate plan views are drawn on a regional projection: north can be a few degrees off straight up
BUDGET_S = float(os.environ.get("GEO_BUDGET_S", 50 * 60))  # stop starting new downloads after this; the rest are done on the next run
FT_DEG = 60 * 6076.12

def load_js(name):
    t = open(os.path.join(HERE, name), encoding="utf-8").read()
    return json.loads(t[t.index("=") + 1:t.rstrip().rindex(";")])

def get(url):
    for k in range(3):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read()
        except Exception:
            if k == 2: raise
            time.sleep(2 * (k + 1))

# ---------- shared PDF helpers ----------
def _pts(d):
    P = []
    for it in d["items"]:
        if it[0] == "l": P += [it[1], it[2]]
        elif it[0] == "re": r = it[1]; P += [r.tl, r.tr, r.br, r.bl]
        elif it[0] == "qu": q = it[1]; P += [q.ul, q.ur, q.lr, q.ll]
        elif it[0] == "c": P += [it[1], it[4]]
    return [(q.x, q.y) for q in P]

def _dark(z): return z is not None and len(z) >= 3 and max(z[:3]) < 0.25

def _axis_lines(D, W, H):
    """Total length of axis-parallel line work at each x (vertical) and y (horizontal), plus the segments."""
    hz, vt, segs = {}, {}, []
    for d in D:
        if not _dark(d.get("color")) and not _dark(d.get("fill")): continue
        for it in d["items"]:
            if it[0] != "l": continue
            a, b = it[1], it[2]
            if abs(a.y - b.y) < 0.08 and abs(a.x - b.x) > 1:
                k = round(a.y * 4) / 4; hz[k] = hz.get(k, 0) + abs(a.x - b.x); segs.append(("h", a.y, min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) < 0.08 and abs(a.y - b.y) > 1:
                k = round(a.x * 4) / 4; vt[k] = vt.get(k, 0) + abs(a.y - b.y); segs.append(("v", a.x, min(a.y, b.y), max(a.y, b.y)))
    def merge(m):  # neighbours 0.25 apart are one line
        out = []
        for k in sorted(m):
            if out and k - out[-1][0] <= 0.3: out[-1] = ((out[-1][0] * out[-1][1] + k * m[k]) / (out[-1][1] + m[k]), out[-1][1] + m[k])
            else: out.append((k, m[k]))
        return out
    return merge(hz), merge(vt), segs

def _lsq_sim(M):
    """Complex similarity q = a*w + b, least squares over pairs (w, q)."""
    n = len(M); mw = sum(w for w, q in M) / n; mq = sum(q for w, q in M) / n
    den = sum(abs(w - mw) ** 2 for w, q in M)
    if den <= 0: return None
    a = sum((q - mq) * (w - mw).conjugate() for w, q in M) / den
    return a, mq - a * mw

def _T(lat0, lon0, W, H, fu, fv):
    """Pack an affine page map. fu/fv: (k_lon_ft, k_lat_ft, c) on local feet E/N -> page points."""
    kx = math.cos(math.radians(lat0)) * FT_DEG
    return [round(lat0, 6), round(lon0, 6), round(fu[0] * kx / W, 4), round(fu[1] * FT_DEG / W, 4), round(fu[2] / W, 6),
            round(fv[0] * kx / H, 4), round(fv[1] * FT_DEG / H, 4), round(fv[2] / H, 6)]

# ---------- airport diagrams ----------
def _rw_shapes(D, minlen=12):
    out = []
    for d in D:
        f, c, w = d.get("fill"), d.get("color"), d.get("width") or 0
        if not (_dark(f) or (_dark(c) and w > 2.5)): continue
        P = _pts(d)
        if len(P) < 2: continue
        mx = sum(x for x, y in P) / len(P); my = sum(y for x, y in P) / len(P)
        sxx = sum((x - mx) ** 2 for x, y in P); syy = sum((y - my) ** 2 for x, y in P); sxy = sum((x - mx) * (y - my) for x, y in P)
        th = 0.5 * math.atan2(2 * sxy, sxx - syy); ux, uy = math.cos(th), math.sin(th)
        a = [(x - mx) * ux + (y - my) * uy for x, y in P]; b = [-(x - mx) * uy + (y - my) * ux for x, y in P]
        L, Wd = max(a) - min(a), max(b) - min(b)
        if L > minlen and Wd < L / 4:
            out.append((complex(mx + ux * min(a), -(my + uy * min(a))), complex(mx + ux * max(a), -(my + uy * max(a)))))
    return out

def fit_diagram0(path, rw):
    import pymupdf
    with pymupdf.open(path) as doc:
        pg = doc[0]
        if pg.rotation: return None, "rotated page"
        W, H = pg.rect.width, pg.rect.height
        D = pg.get_drawings()
    S = _rw_shapes(D)
    ends = [(e[1], e[2]) for r in rw for e in (r[14] if len(r) > 14 and r[14] else []) if len(e) > 2 and e[1] is not None and e[2] is not None]
    if len(ends) < 2 or not S: return None, "no runways"
    lat0 = sum(e[0] for e in ends) / len(ends); lon0 = sum(e[1] for e in ends) / len(ends)
    kx = math.cos(math.radians(lat0)) * FT_DEG
    Wf = lambda la, lo: complex((lo - lon0) * kx, (la - lat0) * FT_DEG)
    R = []
    for r in rw:
        E = [e for e in (r[14] if len(r) > 14 and r[14] else []) if len(e) > 2 and e[1] is not None and e[2] is not None]
        if len(E) == 2: R.append((Wf(E[0][1], E[0][2]), Wf(E[1][1], E[1][2])))
    R.sort(key=lambda t: -abs(t[1] - t[0]))
    if not R: return None, "no runways"
    best, best_a = None, 0  # most runway ends matched, then the largest scale (runways are the biggest dark strips)
    for r0 in R[:2]:
        if abs(r0[1] - r0[0]) < 500: continue
        for s in S:
            for p0, p1 in ((s[0], s[1]), (s[1], s[0])):
                a = (p1 - p0) / (r0[1] - r0[0]); b = p0 - a * r0[0]
                ang = math.degrees(math.atan2(a.imag, a.real))
                if min(abs(ang - k) for k in (-180, -90, 0, 90, 180)) > 4: continue
                tol = abs(a) * 250; M = []
                for w0, w1 in R:
                    q0, q1 = a * w0 + b, a * w1 + b; bs = None
                    for t in S:
                        for c0, c1 in ((t[0], t[1]), (t[1], t[0])):
                            dd = abs(c0 - q0) + abs(c1 - q1)
                            if bs is None or dd < bs[0]: bs = (dd, c0, c1)
                    if bs and bs[0] < tol * 2: M += [(w0, bs[1]), (w1, bs[2])]
                if len(M) >= 2 and (not best or (len(M), abs(a)) > (len(best), best_a)): best, best_a = M, abs(a)
    if not best: return None, "runways not found"
    a, b = _lsq_sim(best)
    rot = round(math.degrees(math.atan2(a.imag, a.real)) / 90) % 4  # 0: north up, 1: north left, 2: north down, 3: north right
    res_sim = max(abs(a * w + b - q) / abs(a) for w, q in best)
    # grid lines: page x/y lines where longitude or latitude is a whole (or half) minute
    hz, vt, _ = _axis_lines(D, W, H)
    inv = lambda q: (q - b) / a
    def snap(v):  # v in degrees -> nearest half minute if close
        m = v * 60; s = round(m * 2) / 2
        return s / 60 if abs(m - s) < 0.03 else None
    LAT, LON = [], []  # (page coordinate, degrees, axis)
    for y, L in hz:
        if L < 0.25 * W: continue
        w = inv(complex(W / 2, -y))
        if rot in (0, 2): v = snap(lat0 + w.imag / FT_DEG); (LAT.append((y, v)) if v is not None else None)
        else: v = snap(lon0 + w.real / kx); (LON.append((y, v)) if v is not None else None)
    for x, L in vt:
        if L < 0.25 * H: continue
        w = inv(complex(x, -H / 2))
        if rot in (0, 2): v = snap(lon0 + w.real / kx); (LON.append((x, v)) if v is not None else None)
        else: v = snap(lat0 + w.imag / FT_DEG); (LAT.append((x, v)) if v is not None else None)
    def lin(P):  # page coordinate = k * degrees + c, least squares
        if len(P) < 2 or len({round(v * 3600) for _, v in P}) < 2: return None
        n = len(P); mx = sum(v for _, v in P) / n; my = sum(c for c, _ in P) / n
        k = sum((v - mx) * (c - my) for c, v in P) / sum((v - mx) ** 2 for _, v in P)
        if max(abs(k * v + my - k * mx - c) for c, v in P) > 1.0: return None
        return k, my - k * mx
    gl, go = lin(LAT), lin(LON)
    # one grid line on an axis: the chart is conformal, so that axis takes the other axis's scale (direction from the runway fit)
    dlat = -a.real * FT_DEG if rot in (0, 2) else -a.imag * FT_DEG
    dlon = a.real * kx if rot in (0, 2) else -a.imag * kx
    if gl and not go and len({v for _, v in LON}) == 1:
        k = math.copysign(abs(gl[0]) / FT_DEG * kx, dlon); go = (k, LON[0][0] - k * LON[0][1])
    elif go and not gl and len({v for _, v in LAT}) == 1:
        k = math.copysign(abs(go[0]) / kx * FT_DEG, dlat); gl = (k, LAT[0][0] - k * LAT[0][1])
    if gl and go and (gl[0] * dlat < 0 or go[0] * dlon < 0): gl = go = None  # grid runs the wrong way: not a grid
    if gl and go:
        # grid scale must agree with the runway scale within 3%
        s_rw = abs(a)
        if abs(abs(gl[0]) / FT_DEG - s_rw) / s_rw < 0.03 and abs(abs(go[0]) / kx - s_rw) / s_rw < 0.03:
            def page(w):
                la, lo = lat0 + w.imag / FT_DEG, lon0 + w.real / kx
                pl, po = gl[0] * la + gl[1], go[0] * lo + go[1]
                return complex(po, -pl) if rot in (0, 2) else complex(pl, -po)
            res = max(abs(page(w) - q) / abs(a) for w, q in best)
            if res <= DG_TOL_FT:
                # u, v as functions of local feet (E, N)
                if rot in (0, 2): fu = (go[0] / kx, 0, go[0] * lon0 + go[1]); fv = (0, gl[0] / FT_DEG, gl[0] * lat0 + gl[1])
                else: fu = (0, gl[0] / FT_DEG, gl[0] * lat0 + gl[1]); fv = (go[0] / kx, 0, go[0] * lon0 + go[1])
                return {"t": _T(lat0, lon0, W, H, fu, fv), "r": rot, "e": round(res), "n": len(best) // 2, "g": 1}, None
            fail = f"grid fit {res:.0f} ft off"
        else: fail = "grid scale mismatch"
    else: fail = "no grid"
    if len(best) >= 4 and res_sim <= DG_SIM_TOL_FT:
        # page x = Re(a w + b), page y = -Im(a w + b); w = E + iN
        fu = (a.real, -a.imag, b.real); fv = (-a.imag, -a.real, -b.imag)
        return {"t": _T(lat0, lon0, W, H, fu, fv), "r": rot, "e": round(res_sim), "n": len(best) // 2}, None
    return None, f"{fail}; runway fit {res_sim:.0f} ft"

# ---------- letters drawn as shapes (Steven 2027-01-01: "read taxiway letters on the FAA diagrams that print them as shapes") ----------
# About one diagram in four (RIC, BHM, ATL, DTW, PHL...) carries no text: every letter is a small filled outline. The charting software writes
# a given letter with the same outline points in the same order every time, at any size and angle, so a shape is a letter when its points line
# up one for one with a stored outline (diagram_letters.json: [letter, [drawing steps per sub-path], [points per sub-path], [x, y, ...]] upright, centred, unit size).
# The fit also gives the letter's exact angle, so M and W, N and Z, 6 and 9 cannot be confused. Letters are then chained into words and lines.
GL_FILE = "diagram_letters.json"
_GL = {}
_GL_REL = dict.fromkeys("acemnorsuvwxz", 0.66); _GL_REL.update(dict.fromkeys("bdfhklt", 1.03)); _GL_REL.update(dict.fromkeys("gpqy", 0.95)); _GL_REL.update(dict.fromkeys("()[]", 1.28))
def _gl_tpl():
    if not _GL:
        for ch, ops, lens, flat in json.load(open(os.path.join(HERE, GL_FILE))):
            P = [complex(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]
            # only the points on the outline count for the letter's box (curve control points can stick out)
            on = []; k = 0
            for op, n in zip(ops, lens):
                seq = P[k:k + n]; k += n; j = 0; on.append(seq[0])
                for o in op:
                    a = seq[j]; j += 1 if o == "l" else 3; b = seq[j % n]
                    if o == "c":
                        c1, c2 = seq[j - 2], seq[j - 1]
                        on += [(1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * c1 + 3 * t * t * (1 - t) * c2 + t ** 3 * b for t in (0.2, 0.4, 0.6, 0.8)]
                    on.append(b)
            xs = [p.real for p in on]; ys = [p.imag for p in on]
            _GL.setdefault((tuple(ops), tuple(lens)), []).append((ch, P, sum(abs(p) ** 2 for p in P), (min(xs), min(ys), max(xs), max(ys))))
    return _GL

def _gl_paths(D):
    """Small dark filled shapes: (op string per sub-path, points per sub-path, rect)."""
    for d in D:
        f = d.get("fill")
        if d["type"] != "f" or f is None or max(f[:3]) > 0.25: continue
        r = d["rect"]; m = max(r.width, r.height)
        if m > 16 or m < 0.3: continue
        subs, ops, cur = [], [], None
        for it in d["items"]:
            if it[0] == "l": a = it[1]; add = [it[2]]
            elif it[0] == "c": a = it[1]; add = [it[2], it[3], it[4]]
            elif it[0] == "re": q = it[1]; a = q.tl; add = [q.tr, q.br, q.bl, q.tl]
            elif it[0] == "qu": q = it[1]; a = q.ul; add = [q.ur, q.lr, q.ll, q.ul]
            else: subs = None; break
            if cur is None or abs(cur[-1] - complex(a.x, a.y)) > 1e-3:
                cur = [complex(a.x, a.y)]; subs.append(cur); ops.append("")
            cur.extend(complex(p.x, p.y) for p in add); ops[-1] += "c" if it[0] == "c" else "l" * len(add)
        if not subs: continue
        for s in subs:
            if len(s) > 1 and abs(s[0] - s[-1]) < 1e-3: s.pop()
        yield tuple(ops), subs, r

def shape_glyphs(D, tpl):
    """Letters, bars and dots among the drawings. A letter is a shape whose outline points line up, one for one, with a stored letter outline
    after turning and scaling (the charting software writes each letter the same way every time), so the fit also gives the exact angle."""
    G, bars, dots = [], [], []
    for ops, subs, r in _gl_paths(D):
        P = [p for s in subs for p in s]; n = len(P); m = max(r.width, r.height)
        if m < 2.1 and n >= 4 and min(r.width, r.height) > 0.3 and m < 2.4 * min(r.width, r.height) and not (n == 4 and m > 2 * min(r.width, r.height)):  # full stop or comma
            dots.append(complex((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)); continue
        if n == 4 and len(subs) == 1:
            e1, e2 = P[1] - P[0], P[2] - P[1]
            if abs((P[2] - P[3]) - e1) < 0.15 and abs(e1) > 0 and abs(e2) > 0:  # parallelogram
                lg, sh = (e1, e2) if abs(e1) >= abs(e2) else (e2, e1)
                th = abs((sh * lg.conjugate()).imag) / abs(lg)
                if abs(lg) >= 2.2 * th: bars.append({"c": sum(P) / 4, "ax": lg / abs(lg), "len": abs(lg), "th": th, "sk": sh / abs(sh), "r": r})
            continue
        if n < 6 or m < 2.5: continue
        c0 = sum(P) / n; s = math.sqrt(sum(abs(p - c0) ** 2 for p in P) / n)
        if not s: continue
        Q = [(p - c0) / s for p in P]; best = None
        for ch, T, tt, bb in tpl.get((ops, tuple(len(q) for q in subs)), ()):
            a = sum(q * t.conjugate() for t, q in zip(T, Q)) / tt
            if not 0.93 < abs(a) < 1.07: continue
            res = math.sqrt(sum(abs(a * t - q) ** 2 for t, q in zip(T, Q)) / n)
            if res < 0.06 and (best is None or res < best[0]): best = (res, ch, a, bb)
        if not best: continue
        _, ch, a, bb = best; u = a / abs(a); k = s * abs(a)
        ctr = c0 + u * k * complex((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        G.append({"ch": ch, "c": ctr, "u": u, "w": k * (bb[2] - bb[0]), "h": k * (bb[3] - bb[1]), "r": r})
    return G, bars, dots

def shape_text(pg):
    """Read the text of a page whose letters are drawn as shapes. Returns (words, lines):
    words [(x0, y0, x1, y1, text, line number, 0, word number)], lines [{"t": text, "b": [x0, y0, x1, y1], "d": (dx, dy)}]."""
    G, bars, dots = shape_glyphs(pg.get_drawings(), _gl_tpl())
    if not G: return [], []
    for g in G:
        g["em"] = g["h"] / _GL_REL.get(g["ch"], 1.0)
        a = math.degrees(cmath.phase(g["u"])); q = round(a / 90) * 90
        if abs(a - q) < 2: g["u"] = cmath.exp(1j * math.radians(q))  # text set straight: exactly straight
    # grid index
    cell = 14; grid = {}
    for i, g in enumerate(G): grid.setdefault((int(g["c"].real // cell), int(g["c"].imag // cell)), []).append(i)
    def near(p):
        x, y = int(p.real // cell), int(p.imag // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in grid.get((x + dx, y + dy), ()): yield i
    # bars and dots take their meaning from the nearest letter: I, slash, hyphen, full stop
    extra = []
    for b in bars:
        nb = sorted((abs(G[i]["c"] - b["c"]), i) for i in near(b["c"]))
        if not nb: continue
        g = G[nb[0][1]]; em = g["em"]
        if nb[0][0] > 1.3 * em or g["ch"] in "()[]": continue
        rel = b["ax"] / g["u"]; off = (b["c"] - g["c"]) / g["u"]  # in the letter's frame: x along the text, y down
        along = abs(rel.real); across = abs(rel.imag)
        if across > 0.99 and 0.86 * em < b["len"] < 1.14 * em and 0.07 * em < b["th"] < 0.24 * em and abs(off.imag) < 0.1 * em:
            extra.append({"ch": "I", "c": b["c"], "u": g["u"], "w": b["th"], "h": b["len"], "em": em, "r": b["r"]})
        elif 0.80 < across <= 0.99 and b["len"] > 0.95 * em and b["th"] < 0.2 * em and abs(off.imag) < 0.25 * em:
            extra.append({"ch": "/", "c": b["c"], "u": g["u"], "w": b["len"] * along + b["th"], "h": b["len"] * across, "em": em, "r": b["r"]})
        elif along > 0.99 and 0.18 * em < b["len"] < 0.6 * em and b["th"] < 0.2 * em and abs(off.imag) < 0.22 * em and abs(off.real) < 0.5 * (g["w"] + b["len"]) + 0.3 * em:
            extra.append({"ch": "-", "c": b["c"], "u": g["u"], "w": b["len"], "h": b["th"], "em": em, "r": b["r"]})
    for p in dots:
        nb = sorted((abs(G[i]["c"] - p), i) for i in near(p))
        if not nb: continue
        g = G[nb[0][1]]; em = g["em"]; off = (p - g["c"]) / g["u"]
        base = g["h"] / 2 if g["ch"] not in "gpqy" else g["h"] / 2 - 0.3 * em
        if abs(off.imag - base) < 0.26 * em and 0 < abs(off.real) - g["w"] / 2 < 0.3 * em:
            extra.append({"ch": ".", "c": p - g["u"] * 1j * base, "u": g["u"], "w": 0.12 * em, "h": 0.12 * em, "em": em, "r": None, "pt": p})
    G += extra
    grid = {}
    for i, g in enumerate(G): grid.setdefault((int(g["c"].real // cell), int(g["c"].imag // cell)), []).append(i)
    # chain letters left to right: each letter's nearest right neighbour on the same line, kept when the choice is mutual
    def link(a, b):
        if abs(cmath.phase(b["u"] / a["u"])) > 0.21: return None
        em = max(a["em"], b["em"]) if "." in (a["ch"], b["ch"]) or "-" in (a["ch"], b["ch"]) else (a["em"] + b["em"]) / 2
        if not 0.72 < a["em"] / b["em"] < 1.39: return None
        off = (b["c"] - a["c"]) / a["u"]
        gap = off.real - (a["w"] + b["w"]) / 2
        tol = 0.16 if abs(_GL_REL.get(a["ch"], 1) - _GL_REL.get(b["ch"], 1)) < 0.05 and a["ch"] not in "-./" and b["ch"] not in "-./" else 0.42
        if off.real <= 0 or gap > 0.85 * em or gap < -0.3 * em or abs(off.imag) > tol * em: return None
        return gap / em
    right, left = {}, {}
    for i, a in enumerate(G):
        best = None
        for j in near(a["c"]):
            if j == i: continue
            g = link(a, G[j])
            if g is not None and (best is None or g < best[0]): best = (g, j)
        if best: right[i] = best
    for i, (g, j) in right.items():
        if j not in left or g < left[j][0]: left[j] = (g, i)
    nxt = {i: (j, g) for i, (g, j) in right.items() if left.get(j, (0, -1))[1] == i}
    heads = set(range(len(G))) - {j for j, _ in nxt.values()}
    words, lines = [], []
    for h in sorted(heads, key=lambda i: (G[i]["c"].imag, G[i]["c"].real)):
        chain = [(h, 0)]
        while chain[-1][0] in nxt: chain.append(nxt[chain[-1][0]])
        if all(G[i]["ch"] in ".-/I" for i, _ in chain): continue  # bars and dots alone are not text
        W = [[]]; prev = None
        for i, g in chain:
            g -= 0.28 * (G[prev]['ch'] == '1') + 0.12 * (G[i]['ch'] == '1') if prev is not None else 0
            if g > 0.27 and W[-1]: W.append([])
            W[-1].append(i); prev = i
        ln = len(lines); lt = []; lb = None
        for k, w in enumerate(W):
            t = "".join(G[i]["ch"] for i in w)
            R = [G[i]["r"] for i in w if G[i]["r"] is not None]
            if not R: continue
            bb = [min(r.x0 for r in R), min(r.y0 for r in R), max(r.x1 for r in R), max(r.y1 for r in R)]
            words.append((bb[0], bb[1], bb[2], bb[3], t, ln, 0, k)); lt.append(t)
            lb = bb if lb is None else [min(lb[0], bb[0]), min(lb[1], bb[1]), max(lb[2], bb[2]), max(lb[3], bb[3])]
        if lb:
            u = G[h]["u"]; lines.append({"t": " ".join(lt), "b": lb, "d": (round(u.real, 2) + 0.0, round(u.imag, 2) + 0.0)})
    return words, lines

def page_text(pg):
    """(words, lines, shaped): the page's own text, or the text read from letter shapes when the page has next to none (lines only then)."""
    words = pg.get_text("words")
    if len(words) >= 60: return words, None, False
    try: sw, sl = shape_text(pg)
    except Exception: sw, sl = [], []
    if len(sw) <= len(words): return words, None, False
    return sw, sl, True

TW_SKIP = {"N", "S", "E", "W", "NE", "NW", "SE", "SW", "AD", "AL", "AP", "HS", "FBO", "TWR", "ELEV", "TDZE", "NA", "ATIS", "ASOS", "AWOS", "DME", "VOR", "RWY", "TWY", "MAG", "VAR", "UTC", "ILS", "LOC", "GS", "IS", "OF", "TO", "BE", "IN", "ON", "AT", "BY", "OR", "AS", "IF", "NO", "OK", "UP", "DO"}
TW_NAME = re.compile(r"^[A-Z]{1,2}\d{0,2}$")
DG_KEY = "w4"  # bump to re-read the taxiway names and named spots on every diagram (not the plates); w3 2026-12-31 added "s"; w4 2027-01-01 letters drawn as shapes

def tw_words(pg):
    """Words on a diagram page that can be taxiway names, as (x0, y0, x1, y1, name), plus the set of names that may appear on it.
    Left out (Steven 2026-12-20, KAPA showed a stray "X" tag): the X in runway sizes ("10001 X 100"), the X crosses printed over closed
    pavement (they come in pairs or rows), and letters inside the small circles of chart symbols (P parking, H helipad, A5 lights).
    The name set keeps a lone X that is not part of a size, because a few airports do have a Taxiway X: a stray tag kept is safer than a
    real one hidden. The positioned words never include X."""
    words, lines, shaped = page_text(pg)
    if shaped:
        # letters read from shapes: a taxiway name stands on its own, so only lines made of nothing but names count (a sentence whose small
        # letters were not all read must not leave a stray capital behind)
        ok = {i for i, l in enumerate(lines) if all(TW_NAME.match(t) for t in l["t"].split())}
        words = [q for q in words if q[5] in ok or not TW_NAME.match(q[4].strip(",.;:()"))]
    circ = []
    for d in pg.get_drawings():
        c = d.get("color") or d.get("fill")
        r = d["rect"]
        if not c or max(c[:3]) > 0.3 or not (3 < r.width < 11 and 3 < r.height < 11 and abs(r.width - r.height) < 3): continue
        if any(it[0] == "c" for it in d["items"]): circ.append(r); continue
        if d["type"] == "s" and len(d["items"]) >= 8 and all(it[0] == "l" for it in d["items"]):  # a circle drawn as many short straight pieces
            cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2; R = [math.hypot(it[1].x - cx, it[1].y - cy) for it in d["items"]]
            if max(R) - min(R) < 0.12 * max(R): circ.append(r)
    nums = [q for q in words if re.fullmatch(r"\d{2,5}", q[4].strip(",."))]
    near = lambda a, b, g=4: a[0] - g < b[2] and b[0] - g < a[2] and a[1] - g < b[3] and b[1] - g < a[3]
    mid = lambda q: ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
    xs = [q for q in words if q[4].strip() == "X" and not any(near(q, n) for n in nums)]
    lone_x = any(all(abs(mid(a)[0] - mid(b)[0]) + abs(mid(a)[1] - mid(b)[1]) > 20 for b in xs if b is not a) for a in xs)
    out, names = [], set()
    for i, q in enumerate(words):
        x0, y0, x1, y1, w = q[:5]; w = w.strip(",.;:()")
        if w == "X" or not TW_NAME.match(w) or (y1 - y0) > 16 or (x1 - x0) > 40: continue
        if len(w) == 1 and any(r.x0 < mid(q)[0] < r.x1 and r.y0 < mid(q)[1] < r.y1 for r in circ): continue
        nx = words[i + 1] if i + 1 < len(words) else None  # a turned label can come apart as "W" "1"
        if nx and not shaped and len(w) <= 2 and w.isalpha() and re.fullmatch(r"\d{1,2}", nx[4]) and tuple(nx[5:7]) == tuple(q[5:7]): names.add(w + nx[4])
        if w in ("N", "S", "E", "W"): names.add(w)  # compass letters are also taxiway names (KAPA S): keep them in the set, never place them
        if w in TW_SKIP: continue
        out.append((x0, y0, x1, y1, w)); names.add(w)
    if lone_x: names.add("X")
    return out, names

# ---------- named spots (Steven 2026-12-30: "APRON C5 RUNUP PAD" at KAPA had no place on the map; the FAA diagram prints "MTC RUNUP AREA" there) ----------
# Labels on the diagram that name a place a NOTAM can name: run-up areas, de-ice pads, hold pads, ramps and aprons, FBOs, terminals, cargo,
# hangars, guard and military ramps, wash racks, compass roses. A label is one or more stacked lines of capitals; when a thin leader line runs
# from the label, the spot is where the leader ends, otherwise the middle of the label (labels printed on the pavement itself).
SP_KW = re.compile(r"\b(RUN-?UPS?|RUNUPS?|DE-?ICE|DEICING|DE-ICING|PADS?|RAMPS?|APRONS?|APN|HOLD|HOLDING|BAY|FBO|TERMINALS?|CARGO|HANGARS?|HGR|MAINT|MAINTENANCE|MTC|"
                   r"PARKING|PRKG|CUSTOMS|HELIPADS?|HELICOPTER|GUARD|ANG|MILITARY|ARMY|NAVY|COAST|FIRE|ARFF|FUEL|WASH|COMPASS|CALIBRATION|ENCLOSURE|BLAST|"
                   r"ALERT|DEARM|CONCOURSE|COMMERCIAL|CARRIER|TIE-?DOWNS?|TIEDOWN|OVERNIGHT|RON|AVIATION|PENALTY|STAGING|ENGINE|GA)\b")
SP_NOT = re.compile(r"CAUTION|DIAGRAM|\bNOTE|\bSEE\b|READBACK|\bELEV\b|\bATIS\b|GND CON|CLNC|ANNUAL|\bPCN\b|\bPCR\b|\bVAR\b|INSTRUCTIONS|CLEARANCE|"
                    r"\bLAHSO\b|\bASDE\b|\bNOT\b|\bFOR\b|\bWHEN\b|\bUSE\b|\bACFT\b|\bWINGSPAN\b|\bRWYS\b|\d{3}\.\d|\bHS ?\d")

def spot_labels(pg):
    """[(text, x, y, leader)] in page points: named places printed on the diagram, at the end of their leader line when they have one."""
    W, H = pg.rect.width, pg.rect.height
    L = []
    _, slines, shaped = page_text(pg)
    raw = [(l["t"], l["b"], l["d"]) for l in slines] if shaped else [(" ".join(s["text"].strip() for s in ln["spans"] if s["text"].strip()).strip(), ln["bbox"], ln["dir"])
                                                                      for b in pg.get_text("dict")["blocks"] for ln in b.get("lines", [])]
    for t, bb, (dx, dy) in raw:
        if not t or re.search(r"[a-z]", t): continue
        x0, y0, x1, y1 = bb
        if (x1 - x0) > 0.45 * W or (y1 - y0) > 0.45 * H or TW_NAME.match(t): continue  # a taxiway name beside a label is not part of it
        if y1 < 0.075 * H or y0 > 0.925 * H: continue  # the title lines above and below the diagram ("TREASURE COAST INTL (FPR)")
        L.append({"t": t, "b": [x0, y0, x1, y1], "d": (round(dx, 2), round(dy, 2))})
    # stack lines into labels: same direction, next line just under (or beside, for turned text), centred or left/right aligned
    L.sort(key=lambda q: (q["b"][1], q["b"][0])); used = [False] * len(L); labs = []
    for i, a in enumerate(L):
        if used[i]: continue
        used[i] = True; G = [a]; grow = True
        while grow:
            grow = False; bb = [min(q["b"][0] for q in G), min(q["b"][1] for q in G), max(q["b"][2] for q in G), max(q["b"][3] for q in G)]
            for j, c in enumerate(L):
                if used[j] or c["d"] != a["d"]: continue
                cb = c["b"]
                if a["d"] == (1.0, 0.0):
                    h = min(a["b"][3] - a["b"][1], cb[3] - cb[1]); gap = max(cb[1] - bb[3], bb[1] - cb[3])
                    ov = min(bb[2], cb[2]) - max(bb[0], cb[0]); cx = abs((bb[0] + bb[2]) - (cb[0] + cb[2])) / 2
                    ok = -0.3 * h < gap < 0.7 * h and ov > -2 and cx < 0.2 * max(bb[2] - bb[0], cb[2] - cb[0]) + 3  # FAA labels are centred
                else:
                    w = min(a["b"][2] - a["b"][0], cb[2] - cb[0]); gap = max(cb[0] - bb[2], bb[0] - cb[2])
                    ov = min(bb[3], cb[3]) - max(bb[1], cb[1])
                    ok = -0.3 * w < gap < 0.6 * w and ov > -2
                if ok: G.append(c); used[j] = True; grow = True
        if a["d"] == (1.0, 0.0): G.sort(key=lambda q: q["b"][1])
        elif a["d"][1] < 0: G.sort(key=lambda q: q["b"][0])   # reads upward: the first line is on the left
        else: G.sort(key=lambda q: -q["b"][2])                 # reads downward: the first line is on the right
        t = re.sub(r"\s+", " ", " ".join(q["t"] for q in G)).strip()
        bb = [min(q["b"][0] for q in G), min(q["b"][1] for q in G), max(q["b"][2] for q in G), max(q["b"][3] for q in G)]
        labs.append((t, bb))
    # boxes: insets drawn at another scale (DEN terminal inset), "SEE INSET" frames and note boxes. Nothing inside one is placed.
    box = []
    for d in pg.get_drawings():
        r = d["rect"]
        if d.get("fill") is not None or not d.get("color") or not (40 <= r.width < 0.9 * W and 40 <= r.height < 0.9 * H) or len(d["items"]) != 1: continue
        it = d["items"][0]
        if it[0] == "re" or (it[0] == "qu" and abs(it[1].ul.y - it[1].ur.y) < 1 and abs(it[1].ul.x - it[1].ll.x) < 1): box.append(r)
    inbox = lambda bb: any(r.x0 - 1 <= bb[0] and bb[2] <= r.x1 + 1 and r.y0 - 1 <= bb[1] and bb[3] <= r.y1 + 1 for r in box)
    keep = [(t, bb) for t, bb in labs if SP_KW.search(t) and not SP_NOT.search(t) and len(t.split()) <= 7 and re.search(r"[A-Z]{2}", t) and not inbox(bb)]
    if not keep: return []
    rdist = lambda p, bb: math.hypot(max(bb[0] - p[0], 0, p[0] - bb[2]), max(bb[1] - p[1], 0, p[1] - bb[3]))
    allb = [bb for _, bb in labs]
    # thin dark strokes: possible leader lines. A leader can be drawn as several short paths end to end (KAPA NORTH RUNUP AREA), so pieces
    # that meet end to end (and only two at that point) are joined into one line.
    pcs, heads = [], []
    for d in pg.get_drawings():
        c = d.get("color"); w = d.get("width") or 0; r = d["rect"]
        if d.get("fill") is not None and _dark(d.get("fill")) and len(d["items"]) <= 4 and all(it[0] == "l" for it in d["items"]) and max(r.width, r.height) < 6:
            heads.append([(it[1].x, it[1].y) for it in d["items"]])  # small filled triangle: an arrowhead
            continue
        if not _dark(c) or d.get("fill") is not None or w > 1.6: continue
        for it in d["items"]:
            if it[0] == "l": pcs.append([(it[1].x, it[1].y), (it[2].x, it[2].y)])
            elif it[0] == "c": pcs.append([(it[1].x, it[1].y), (it[4].x, it[4].y)])
    key = lambda p: (round(p[0] * 2), round(p[1] * 2))
    deg = {}
    for P in pcs:
        for p in (P[0], P[-1]): deg[key(p)] = deg.get(key(p), 0) + 1
    ends = {}
    for i, P in enumerate(pcs):
        for e in (0, 1): ends.setdefault(key(P[-e]), []).append((i, e))
    seen, segs = set(), []
    for i, P in enumerate(pcs):
        if i in seen: continue
        seen.add(i); C = list(P)
        for side in (1, 0):  # grow from the far end, then the near end
            while True:
                p = C[-1] if side else C[0]; k = key(p)
                if deg.get(k) != 2 or any(rdist(p, bb) <= 5 for bb in allb): break  # two leaders fanning out from one label (SLC NORTH CARGO) stay two
                nx = [(j, e) for j, e in ends.get(k, []) if j not in seen]
                if not nx: break
                j, e = nx[0]; seen.add(j); Q = pcs[j] if e == 0 else pcs[j][::-1]  # e = 0: piece starts here
                if side: C = C + Q[1:]
                else: C = Q[::-1][:-1] + C
        ln = sum(math.hypot(C[k][0] - C[k - 1][0], C[k][1] - C[k - 1][1]) for k in range(1, len(C)))
        if 5 <= ln <= 0.35 * min(W, H) and len(C) <= 12: segs.append(C)
    out = []
    for t, bb in keep:
        C = []
        for P in segs:
            for near, far in ((P[0], P[-1]), (P[-1], P[0])):
                dn = rdist(near, bb)
                if dn > 5 or rdist(far, bb) < 5: continue
                if any(ob[0] + 1 < far[0] < ob[2] - 1 and ob[1] + 1 < far[1] < ob[3] - 1 for _, ob in keep if ob is not bb): continue  # into another place's label: not its leader (a taxiway name at the tip is fine)
                if any(r.x0 < far[0] < r.x1 and r.y0 < far[1] < r.y1 for r in box): continue
                hd = [h for h in heads if min(math.hypot(q[0] - far[0], q[1] - far[1]) for q in h) < 2]
                if hd: far = max(hd[0], key=lambda q: math.hypot(q[0] - near[0], q[1] - near[1]))  # the arrow's tip
                C.append((0 if hd else 1, dn, far))  # leaders with an arrowhead first
        C.sort()
        C = [(dn, f) for a, dn, f in C if a == C[0][0]] if C else []
        C = [c for c in C if c[0] <= C[0][0] + 2][:3]  # one label can point at up to three places (NORTH CARGO -> two buildings)
        if C: out += [(t, f[0], f[1], 1) for _, f in C]
        else: out.append((t, (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, 0))
    return out

def tw_names(path):
    """Sorted taxiway name list for one diagram, or None when the diagram has no text (some are drawn with outlined letters)."""
    import pymupdf
    with pymupdf.open(path) as doc: _, names = tw_words(doc[0])
    return sorted(names) if len(names) >= 2 else None

def fit_diagram(path, rw):
    """fit_diagram0 plus "w": the taxiway names printed on the diagram as [name, lat, lon] (Steven 2026-12-20: OpenStreetMap connectors
    often have no ref, so the app falls back to these)."""
    r, e = fit_diagram0(path, rw)
    if not r: return r, e
    try:
        import pymupdf
        la0, lo0, a, b, c, d, ee, f = r["t"]
        det = a * ee - b * d
        if not det: return r, e
        with pymupdf.open(path) as doc:
            pg = doc[0]; W, H = pg.rect.width, pg.rect.height; words, _ = tw_words(pg)
        ends = [(q[1], q[2]) for x in rw for q in (x[14] if len(x) > 14 and x[14] else []) if len(q) > 2 and q[1] is not None and q[2] is not None]
        la_lo, la_hi = min(q[0] for q in ends) - 0.05, max(q[0] for q in ends) + 0.05
        lo_lo, lo_hi = min(q[1] for q in ends) - 0.06, max(q[1] for q in ends) + 0.06
        out, seen = [], set()
        for x0, y0, x1, y1, w in words:
            u, v = ((x0 + x1) / 2) / W - c, ((y0 + y1) / 2) / H - f
            dlon = (ee * u - b * v) / det; dlat = (a * v - d * u) / det
            la, lo = la0 + dlat, lo0 + dlon
            if not (la_lo < la < la_hi and lo_lo < lo < lo_hi): continue
            k = (w, round(la, 4), round(lo, 4))
            if k in seen: continue
            seen.add(k); out.append([w, round(la, 5), round(lo, 5)])
        if out: r["w"] = out
        # named spots (run-up / de-ice / hold pads, ramps, FBOs, terminals...): [name, lat, lon, 1 when a leader line points at the spot]
        sp = []
        with pymupdf.open(path) as doc: S = spot_labels(doc[0])
        for t, x, y, ld in S:
            u, v = x / W - c, y / H - f
            dlon = (ee * u - b * v) / det; dlat = (a * v - d * u) / det
            la, lo = la0 + dlat, lo0 + dlon
            if la_lo < la < la_hi and lo_lo < lo < lo_hi: sp.append([t, round(la, 5), round(lo, 5), ld])
        if sp: r["s"] = sp
    except Exception: pass
    return r, e

# ---------- approach plates ----------
NAME = re.compile(r"^[A-Z]{3,5}$|^RW\d{2}[LRC]?$")
def _symbols(D, words):
    """Candidate fix positions: (point, strong). Strong: waypoint stars (two curved halves, or one), triangles and navaid
    symbols, found as small dark curved or closed shapes. Weak: middles of short ticks across a course line, and other small marks."""
    out, pieces, boxes = [], [], []
    inword = lambda cx, cy: any(wd[0] - 0.5 <= cx <= wd[2] + 0.5 and wd[1] - 0.5 <= cy <= wd[3] + 0.5 for wd in words)
    for d in D:
        dk_f, dk_c = _dark(d.get("fill")), _dark(d.get("color"))
        if not (dk_f or dk_c): continue
        r = d["rect"]; it = d["items"]; w, h = r.width, r.height
        if len(it) == 1 and it[0][0] == "l" and dk_c and not d.get("fill"):  # tick across a course line: the fix is its middle
            a, b = it[0][1], it[0][2]
            if 6 <= abs(a - b) <= 22: out.append((complex((a.x + b.x) / 2, -(a.y + b.y) / 2), False))
            continue
        if max(w, h) > 18 or max(w, h) < 1.5: continue
        nc = sum(1 for i in it if i[0] == "c")
        if dk_f and nc >= 6 and 5 <= w <= 15 and 5 <= h <= 15 and max(w, h) / min(w, h) < 1.3: pieces.append(r)
        elif dk_f and nc == 0 and 3 <= len(it) <= 4 and all(i[0] == "l" for i in it) and 3 <= w <= 10 and 3 <= h <= 10 and max(w, h) / min(w, h) < 1.4:
            P = [i[1] for i in it]; out.append((complex(sum(q.x for q in P) / len(P), -sum(q.y for q in P) / len(P)), True))  # filled triangle
        boxes.append([r.x0, r.y0, r.x1, r.y1])
    # star halves: two curved pieces that overlap at a corner -> the middle of the pair; a lone piece -> its middle
    used = set()
    for i, r1 in enumerate(pieces):
        for j in range(i + 1, len(pieces)):
            r2 = pieces[j]; u = r1 | r2
            if r1.intersects(r2) and 0.7 < u.width / u.height < 1.4 and u.width <= 24 and (r1 & r2).width < 0.7 * min(r1.width, r2.width):
                out.append((complex((u.x0 + u.x1) / 2, -(u.y0 + u.y1) / 2), True)); used |= {i, j}
    for i, r1 in enumerate(pieces):
        if i not in used and not inword((r1.x0 + r1.x1) / 2, (r1.y0 + r1.y1) / 2): out.append((complex((r1.x0 + r1.x1) / 2, -(r1.y0 + r1.y1) / 2), True))
    # other small marks: merge touching boxes
    boxes.sort(); C = []
    for bx in boxes:
        for c in C:
            if bx[0] <= c[2] + 0.8 and bx[2] >= c[0] - 0.8 and bx[1] <= c[3] + 0.8 and bx[3] >= c[1] - 0.8:
                c[0], c[1], c[2], c[3] = min(c[0], bx[0]), min(c[1], bx[1]), max(c[2], bx[2]), max(c[3], bx[3]); break
        else: C.append(list(bx))
    for c in C:
        w, h = c[2] - c[0], c[3] - c[1]
        if not (4 <= max(w, h) <= 20 and min(w, h) >= 2.5 and max(w, h) / max(min(w, h), .1) < 2.2): continue
        cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        if inword(cx, cy): continue
        out.append((complex(cx, -cy), False))
    return out

def _contra(a, b, LB, left, right, top, bot):
    """Fix names printed in the plan view whose fix this fit puts inside the plan view but far from every place the name is printed."""
    n = 0
    for t, (w, qs) in LB.items():
        q = a * w + b
        if left < q.real < right and top < -q.imag < bot and min(abs(q - z) for z in qs) > 50: n += 1
    return n

def fit_plate(path, fx, alat, alon, rends=()):
    import pymupdf
    with pymupdf.open(path) as doc:
        pg = doc[0]
        if pg.rotation: return None, "rotated page"
        W, H = pg.rect.width, pg.rect.height
        words = pg.get_text("words"); D = pg.get_drawings()
    hz, vt, segs = _axis_lines(D, W, H)
    # plan view band: the tallest gap between long horizontal lines
    xs = [s for s in segs if s[0] == "h" and s[3] - s[2] >= 0.45 * W * 0.9]
    ys = sorted({round(s[1], 1) for s in xs})
    if len(ys) < 2: return None, "no plan view"
    top, bot = max(zip(ys, ys[1:]), key=lambda p: p[1] - p[0])
    if bot - top < 120: return None, "no plan view"
    left = min((s[2] for s in xs), default=0); right = max((s[3] for s in xs), default=W)
    kx = math.cos(math.radians(alat)) * FT_DEG
    Wf = lambda la, lo: complex((lo - alon) * kx, (la - alat) * FT_DEG) / 6076.12  # NM
    labels = []
    for w in words:
        t = w[4].strip("()*")
        if not NAME.match(t): continue
        cy = (w[1] + w[3]) / 2
        if not (top < cy < bot): continue
        P = [p for p in fx.get(t, []) if abs(p[0] - alat) < 1.2 and abs(p[1] - alon) < 1.6]
        if not P: continue
        p = min(P, key=lambda p: (p[0] - alat) ** 2 + (p[1] - alon) ** 2)
        labels.append((t, Wf(p[0], p[1]), complex((w[0] + w[2]) / 2, -cy), p))
    # one label per ident: keep them all as candidates (an ident printed twice is fine: RANSAC picks)
    if len({l[0] for l in labels}) < 2: return None, "fewer than 2 fixes named"
    SY = [s for s in _symbols(D, words) if top < -s[0].imag < bot]
    sym = [s[0] for s in SY]; strong = {s[0] for s in SY if s[1]}
    cand = []
    for t, w, q, p in labels:
        cs = [s for s in sym if abs(s - q) < 45]
        if cs: cand.append((t, w, cs, p))
    # runway ends: the ends of the dark runway strips drawn in the plan view (each NASR end may be any strip end)
    strips = [e for sh in _rw_shapes(D, 5) for e in sh if top < -e.imag < bot]
    if strips:
        for t, la, lo in rends: cand.append((t, Wf(la, lo), strips, (la, lo)))
    if len({c[0] for c in cand if not c[0].startswith("~")}) < 2 or len({c[0] for c in cand}) < 3: return None, "fix symbols not found"
    LB = {}
    for t, w, q, p in labels: LB.setdefault(t, [w, []])[1].append(q)
    best, best_sc = None, 0
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            ti, wi, ci, _ = cand[i]; tj, wj, cj, _ = cand[j]
            if ti == tj or abs(wi - wj) < 1.0 or (ti[0] == "~" and tj[0] == "~"): continue
            for si in ci:
                for sj in cj:
                    a = (sj - si) / (wj - wi)
                    if abs(math.degrees(math.atan2(a.imag, a.real))) > PL_ROT: continue
                    if not (3 <= abs(a) <= 60): continue  # points per NM
                    b = si - a * wi; tol = PL_TOL_NM * abs(a); M = {}
                    for t, w, cs, p in cand:
                        q = a * w + b; d = min(cs, key=lambda s: abs(s - q))
                        if abs(d - q) <= tol and (t not in M or abs(d - q) < M[t][2]): M[t] = (w, d, abs(d - q), p)
                    if len(M) < 3 or sum(1 for t in M if not t.startswith("~")) < 2: continue
                    sc = len(M) - 2 * _contra(a, b, LB, left, right, top, bot)
                    if sc >= 3 and (not best or sc > best_sc): best, best_sc = M, sc
    if not best: return None, "fixes don't agree"
    for _ in range(2):  # refit and re-check
        a, b = _lsq_sim([(v[0], v[1]) for v in best.values()])
        bad = [t for t, v in best.items() if abs(a * v[0] + b - v[1]) / abs(a) > PL_TOL_NM]
        if not bad: break
        for t in bad: best.pop(t)
        if len(best) < 3: return None, "fixes don't agree"
    if abs(math.degrees(math.atan2(a.imag, a.real))) > PL_ROT: return None, "not north up"
    if _contra(a, b, LB, left, right, top, bot) > max(1, len(best) // 3): return None, "other fix names disagree"
    ns = sum(1 for v in best.values() if v[1] in strong)
    nf = sum(1 for t in best if not t.startswith("~"))
    if ns < 2 and not (ns >= 1 and len(best) >= 4) and nf < 5: return None, "too few fix symbols agree"
    if sum(1 for t in best if not t.startswith("~")) < 2: return None, "fixes don't agree"
    res = max(abs(a * v[0] + b - v[1]) / abs(a) for v in best.values())
    # page x = Re(a w + b), y = -Im(a w + b); w in NM: E/6076.12 + iN/6076.12
    s = 1 / 6076.12
    fu = (a.real * s, -a.imag * s, b.real); fv = (-a.imag * s, -a.real * s, -b.imag)
    T = _T(alat, alon, W, H, fu, fv)
    # dot area: the plan view, inside the area the fixes cover (+20%, at least 30 pt), less any NOT TO SCALE inset
    px = [v[1].real for v in best.values()]; py = [-v[1].imag for v in best.values()]
    mx = max(30, 0.2 * (max(px) - min(px))); my = max(30, 0.2 * (max(py) - min(py)))
    x0, x1 = max(left, min(px) - mx), min(right, max(px) + mx)
    y0 = max(top, min(py) - my)
    below = [s[1] for s in segs if s[0] == "h" and s[3] - s[2] >= 40 and max(py) + 2 < s[1] < bot]
    y1 = min([bot, max(py) + my] + below)
    X = []
    tw = [(w[0], w[1], w[2], w[3], w[4].upper()) for w in words]
    for i, w in enumerate(tw):
        if w[4] == "SCALE" and i >= 2 and tw[i - 1][4] == "TO" and tw[i - 2][4] == "NOT":
            cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
            if not (top < cy < bot): continue
            H_ = [s for s in segs if s[0] == "h" and s[2] - 1 <= cx <= s[3] + 1 and s[3] - s[2] > 15]
            V_ = [s for s in segs if s[0] == "v" and s[2] - 1 <= cy <= s[3] + 1 and s[3] - s[2] > 15]
            ya = max([s[1] for s in H_ if s[1] < cy - 2] or [top]); yb = min([s[1] for s in H_ if s[1] > cy + 2] or [bot])
            xa = max([s[1] for s in V_ if s[1] < cx - 2] or [left]); xb = min([s[1] for s in V_ if s[1] > cx + 2] or [right])
            X.append([round(xa / W, 4), round(ya / H, 4), round(xb / W, 4), round(yb / H, 4)])
    F = sorted({t: v[3] for t, v in best.items() if not t.startswith(("RW", "~"))}.items())
    return {"t": T, "b": [round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)], **({"x": X} if X else {}),
            "f": [[t, p[0], p[1]] for t, p in F], "e": round(res, 3), "n": len(best)}, None

# ---------- driver ----------
_G = {}
def _init(fx, tpp, t0):
    import tempfile
    _G.update(fx=fx, tpp=tpp, t0=t0, tmp=tempfile.mkdtemp())

def _work(j):
    kind, lid, pdf, key, extra = j
    if time.time() - _G["t0"] > BUDGET_S: return pdf, None
    p = os.path.join(_G["tmp"], pdf)
    try:
        with open(p, "wb") as f: f.write(get(f"https://aeronav.faa.gov/d-tpp/{_G['tpp']}/{pdf}"))
    except Exception: return pdf, None
    try:
        r, e = fit_diagram(p, *extra) if kind == "d" else fit_plate(p, _G["fx"], *extra)
    except Exception as ex: r, e = None, f"error {type(ex).__name__}"
    wn = None
    if kind == "d":
        try: wn = tw_names(p)
        except Exception: pass
    try: os.remove(p)
    except Exception: pass
    return pdf, {"k": key, "g": r or 0, **({"why": e} if e else {}), **({"wn": wn} if wn else {})}

def main(only=None):
    t0 = time.time()
    data = load_js("data.js"); X = load_js("checks.js")["apts"]; P = load_js("procs.js")
    try: MC = json.load(open(os.path.join(HERE, "mins_cache.json")))
    except Exception: MC = {}
    tpp = data["tpp"]; fx = P.get("fx", {})
    cpath = os.path.join(HERE, "geo_cache.json")
    try: cache = json.load(open(cpath))
    except Exception: cache = {}
    jobs = []
    for lid, A in data["apts"].items():
        if only and lid not in only: continue
        ends = [(e[1], e[2]) for r in A.get("r") or [] for e in (r[14] if len(r) > 14 and r[14] else []) if len(e) > 2 and e[1] is not None and e[2] is not None]
        if not ends: continue
        alat = sum(e[0] for e in ends) / len(ends); alon = sum(e[1] for e in ends) / len(ends)
        rends = [("~" + e[0], e[1], e[2]) for r in A.get("r") or [] for e in (r[14] if len(r) > 14 and r[14] else []) if len(e) > 2 and e[1] is not None and e[2] is not None]
        if A.get("ad"):
            jobs.append(("d", lid, A["ad"], f"{GV}|{tpp}|{DG_KEY}", (A.get("r"),)))
        for name, pdf in (X.get(lid) or {}).get("iap", []):
            k = (MC.get(pdf) or {}).get("k") or tpp
            jobs.append(("p", lid, pdf, f"{GV}|{k}|{P.get('cifp', '')}", (alat, alon, rends)))
    todo = [j for j in jobs if (cache.get(j[2]) or {}).get("k") != j[3]]
    print(f"georef: {len(jobs)} charts, {len(todo)} to fit, {len(jobs) - len(todo)} from cache")
    why = {}
    with concurrent.futures.ProcessPoolExecutor(max(2, os.cpu_count() or 2), initializer=_init, initargs=(fx, tpp, t0)) as ex:
        for i, (pdf, res) in enumerate(ex.map(_work, todo, chunksize=4)):
            if res: cache[pdf] = res
            if i % 1000 == 0: print("  ", i, "of", len(todo), flush=True)
    live = {j[2] for j in jobs}
    if not only: cache = {k: v for k, v in cache.items() if k in live}
    json.dump(cache, open(cpath, "w"), separators=(",", ":"))
    out = {}
    for kind, lid, pdf, key, _ in jobs:
        c = cache.get(pdf)
        if not c or c.get("k") != key: continue
        if kind == "d" and c.get("wn"): out.setdefault(lid, {})["wn"] = c["wn"]  # every taxiway name on the FAA diagram: the app hides other tags
        if not c["g"]: why[c.get("why", "?").split(";")[0]] = why.get(c.get("why", "?").split(";")[0], 0) + 1; continue
        g = {k: v for k, v in c["g"].items() if k not in ("e", "n", "g")}
        if kind == "d": out.setdefault(lid, {})["d"] = {"pdf": pdf, **g}
        else: out.setdefault(lid, {}).setdefault("p", {})[pdf] = g
    gdir = os.path.join(HERE, "geo"); os.makedirs(gdir, exist_ok=True)
    if not only:
        for f in os.listdir(gdir):
            if f.endswith(".json") and f[:-5] not in out: os.remove(os.path.join(gdir, f))
    for lid, v in out.items():
        with open(os.path.join(gdir, lid + ".json"), "w") as f: json.dump({"tpp": tpp, **v}, f, separators=(",", ":"))
    nd = sum(1 for v in out.values() if "d" in v); npl = sum(len(v.get("p", {})) for v in out.values())
    print(f"georef: {nd} of {sum(1 for j in jobs if j[0] == 'd')} diagrams and {npl} of {sum(1 for j in jobs if j[0] == 'p')} plates fitted; "
          f"{len(jobs) - sum(1 for j in jobs if (cache.get(j[2]) or {}).get('k') == j[3])} left for the next run")
    print("  not fitted:", ", ".join(f"{k} {n}" for k, n in sorted(why.items(), key=lambda t: -t[1])))

if __name__ == "__main__":
    main(set(sys.argv[1:]) or None)
