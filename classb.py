"""Class B shelves (floors and ceilings) from the FAA CIFP, for the 91.117 200 kt check (Steven, 2026-12-24).

Usage:  python3 classb.py               # downloads the current CIFP from aeronav.faa.gov
        python3 classb.py --cifp FILE   # use an already-unzipped FAACIFP18 file

Writes classb.js: window.G5CB = {cyc, eff, b: [...], cd: [...], k: {...}}
  b   Class B sectors: [center ICAO, area name, floor ft, floor unit (M MSL / A AGL), ceiling ft MSL, rings]
      rings = list of flat [lat*1e4, lon*1e4, ...] integer lists (arcs and circles drawn every 3 degrees).
      A floor of 0 = surface. NY floors are coded like 501 ("above 500"): the page rounds them for labels.
  cd  ICAO ids of Class C and Class D primary airports (91.117(b): 200 kt within 4 NM, at or below 2,500 AGL).
  k   published altitude constraints at airports within 30 NM of a Class B, for the side view and the strip:
      {ICAO: {"D|E|F PROC": "FIX@7000 FIX+3000 FIX-2000"}}  @ at, + at or above (also "between", lower value), - at or below
Source: ARINC 424 controlled airspace records (section UC: T = Class B, A = Class C, Z = Class D) and airport
procedure records (PD SIDs, PE STARs, PF approaches) of the FAA CIFP. The CIFP changes every 28 days.
The NASR Class Airspace shapefile, when the cycle page links it, is compared in the log (sector count and
outline distance) as a cross-check; it never changes the output.
"""
import io, json, math, os, re, sys, zipfile, datetime, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (G500 pavement tool data builder)"}
EPOCH = datetime.date(2026, 1, 22)  # AIRAC 2601

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300).read()

def cycles():
    t = datetime.date.today(); n = (t - EPOCH).days // 28
    return [EPOCH + datetime.timedelta(days=28 * k) for k in (n, n - 1)]

def load_cifp():
    if "--cifp" in sys.argv:
        p = sys.argv[sys.argv.index("--cifp") + 1]
        return open(p, encoding="latin-1").read().splitlines(), None
    for d in cycles():
        try:
            z = zipfile.ZipFile(io.BytesIO(get(f"https://aeronav.faa.gov/Upload_313-d/cifp/CIFP_{d:%y%m%d}.zip")))
        except Exception as e:
            print("CIFP", d, "not available:", e); continue
        name = next(n for n in z.namelist() if os.path.basename(n).startswith("FAACIFP"))
        return z.read(name).decode("latin-1").splitlines(), d
    raise SystemExit("No CIFP found")

def ll(la, lo):
    a = int(la[1:3]) + int(la[3:5]) / 60 + int(la[5:9]) / 360000
    o = int(lo[1:4]) + int(lo[4:6]) / 60 + int(lo[6:10]) / 360000
    return (-a if la[0] == "S" else a, -o if lo[0] == "W" else o)

def dest(c, brg, d):
    r = math.radians(brg)
    return (c[0] + d * math.cos(r) / 60, c[1] + d * math.sin(r) / 60 / math.cos(math.radians(c[0])))

def brg(c, p):
    dy = (p[0] - c[0]) * 60; dx = (p[1] - c[1]) * 60 * math.cos(math.radians(c[0]))
    return math.degrees(math.atan2(dx, dy)) % 360

def alt(s):
    s = s.strip()
    if s in ("GND", "SFC"): return 0
    if s.startswith("FL"): return int(s[2:]) * 100
    try: return int(s)
    except ValueError: return None

def sectors(L, cls):
    """Sectors of one airspace class: {(center, letter): {...}} with rings as lat/lon lists."""
    secs = {}
    for l in L:
        if len(l) < 93 or l[0] != "S" or l[4:6] != "UC" or l[8] != cls or l[24] not in "01": continue
        k = (l[9:14].strip(), l[19]); s = secs.setdefault(k, {"recs": []})
        if l[81:86].strip():
            s.update(lo=alt(l[81:86]), lou=l[86], hi=alt(l[87:92]), name=l[93:123].strip())
        s["recs"].append(l)
    for s in secs.values():
        R = s["recs"]; rings = []; ring = []
        for i, l in enumerate(R):
            via = l[30:32]
            if via[0] == "C":
                c = ll(l[51:60], l[60:70]); r = int(l[70:74]) / 10
                rings.append([dest(c, b, r) for b in range(0, 360, 3)]); ring = []; continue
            p = ll(l[32:41], l[41:51]); ring.append(p)
            nxt = R[i + 1] if i + 1 < len(R) and via[1] != "E" else None
            if via[0] in "LR":
                c = ll(l[51:60], l[60:70]); r = int(l[70:74]) / 10
                q = ll(nxt[32:41], nxt[41:51]) if nxt else ring[0]
                b0, b1 = brg(c, p), brg(c, q)
                sw = (b1 - b0) % 360 if via[0] == "R" else -((b0 - b1) % 360)
                n = max(2, int(abs(sw) / 3))
                ring += [dest(c, b0 + sw * k / n, r) for k in range(1, n)]
            if via[1] == "E":
                rings.append(ring); ring = []
        if ring: rings.append(ring)
        s["rings"] = [r for r in rings if len(r) >= 3]
    return secs

