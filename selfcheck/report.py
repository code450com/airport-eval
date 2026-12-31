#!/usr/bin/env python3
"""Runs the accuracy self-checks that don't need a browser and writes selfcheck-out/report.md from all of them.
Used by .github/workflows/accuracy-checks.yml after selfcheck/app_checks.js. Exit 1 when any check FAILs."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
OUT = os.environ.get("OUT_DIR") or os.path.join(os.path.dirname(HERE), "selfcheck-out")
os.makedirs(OUT, exist_ok=True)
import mins_key, data_checks
lines, summary = [], []
try:
    t, L = mins_key.run(); lines += L; summary.append("Approach minimums answer key (38 plates read by eye): " + ", ".join(f"{k} {v}" for k, v in t.items() if v))
except Exception as e: lines.append(f"FAIL mins answer key did not run: {e}")
try:
    lines += data_checks.run(); summary.append("Route data cross-check: done")
except Exception as e: lines.append(f"FAIL route data check did not run: {e}")
try:
    A = json.load(open(os.path.join(OUT, "app.json"))); lines += A["fail"] + A["warn"]
    summary.append(f"App math checks: {A['pass']} passed, {len(A['fail'])} failed (" + ", ".join(f"item {k}: {v['pass']}/{v['pass'] + v['fail']}" for k, v in A["items"].items()) + ")")
except Exception as e: lines.append(f"FAIL app checks did not run or wrote no results: {e}")
fails = [l for l in lines if l.startswith("FAIL")]; rest = [l for l in lines if not l.startswith("FAIL")]
md = ["Daily accuracy self-check. **FAIL** means the app can show a wrong answer as good; fix the code or the answer key.", "", *["- " + s for s in summary], ""]
if fails: md += ["## Failures", *["- " + l for l in fails[:150]], ""]
if rest: md += ["## Notes", *["- " + l for l in rest[:80]]]
open(os.path.join(OUT, "report.md"), "w").write("\n".join(md) + "\n")
print("\n".join(md))
sys.exit(1 if fails else 0)
