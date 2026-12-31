#!/usr/bin/env python3
"""Approach minimums answer key (Steven, 2026-12-31: self-checks so the app gives accurate results).

selfcheck/mins_key.json holds 38 FAA plates whose minimums were read by eye. This script downloads each plate
from the current d-TPP cycle, runs the app's own reader (plate_mins.parse) and compares:
  pass   the reader matches the plate
  safe   the reader got it wrong but flagged it, so the app shows "see plate" instead of a number
  FAIL   the reader shows a wrong number as good (the dangerous case)
  miss   a row on the plate the reader didn't find (the app shows nothing for it)
  amended  the plate changed since it was checked, so it is skipped until someone reads it again
Prints a summary and returns problem lines to selfcheck/run.py.
"""
import json, os, re, sys, tempfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def amdt(path):
    import pymupdf
    with pymupdf.open(path) as d: t = d[0].get_text()
    m = re.search(r"\b((?:Orig|Amdt)[-\s]?[0-9A-Z]{0,4}\s+\d{2}[A-Z]{3}\d{2})\b", t)
    return re.sub(r"\s+", " ", m.group(1)) if m else ""


def run(tpp=None, pdfdir=None):
    from plate_mins import parse
    K = json.load(open(os.path.join(HERE, "mins_key.json")))
    if not tpp:
        s = open(os.path.join(ROOT, "data.js")).read()
        tpp = json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))["tpp"]
    pdfdir = pdfdir or tempfile.mkdtemp()
    tally, lines = {"pass": 0, "safe": 0, "FAIL": 0, "miss": 0, "amended": 0, "nodl": 0}, []
    for pl in K["plates"]:
        p = os.path.join(pdfdir, pl["pdf"])
        try:
            if not os.path.exists(p):
                rq = urllib.request.Request(f"https://aeronav.faa.gov/d-tpp/{tpp}/{pl['pdf']}", headers={"User-Agent": "airport-eval-selfcheck"})
                open(p, "wb").write(urllib.request.urlopen(rq, timeout=60).read())
        except Exception as e:
            tally["nodl"] += 1; lines.append(f"warn mins {pl['apt']} {pl['name']}: could not download ({e})"); continue
        if pl.get("amdt") and amdt(p) != pl["amdt"]:
            tally["amended"] += 1; lines.append(f"warn mins {pl['apt']} {pl['name']}: plate amended ({pl['amdt']} -> {amdt(p)}), read it again and update mins_key.json"); continue
        got = parse(p, set(pl["elevs"])) or []
        G = {}
        for x in got:
            for v in x["v"]: G.setdefault((x["l"], v["c"]), []).append(v)
        for lab, vals in pl["rows"]:
            for c, m, h in vals:
                cand = G.get((lab, c), [])
                if any(v["m"] == m and v["h"] == h for v in cand):
                    match = [v for v in cand if v["m"] == m and v["h"] == h][0]
                    tally["pass" if match["ok"] or h == "NA" else "safe"] += 1
                    cand.remove(match); continue
                bad = [v for v in cand if v["ok"]]
                if bad:
                    tally["FAIL"] += 1; lines.append(f"FAIL mins {pl['apt']} {pl['name']} {lab} {c}: app shows {bad[0]['m']} / {bad[0]['h']}, plate says {m} / {h}")
                    cand.remove(bad[0])
                elif cand:
                    tally["safe"] += 1; cand.pop(0)
                else:
                    # a row the reader split into other categories counts as wrong if any of those pieces is shown as good
                    other = [v for (l2, c2), vs in G.items() if l2 == lab for v in vs if v["ok"] and set(c2.replace("-", "")) & set(c.replace("-", ""))]
                    if other and not any(v["m"] == m for v in other):
                        tally["FAIL"] += 1; lines.append(f"FAIL mins {pl['apt']} {pl['name']} {lab} {c}: categories read wrong ({other[0]['c']} {other[0]['m']} shown as good), plate says {m}")
                    else:
                        tally["miss"] += 1; lines.append(f"info mins {pl['apt']} {pl['name']} {lab} {c}: not read (app shows nothing)")
    print("minimums answer key:", ", ".join(f"{k} {v}" for k, v in tally.items()))
    return tally, lines


if __name__ == "__main__":
    t, L = run(*(sys.argv[1:3]))
    print("\n".join(L))
    sys.exit(1 if t["FAIL"] else 0)