def constraints(L, near):
    """Published altitude constraints per airport procedure: "FIX@7000 FIX+3000 ..." (primary records; approaches stop at the runway)."""
    K = {}; done = set()
    for l in L:
        if len(l) < 100 or not l.startswith("SUSAP ") or l[12] not in "DEF": continue
        apt = l[6:10].strip()
        if apt not in near or l[38] not in "01": continue
        key = (apt, l[12], l[13:19].strip(), l[19:25])
        if key in done: continue
        fix = l[29:34].strip(); a1 = l[84:89].strip()
        if l[12] == "F" and fix.startswith("RW"): done.add(key)
        if not fix or not a1.isdigit(): continue
        desc = {"+": "+", "-": "-", "B": "B", " ": "@", "@": "@"}.get(l[82])
        if not desc: continue
        v = int(a1)
        if desc == "B":  # between: alt1 = upper, alt2 = lower in ARINC 424; keep the lower as "at or above"
            a2 = l[89:94].strip(); v = int(a2) if a2.isdigit() else v; desc = "+"
        P = K.setdefault(apt, {}).setdefault(l[12] + " " + l[13:19].strip(), {})
        if fix not in P: P[fix] = desc + str(v)
    return {a: {p: " ".join(f + c for f, c in F.items()) for p, F in D.items()} for a, D in K.items()}

def crosscheck(B, eff):
    """Compare with the NASR Class Airspace shapefile if the cycle page links one (log only)."""
    try:
        import shapefile  # pyshp
    except ImportError:
        print("cross-check skipped: pyshp not installed"); return
    try:
        SUB = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
        page = get(SUB + eff.isoformat() + "/").decode("utf-8", "ignore")
        m = re.search(r'https?://[^"]+(?:Class_Airspace|Shape)[^"]*\.zip', page, re.I)
        if not m: print("cross-check skipped: no shapefile link on the NASR cycle page"); return
        z = zipfile.ZipFile(io.BytesIO(get(m.group(0))))
        shp = next((n for n in z.namelist() if re.search(r"class_airspace.*\.shp$", n, re.I)), None)
        if not shp: print("cross-check skipped: no Class_Airspace .shp in", m.group(0), z.namelist()[:20]); return
        base = shp[:-4]; r = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")))
        flds = [f[0] for f in r.fields[1:]]; print("shapefile fields:", flds)
        ci = next((i for i, f in enumerate(flds) if f.upper() == "CLASS"), None)
        if ci is None: print("cross-check: no CLASS field"); return
        F = {f: i for i, f in enumerate(flds)}
        shapes = [(rec, sh) for rec, sh in zip(r.records(), r.shapes()) if str(rec[ci]).strip() == "B"]
        # CIFP edges as (lat, lon) segments, per area name
        segs = {}
        for s in B:
            for ring in s[5]:
                P = list(zip(ring[0::2], ring[1::2])); P = [(a / 1e4, o / 1e4) for a, o in P]
                segs.setdefault(s[1].upper(), []).extend((a, b, s[2]) for a, b in zip(P, P[1:] + P[:1]))
        allsegs = [g for v in segs.values() for g in v]
        def dseg(p, a, b):
            k = math.cos(math.radians(p[0])); ax, ay = (a[1] - p[1]) * 60 * k, (a[0] - p[0]) * 60; bx, by = (b[1] - p[1]) * 60 * k, (b[0] - p[0]) * 60
            dx, dy = bx - ax, by - ay; t = max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1))); return math.hypot(ax + t * dx, ay + t * dy)
        worst = []; fl = []; names = set()
        for rec, sh in shapes:
            nm = str(rec[F["NAME"]]).strip().upper(); names.add(nm)
            cand = segs.get(nm) or allsegs
            far = 0; near_fl = set()
            for lo, la in sh.points[::10]:
                d, f = min((dseg((la, lo), a, b), f) for a, b, f in cand if abs(a[0] - la) < 1)
                far = max(far, d); near_fl.add(f)
            worst.append((far, nm, rec[F["LOWER_VAL"]], rec[F["UPPER_VAL"]]))
            lv = rec[F["LOWER_VAL"]]; lv = 0 if str(rec[F["LOWER_DESC"]]).upper() in ("SFC", "GND") or lv in ("", None) else float(lv)
            # floor at a point well inside the shapefile polygon = the lowest CIFP floor over that point
            pp = list(sh.parts) + [len(sh.points)]; rings = [sh.points[pp[i]:pp[i + 1]] for i in range(len(sh.parts))]; ring = rings[0]
            xs = [p[0] for p in ring]; ys = [p[1] for p in ring]; best = None
            def inside(x, y, r):
                c = False
                for i in range(len(r)):
                    (x1, y1), (x2, y2) = r[i], r[i - 1]
                    if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c = not c
                return c
            for gx in range(1, 16):
                for gy in range(1, 16):
                    x = min(xs) + (max(xs) - min(xs)) * gx / 16; y = min(ys) + (max(ys) - min(ys)) * gy / 16
                    if sum(inside(x, y, r3) for r3 in rings) % 2 == 0: continue  # holes (inner areas) are other parts
                    e = min(dseg((y, x), (b[1], b[0]), (a[1], a[0])) for r3 in rings for a, b in zip(r3, r3[1:] + r3[:1]))
                    if not best or e > best[2]: best = (x, y, e)
            if best and best[2] > .3:
                over = [s2[2] for s2 in B if any(inside(best[0] * 1e4, best[1] * 1e4, list(zip(r2[1::2], r2[0::2]))) for r2 in s2[5])]
                # both files draw shelves as overlapping layers, so the NASR floor must be one of the CIFP floors over that point
                if not any(abs(g - lv) <= 1 for g in over): fl.append((nm, lv, sorted(set(over)), round(best[1], 3), round(best[0], 3)))
        worst.sort(reverse=True)
        print(f"cross-check: shapefile {len(shapes)} Class B polygons, CIFP {len(B)} sectors; outline gap over 0.5 NM in {sum(1 for w in worst if w[0] > .5)} polygons")
        for w in worst[:12]: print("  outline gap %.2f NM  %s  floor %s ceiling %s" % w)
        print(f"  floors that differ at a point inside the polygon: {len(fl)}", fl[:40])
        print("  shapefile names not in CIFP:", sorted(names - {x[1].upper() for x in B})[:20])
    except Exception as e:
        print("cross-check failed (output unchanged):", e)

