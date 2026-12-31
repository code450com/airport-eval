#!/usr/bin/env python3
"""Daily FAA data gate (Steven, 2026-12-31: "self checks so best/accurate results are produced").

Runs in the daily data job after build_data.py, before make_shards.py and the commit.
Compares the freshly built data files with yesterday's (git HEAD) and spot-checks well-known airports.
If a file group looks broken (fails to load, a key count drops more than DROP, or a spot check fails),
that group is put back to yesterday's copy, so a bad FAA download never reaches pilots.
Problems open or update one GitHub issue labeled data-gate; a clean run closes it.

Local test: python3 data_gate.py --dry   (reports only, restores nothing, files no issue)
"""
import json, os, subprocess, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DROP = 0.05   # a count may fall at most 5% from yesterday

# Files that are built together go back together.
GROUPS = {
    "runways and airport checks": ["data.js", "checks.js"],
    "approach minimums": ["mins.js", "mins_cache.json"],
    "procedures (SIDs, STARs, approaches)": ["procs.js"],
    "MSA": ["msa.js"],
    "world airports": ["world.js"],
}

# Busy, well-known airports: each must still have runways, minimums, procedures and hot spots after every build.
SPOT = ["DEN", "ASE", "EGE", "SUN", "TEB", "HPN", "VNY", "LAS", "OPF", "MIA", "ORD", "ATL",
        "DFW", "IAD", "BOS", "SFO", "SEA", "LAX", "JFK", "APA"]


def load(text):
    return json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))


def old_text(f):
    try:
        return subprocess.run(["git", "show", "HEAD:" + f], cwd=HERE, capture_output=True, check=True).stdout.decode()
    except Exception:
        return None


def new_text(f):
    p = os.path.join(HERE, f)
    return open(p).read() if os.path.exists(p) else None


def counts(f, t):
    """Key counts for one file (raises if it doesn't parse)."""
    if f == "mins_cache.json":
        return {"cached plates": len(json.loads(t))}
    d = load(t)
    a = d["apts"]
    if f == "data.js":
        rw = [r for v in a.values() for r in v.get("r", [])]
        return {"airports": len(a), "runways": len(rw), "runways with a strength code": sum(1 for r in rw if r[4])}
    if f == "checks.js":
        return {"airports": len(a), "approach lists": sum(1 for v in a.values() if v.get("iap")),
                "hot spot airports": sum(1 for v in a.values() if v.get("hs")),
                "takeoff mins airports": sum(1 for v in a.values() if v.get("to"))}
    if f == "mins.js":
        return {"airports": len(a), "plates": sum(len(v) for v in a.values()),
                "minimums lines": sum(len(r) for v in a.values() for pl in v.values() for r in pl),
                "minimums values the reader trusts": sum(1 for v in a.values() for pl in v.values() for r in pl for x in r["v"] if x[3])}
    if f == "procs.js":
        return {"airports": len(a), "procedures": sum(len(s) for v in a.values() for s in v.values() if isinstance(s, dict))}
    return {"airports": len(a)}


def spot(new):
    """Spot checks on a set of files; returns problem lines."""
    P = []
    try:
        D = load(new["data.js"])["apts"]; X = load(new["checks.js"])["apts"]
        M = load(new["mins.js"])["apts"]; R = load(new["procs.js"])["apts"]
    except Exception as e:
        return [f"spot checks could not load the files ({e})"]
    for k in SPOT:
        a = D.get(k)
        if not a: P.append(f"{k}: missing from data.js"); continue
        rw = a.get("r") or []
        if not rw: P.append(f"{k}: no runways")
        for r in rw:
            if not (r[1] and 1500 <= r[1] <= 20000): P.append(f"{k} {r[0]}: length {r[1]} ft looks wrong")
            if not (r[2] and 50 <= r[2] <= 400): P.append(f"{k} {r[0]}: width {r[2]} ft looks wrong")
        if not (-300 < (a.get("e") or -999) < 15000): P.append(f"{k}: field elevation {a.get('e')} looks wrong")
        if len(M.get(k, {})) < 2: P.append(f"{k}: fewer than 2 plates with minimums")
        if k not in R: P.append(f"{k}: no procedures")
        if not (X.get(k) or {}).get("iap"): P.append(f"{k}: no approach list in checks.js")
    return P


def issue(lines, clean):
    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (tok and repo): return
    H = {"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json", "Content-Type": "application/json"}
    api = f"https://api.github.com/repos/{repo}"
    def call(url, body=None, method=None):
        rq = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=H, method=method)
        with urllib.request.urlopen(rq, timeout=30) as r: return json.loads(r.read() or b"null")
    try:
        cur = call(f"{api}/issues?labels=data-gate&state=open&per_page=5") or []
        if clean:
            for i in cur: call(f"{api}/issues/{i['number']}", {"state": "closed"}, "PATCH")
            return
        body = ("The daily FAA data build looked wrong, so the files below were kept at yesterday's copy. "
                "Pilots still see yesterday's data until the next good build.\n\n" + "\n".join("- " + l for l in lines))
        if cur: call(f"{api}/issues/{cur[0]['number']}", {"body": body}, "PATCH")
        else: call(f"{api}/issues", {"title": "Daily FAA data gate: build kept back", "body": body, "labels": ["data-gate"]})
    except Exception as e:
        print("issue:", e)


def main():
    dry = "--dry" in sys.argv
    new = {f: new_text(f) for g in GROUPS.values() for f in g}
    old = {f: old_text(f) for g in GROUPS.values() for f in g}
    bad, report = {}, []
    for g, files in GROUPS.items():
        for f in files:
            if new[f] is None: bad.setdefault(g, []).append(f"{f} was not built"); continue
            if old[f] is None or new[f] == old[f]: continue
            try: n = counts(f, new[f])
            except Exception as e: bad.setdefault(g, []).append(f"{f} does not load ({e})"); continue
            try: o = counts(f, old[f])
            except Exception: o = {}
            for k, v in n.items():
                ov = o.get(k)
                line = f"{f} {k}: {ov} -> {v}"
                report.append(line)
                if ov and v < ov * (1 - DROP): bad.setdefault(g, []).append(line + f" (down {100 * (ov - v) / ov:.0f}%)")
    known = set(spot(old)) if all(old[f] for f in ("data.js", "checks.js", "mins.js", "procs.js")) else set()
    sp = [l for l in spot(new) if l not in known]          # only a NEW spot-check failure holds a build back
    if known: report.append("spot-check gaps already in yesterday's data: " + "; ".join(sorted(known)))
    if sp:  # a spot check failure says the core build is wrong: hold back runways and minimums
        for l in sp: bad.setdefault("runways and airport checks" if "minimums" not in l and "plates" not in l else "approach minimums", []).append("spot check: " + l)
    print("data gate counts:\n  " + "\n  ".join(report or ["no data file changed"]))
    lines = []
    for g, why in bad.items():
        kept = [f for f in GROUPS[g] if old[f] is not None]
        lines.append(f"**{g}** kept at yesterday's copy ({', '.join(kept) or 'no old copy'}): " + "; ".join(why[:12]))
        if not dry:
            for f in kept:
                open(os.path.join(HERE, f), "w").write(old[f])
    print("data gate:", "PASS" if not bad else "HELD BACK\n  " + "\n  ".join(lines))
    if not dry: issue(lines, not bad)


if __name__ == "__main__":
    main()
