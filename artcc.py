"""Official FAA Center (ARTCC) and U.S. oceanic CTA/FIR boundaries from the NASR 28-day subscription (ARB_CSV.zip).

Usage:  python3 artcc.py              # finds the current cycle on faa.gov and downloads ARB_CSV.zip
        python3 artcc.py --zip FILE   # use an already-downloaded *_ARB_CSV.zip

Writes artcc.js: window.G5ARTCC = {eff, src, c: [[id, name, alt, type, labLat, labLon, rings]]}
  id    NASR location id (ZDV, ZAN, ZNY ...)
  alt   NASR ALTITUDE as published (HIGH, LOW, UNLIMITED ...); type NASR TYPE (ARTCC, CTA, FIR, CTA/FIR, UTA)
  rings list of rings, each a flat [lon, lat, lon, lat, ...] list, longitudes unwrapped so a ring never jumps 360 degrees.
Used by the MEA & Center tile's Centers & FIRs map in place of the approximate VATSpy outlines for U.S. Centers.
"""
import csv, io, json, os, re, sys, zipfile, datetime, urllib.request
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SUB = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
UA = {"User-Agent": "Mozilla/5.0 (G500 pavement tool data builder)"}

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180).read()

def arb_url():
    html = get(SUB).decode("utf-8", "ignore")
    dates = sorted(set(re.findall(r"NASR_Subscription/(\d{4}-\d{2}-\d{2})", html)))
    past = [d for d in dates if d <= datetime.date.today().isoformat()]
    if not past: raise SystemExit("No current NASR cycle found")
    cyc = past[-1]
    page = get(SUB + cyc + "/").decode("utf-8", "ignore")
    m = re.search(r'https?://[^"]+_ARB_CSV\.zip', page)
    if not m: raise SystemExit("ARB CSV link not found for " + cyc)
    return cyc, m.group(0)

def rows(z, name):
    t = z.read(name).decode("latin-1")
    return list(csv.DictReader(io.StringIO(t)))

def num(v):
    try: return float(str(v).strip())
    except Exception: return None

def simplify(P, tol):
    """Douglas-Peucker on [(lon, lat)], keeps the ring closed."""
    if len(P) < 5: return P
    keep = [False] * len(P); keep[0] = keep[-1] = True; st = [(0, len(P) - 1)]
    while st:
        a, b = st.pop(); ax, ay = P[a]; bx, by = P[b]; dx, dy = bx - ax, by - ay; L = (dx * dx + dy * dy) ** .5; best, bi = -1, -1
        for i in range(a + 1, b):
            x, y = P[i]
            d = abs(dy * (x - ax) - dx * (y - ay)) / L if L else ((x - ax) ** 2 + (y - ay) ** 2) ** .5
            if d > best: best, bi = d, i
        if best > tol: keep[bi] = True; st += [(a, bi), (bi, b)]
    return [p for p, k in zip(P, keep) if k]

def main():
    if "--zip" in sys.argv: zb = open(sys.argv[sys.argv.index("--zip") + 1], "rb").read(); cyc = ""
    else:
        cyc, url = arb_url(); print("ARB:", url); zb = get(url)
    z = zipfile.ZipFile(io.BytesIO(zb)); names = z.namelist(); print("zip:", names)
    seg = next((n for n in names if re.search(r"ARB_SEG\.csv$", n, re.I)), None)
    base = next((n for n in names if re.search(r"ARB_BASE\.csv$", n, re.I)), None)
    if not seg: raise SystemExit("ARB_SEG.csv not in zip")
    S = rows(z, seg); print("ARB_SEG columns:", list(S[0].keys())); print("first rows:", S[:3])
    B = {}
    if base:
        for r in rows(z, base): B[(r.get("LOCATION_ID") or "").strip()] = r
        print("ARB_BASE columns:", list(next(iter(B.values())).keys()) if B else [])
    k = lambda r, *ks: next(((r.get(x) or "").strip() for x in ks if (r.get(x) or "").strip()), "")
    print("altitude / type:", Counter((k(r, "ALTITUDE"), k(r, "TYPE")) for r in S).most_common())
    G = defaultdict(list); name = {}
    for r in S:
        lid = k(r, "LOCATION_ID"); code = (k(r, "ALTITUDE") or "-") + "|" + (k(r, "TYPE") or "-"); la = num(k(r, "LAT_DECIMAL")); lo = num(k(r, "LONG_DECIMAL", "LON_DECIMAL"))
        if not lid or la is None or lo is None: continue
        seq = num(k(r, "POINT_SEQ", "SEQ")) or 0; G[(lid, code)].append((seq, lo, la, k(r, "BNDRY_PT_DESCRIP").upper())); name[lid] = k(r, "LOCATION_NAME") or name.get(lid, "")
    out = []; npt = 0
    for (lid, code), pts in sorted(G.items()):
        pts.sort(key=lambda p: p[0]); rings = []; cur = []
        for seq, lo, la, ds in pts:
            if cur:  # unwrap across 180
                while lo - cur[-1][0] > 180: lo -= 360
                while lo - cur[-1][0] < -180: lo += 360
            cur.append((lo, la))
            if "POINT OF BEGINNING" in ds: rings.append(cur); cur = []
        if len(cur) > 2: rings.append(cur)
        rings = [simplify(r + ([r[0]] if r[0] != r[-1] else []), .01) for r in rings if len(r) > 2]
        if not rings: continue
        big = max(rings, key=len); A = Cx = Cy = 0
        for (x0, y0), (x1, y1) in zip(big, big[1:] + big[:1]):
            c = x0 * y1 - x1 * y0; A += c; Cx += (x0 + x1) * c; Cy += (y0 + y1) * c
        lab = (round(Cy / (3 * A), 2), round(Cx / (3 * A), 2)) if abs(A) > 1e-9 else (big[0][1], big[0][0])
        npt += sum(len(r) for r in rings)
        out.append([lid, name.get(lid, ""), *code.split("|", 1), lab[0], lab[1], [[round(v, 3) for p in r for v in p] for r in rings]])
        print(f"  {lid:5} {code:16} {name.get(lid, '')[:40]:40} rings={len(rings)} pts={sum(len(r) for r in rings)}")
    if len(out) < 20: raise SystemExit(f"only {len(out)} boundaries parsed; keeping the old artcc.js")
    eff = k(S[0], "EFF_DATE") or cyc
    with open(os.path.join(HERE, "artcc.js"), "w") as f:
        f.write("// FAA official ARTCC and U.S. oceanic CTA/FIR boundaries, NASR ARB (28-day subscription), public domain. Built by artcc.py.\n")
        f.write("window.G5ARTCC=" + json.dumps({"eff": eff, "src": "FAA NASR ARB", "c": out}, separators=(",", ":")) + ";\n")
    print(f"artcc.js: {len(out)} boundaries, {npt} points, effective {eff}")

if __name__ == "__main__":
    main()
