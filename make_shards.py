#!/usr/bin/env python3
"""Split checks.js, mins.js and msa.js into small per-airport-group files for a faster first load.

shards/000.json .. shards/127.json each hold the checks (x), approach minimums (m) and MSAs (s) for about 1/128
of the airports, so opening one airport downloads ~20 KB instead of the ~2 MB whole-country files. The page
(index.html, shardGet) falls back to the whole files whenever a shard is missing or from another data cycle.
The whole files are left exactly as build_data.py wrote them; this only reads them.

Bucket of an airport id (FAA LID): h = 0; for each character h = (h * 31 + code) % 128. Same rule in index.html (shOf).
Run by the daily job right after build_data.py.
"""
import json, os, sys

N = 128
HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, var):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return None
    s = open(p, encoding="utf-8").read()
    pre = f"window.{var}="
    i = s.index(pre) + len(pre)
    return json.loads(s[i:].rstrip().rstrip(";"))


def bucket(lid):
    h = 0
    for c in lid:
        h = (h * 31 + ord(c)) % N
    return h


def main():
    X = load("checks.js", "G5X")
    if not X:
        print("make_shards: checks.js not found, nothing to do")
        return 0
    M = load("mins.js", "G5M") or {"apts": {}}
    S = load("msa.js", "G5S") or {"apts": {}}
    try: R = json.load(open(os.path.join(HERE, "brief.json"), encoding="utf-8"))  # every Chart Supplement remark (sourced pilot brief)
    except Exception: R = {"apts": {}}
    has = sorted({k for a in X["apts"].values() if isinstance(a, dict) for k in a})
    out = [{"v": 1, "n": N, "cycle": X.get("cycle"), "tpp": M.get("tpp"), "cx": M.get("cx"), "cifp": S.get("cifp"), "has": has, "cs": R.get("cs"),
            "x": {}, "m": {}, "s": {}, "r": {}} for _ in range(N)]
    for key, src in (("x", X), ("m", M), ("s", S), ("r", R)):
        for lid, v in src["apts"].items():
            out[bucket(lid)][key][lid] = v
    d = os.path.join(HERE, "shards")
    os.makedirs(d, exist_ok=True)
    sizes = []
    for i, o in enumerate(out):
        b = json.dumps(o, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        p = os.path.join(d, f"{i:03d}.json")
        old = open(p, "rb").read() if os.path.exists(p) else None
        if old != b:
            open(p, "wb").write(b)
        sizes.append(len(b))
    print(f"make_shards: {N} shards, {len(X['apts'])} airports, largest {max(sizes) // 1024} KB, average {sum(sizes) // N // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