def main():
    L, eff = load_cifp()
    hdr = next((l for l in L[:3] if l.startswith("HDR01")), "")
    secs = sectors(L, "T")
    B = []
    for (cen, m), s in sorted(secs.items()):
        if s.get("lo") is None or s.get("hi") is None or not s["rings"]: continue
        B.append([cen, s.get("name", ""), s["lo"], s["lou"], s["hi"], [[v for p in r for v in (round(p[0] * 1e4), round(p[1] * 1e4))] for r in s["rings"]]])
    cd = sorted({c for cls in "AZ" for c, _ in sectors(L, cls).keys()})
    # airports within 30 NM of a Class B sector point (for altitude constraints)
    cpts = [(a / 1e4, o / 1e4) for s in B for r in s[5] for a, o in list(zip(r[0::2], r[1::2]))[::6]]
    apts = {}
    for l in L:
        if l.startswith("SUSAP ") and l[12] == "A" and len(l) > 51:
            try: apts[l[6:10].strip()] = ll(l[32:41], l[41:51])
            except ValueError: pass
    near = {a for a, p in apts.items() if any(abs(p[0] - q[0]) < 1.1 and math.hypot((p[0] - q[0]) * 60, (p[1] - q[1]) * 60 * math.cos(math.radians(p[0]))) < 30 for q in cpts)}
    K = constraints(L, near)
    m = re.search(r"(\d{4})\s+\d\d-[A-Z]{3}-\d{4}", hdr)
    G = {"cyc": m.group(1) if m else "", "eff": eff.isoformat() if eff else "", "b": B, "cd": cd, "k": K}
    with open(os.path.join(HERE, "classb.js"), "w") as f:
        f.write("// Class B shelves from the FAA CIFP (classb.py, Class B data job). Do not edit by hand.\n")
        f.write("window.G5CB=" + json.dumps(G, separators=(",", ":")) + ";\n")
    print(f"classb.js: {len(B)} Class B sectors in {len({s[0] for s in B})} areas, {len(cd)} Class C/D airports, constraints at {len(K)} airports, cycle {G['cyc']} eff {G['eff']}")
    if eff: crosscheck(B, eff)

if __name__ == "__main__":
    main()
