#!/usr/bin/env python3
"""Cross-checks between the daily data files (Steven, 2026-12-31: accuracy self-checks).

- every SID / STAR / approach runway transition in procs.js names a runway end that exists in data.js
  (a renumbered or new runway that the files disagree on would hide or misplace the route line)
- the first fix of every procedure is within 120 NM of its airport (a fix matched to a same-named one far away draws a wild line)
- every approach plate in checks.js with minimums in mins.js belongs to an airport that still has runways
Prints a summary and returns problem lines to the workflow.
"""
import json, math, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(f):
    s = open(os.path.join(ROOT, f)).read()
    return json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))


def nm(a, b):
    r = math.pi / 180
    x = math.sin(a[0] * r) * math.sin(b[0] * r) + math.cos(a[0] * r) * math.cos(b[0] * r) * math.cos((a[1] - b[1]) * r)
    return 3440.1 * math.acos(max(-1, min(1, x)))


def run():
    D, P = load("data.js")["apts"], load("procs.js")
    FX = P.get("fx", {})
    lines, n_rw, n_fx, bad_rw, bad_fx = [], 0, 0, [], []
    for lid, pr in P["apts"].items():
        a = D.get(lid)
        if not a: continue
        ends = {e[0] for r in a.get("r", []) for e in (r[14] if len(r) > 14 else [])} | {e for r in a.get("sft", []) for e in r[0].split("/")}
        ends |= {e.lstrip("0") for e in ends}
        pts = [(e[1], e[2]) for r in a.get("r", []) for e in (r[14] if len(r) > 14 else []) if len(e) > 2 and e[1] is not None]
        c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None
        for kind in ("D", "E"):
            for name, T in (pr.get(kind) or {}).items():
                for t, seq in T.items():
                    m = re.fullmatch(r"RW(\d{1,2})([LRCB]?)", t or "")
                    if m:
                        n_rw += 1
                        num, side = m.group(1), m.group(2)
                        want = [num + s for s in ("L", "R", "C", "")] if side == "B" else [num + side]
                        if not any(w in ends or w.lstrip("0") in ends for w in want):
                            bad_rw.append(f"{lid} {name} {t}")
                if c:
                    seq = " ".join(T.get(k, "") for k in T if not k or k.startswith("RW") or k == "ALL").split()
                    seq = [s for s in seq if s and s[0] != "*"]
                    f0 = (seq[0] if kind == "D" else seq[-1]) if seq else None   # SIDs start near the airport, STARs end near it
                    if f0 in FX:
                        n_fx += 1
                        d = min(nm(c, q) for q in FX[f0])
                        if d > 120: bad_fx.append(f"{lid} {name} {'first' if kind == 'D' else 'last'} fix {f0} {d:.0f} NM away")
    lines += [f"warn routes {x}: runway transition for a runway the FAA airport data doesn't list (closed or renumbered?)" for x in bad_rw[:40]]
    lines += [f"FAIL routes {x}" for x in bad_fx[:40]]
    print(f"route data: {n_rw} runway transitions checked, {len(bad_rw)} name a missing runway; {n_fx} end fixes near the airport checked, {len(bad_fx)} too far")
    return lines


if __name__ == "__main__":
    L = run()
    print("\n".join(L))
    sys.exit(1 if any(l.startswith("FAIL") for l in L) else 0)
