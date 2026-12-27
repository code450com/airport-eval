#!/usr/bin/env python3
"""Approach paths for the 3D approach view (Steven picked "all three" of the approach 3D mockup, 2026-12-27).

Writes ap3/<LID>.json for every airport with instrument approaches in the FAA CIFP:
  {"c": CIFP cycle (yymmdd),
   "rw": {"19": [lat, lon, threshold elevation ft, TCH ft]},
   "p": {"I19-Z": {"t": {"MOSSS": [leg, ...], "": [leg, ...]}, "v": glide path angle (deg) or 0}},
   "o": [[lat, lon, ft AGL, ft MSL, "T"|"B"|"S"|"P"|"O"], ...]}   obstacles near the airport (FAA Digital Obstacle File)
leg = [path terminator, fix, lat, lon, description code (A IAF, B IF, I final course fix, F FAF, M MAP, else ""), turn (L/R/""),
       altitude description (+ - B G H I J V X Y or ""), alt1 ft, alt2 ft, magnetic course deg, distance NM or "T010" time, arc centre lat, arc centre lon]
Legs stop at the missed approach point; the missed approach itself is in procs.js (G5P.ma).
Public-domain FAA data. Run by .github/workflows/approach-3d.yml (weekly, plus "Run workflow")."""
import io, json, math, os, zipfile, csv, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ap3")
UA = {"User-Agent": "airport-eval data job"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def cifp_zip(cycle):
    # the CIFP for the same 28-day cycle as data.js ("2026-12-24" -> CIFP_261224.zip)
    y = cycle[2:4] + cycle[5:7] + cycle[8:10]
    return y, zipfile.ZipFile(io.BytesIO(get(f"https://aeronav.faa.gov/Upload_313-d/cifp/CIFP_{y}.zip")))


def ll(la, lo):
    try:
        if not la.strip() or not lo.strip():
            return None
        a = int(la[1:3]) + int(la[3:5]) / 60 + int(la[5:9]) / 360000
        o = int(lo[1:4]) + int(lo[4:6]) / 60 + int(lo[6:10]) / 360000
        return [round(-a if la[0] == "S" else a, 5), round(-o if lo[0] == "W" else o, 5)]
    except ValueError:
        return None


def alt(v):
    v = v.strip()
    if v.startswith("FL") and v[2:].isdigit():
        return int(v[2:]) * 100
    return int(v) if v.isdigit() else None


def nm(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 60, (a[1] - b[1]) * 60 * k)


def main():
    s = open(os.path.join(HERE, "data.js"), encoding="utf-8").read()
    G = json.JSONDecoder().raw_decode(s[s.index("{"):])[0]
    D = G["apts"]
    icao = {(a.get("i") or ("K" + lid)): lid for lid, a in D.items()}
    ref = {}
    for lid, a in D.items():
        for r in a.get("r") or []:
            for e in (r[14] if len(r) > 14 and r[14] else []):
                if len(e) > 2 and e[1] is not None:
                    ref.setdefault(lid, [e[1], e[2]])
    cyc, zf = cifp_zip(G["cycle"])
    name = next(n for n in zf.namelist() if os.path.basename(n).startswith("FAACIFP"))
    lines = io.TextIOWrapper(zf.open(name), encoding="latin-1").read().splitlines()
    # fix positions: terminal waypoints per airport, enroute waypoints, VHF/NDB navaids
    TW, GW = {}, {}
    RW = {}
    for ln in lines:
        if len(ln) < 60 or ln[0] != "S":
            continue
        sec = ln[4:6]
        if ln[4] == "P" and ln[12] == "C" and ln[21] in "01":
            p = ll(ln[32:41], ln[41:51])
            if p:
                TW.setdefault((ln[6:10].strip(), ln[13:18].strip()), p)
        elif sec == "EA" and ln[21] in "01":
            p = ll(ln[32:41], ln[41:51])
            if p:
                GW.setdefault(ln[13:18].strip(), []).append(p)
        elif (sec in ("D ", "DB") or (ln[4] == "P" and ln[5] == "N")) and ln[21] in "01":
            p = ll(ln[32:41], ln[41:51]) or (sec == "D " and ll(ln[55:64], ln[64:74]))
            if p:
                GW.setdefault(ln[13:17].strip(), []).append(p)
        elif ln[4] == "P" and ln[12] == "G" and ln[21] in "01":
            lid = icao.get(ln[6:10].strip())
            p = ll(ln[32:41], ln[41:51])
            if lid and p:
                lte, tch = ln[66:71].strip(), ln[75:77].strip()
                RW.setdefault(lid, {})[ln[13:18].strip()[2:]] = [p[0], p[1], int(lte) if lte.lstrip("-").isdigit() else None, int(tch) if tch.isdigit() else None]

    def fix(ic, lid, idn):
        if not idn:
            return None
        if (ic, idn) in TW:
            return TW[(ic, idn)]
        if idn.startswith("RW") and idn[2:] in RW.get(lid, {}):
            return RW[lid][idn[2:]][:2]
        c = GW.get(idn)
        if not c:
            return None
        o = ref.get(lid)
        if not o:
            return c[0]
        b = min(c, key=lambda q: nm(o, q))
        return b if nm(o, b) < 150 else None

    P, done = {}, set()
    for ln in lines:
        if len(ln) < 100 or ln[0] != "S" or ln[4] != "P" or ln[12] != "F" or ln[38] not in "01":
            continue
        ic = ln[6:10].strip()
        lid = icao.get(ic)
        if not lid:
            continue
        proc, tr = ln[13:19].strip(), ln[20:25].strip()
        key = (lid, proc, tr)
        if key in done:
            continue  # missed approach legs follow the MAP
        fx = ln[29:34].strip()
        pt, code, turn = ln[47:49], ln[42].strip(), ln[43].strip()
        p = fix(ic, lid, fx)
        crs = ln[70:74].strip()
        dist = ln[74:78].strip()
        c = None
        if pt == "RF":
            c = fix(ic, lid, ln[106:111].strip())
        elif pt == "AF":
            c = fix(ic, lid, ln[50:54].strip())
        leg = [pt, fx, p[0] if p else None, p[1] if p else None, code if code in "ABIFM" else "", turn if turn in "LR" else "", ln[82].strip(), alt(ln[84:89]), alt(ln[89:94]),
               int(crs) / 10 if crs.isdigit() else None, (int(dist) / 10 if dist.isdigit() else dist) or None, c[0] if c else None, c[1] if c else None]
        while leg and leg[-1] is None:
            leg.pop()
        A = P.setdefault(lid, {}).setdefault(proc, {"t": {}, "v": 0})
        A["t"].setdefault(tr, []).append(leg)
        va = ln[102:106].strip()
        if va.lstrip("-").isdigit() and int(va) != 0:
            A["v"] = round(abs(int(va)) / 100, 2)
        if code == "M":
            done.add(key)
    # obstacles near each airport (12 NM, 200 ft AGL and up; within 4 NM, 60 ft and up), from the FAA Digital Obstacle File
    OB = {}
    try:
        z = zipfile.ZipFile(io.BytesIO(get("https://aeronav.faa.gov/Obst_Data/DAILY_DOF_CSV.ZIP")))
        f = io.TextIOWrapper(z.open(next(n for n in z.namelist() if n.upper().endswith(".CSV"))), encoding="latin-1")
        rd = csv.reader(f)
        next(rd)
        grid = {}
        for lid in P:
            o = ref.get(lid)
            if o:
                grid.setdefault((int(o[0] * 4), int(o[1] * 4)), []).append(lid)
        TY = {"TOWER": "T", "T-L TWR": "T", "BLDG": "B", "STACK": "S", "POLE": "P"}
        for r in rd:
            try:
                la, lo, agl, msl = float(r[5]), float(r[6]), int(r[11]), int(r[12])
            except (ValueError, IndexError):
                continue
            if agl < 60:
                continue
            gk = (int(la * 4), int(lo * 4))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for lid in grid.get((gk[0] + dy, gk[1] + dx), ()):
                        d = nm(ref[lid], [la, lo])
                        if d < 12 and (agl >= 200 or d < 4):
                            OB.setdefault(lid, []).append([round(la, 5), round(lo, 5), agl, msl, TY.get(r[9].strip(), "O")])
    except Exception as e:
        print("obstacles skipped:", e)
    os.makedirs(OUT, exist_ok=True)
    keep = set()
    for lid, A in P.items():
        o = sorted(OB.get(lid, []), key=lambda q: -q[2])[:200]
        body = json.dumps({"c": cyc, "rw": RW.get(lid, {}), "p": A, "o": o}, separators=(",", ":"))
        fn = os.path.join(OUT, lid + ".json")
        keep.add(lid + ".json")
        old = open(fn, encoding="utf-8").read() if os.path.exists(fn) else ""
        if old != body:
            open(fn, "w", encoding="utf-8").write(body)
    for f in os.listdir(OUT):
        if f.endswith(".json") and f not in keep:
            os.remove(os.path.join(OUT, f))
    print(f"ap3: {len(P)} airports, {sum(len(a) for a in P.values())} approaches, CIFP {cyc}")


if __name__ == "__main__":
    main()
