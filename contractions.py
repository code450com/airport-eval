#!/usr/bin/env python3
"""Build cnt.js: the FAA's U.S. aeronautical contractions (Order JO 7340.2, Chapter 2, Section 1 "Decode").

The Reference tab's NOTAM contractions card loads cnt.js. Run by the daily FAA data Action.
Keeps the old cnt.js if the FAA page can't be read or looks wrong (fewer than 1,000 rows).
Output: window.CNT = {src, ed, at, L: [[contraction, meaning, usage], ...]}
"""
import html, json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

BASE = "https://www.faa.gov/air_traffic/publications/atpubs/cnt_html/"
DECODE = BASE + "chap2_section_1.html"
UA = {"User-Agent": "Mozilla/5.0 (airport-eval data job)"}

def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90) as r:
        return r.read().decode("utf-8", "replace")

class Rows(HTMLParser):
    def __init__(s):
        super().__init__(); s.rows = []; s.row = None; s.cell = None
    def handle_starttag(s, t, a):
        if t == "tr": s.row = []
        elif t in ("td", "th") and s.row is not None: s.cell = []
        elif t == "br" and s.cell is not None: s.cell.append(" ")
    def handle_endtag(s, t):
        if t in ("td", "th") and s.row is not None and s.cell is not None:
            s.row.append(re.sub(r"\s+", " ", "".join(s.cell)).strip()); s.cell = None
        elif t == "tr" and s.row is not None:
            if s.row: s.rows.append(s.row)
            s.row = None
    def handle_data(s, d):
        if s.cell is not None: s.cell.append(d)

def main():
    try:
        page = get(DECODE)
    except Exception as e:
        print("contractions: FAA page not reachable, keeping old cnt.js:", e); return 0
    p = Rows(); p.feed(page)
    L, seen = [], set()
    for r in p.rows:
        if len(r) < 3: continue
        c, m, u = r[0], r[1], r[2]
        if not c or not m or c.upper() == "CONTRACTION" or len(c) > 14: continue
        if not re.match(r"^[A-Z0-9][A-Z0-9/\-\.&]*$", c): continue
        k = (c, m.lower(), u)
        if k in seen: continue
        seen.add(k); L.append([html.unescape(c), html.unescape(m), html.unescape(u)])
    if len(L) < 1000:
        print(f"contractions: only {len(L)} rows read, keeping old cnt.js"); return 0
    ed = ""
    try:
        idx = get(BASE)
        m = re.search(r"7340\.2[A-Z]{1,2}", idx); ed = "JO " + m.group(0) if m else ""
        ch = re.search(r"Change\s+(\d+)", idx); ed += f", Change {ch.group(1)}" if ch and ed else ""
        ef = re.search(r"[Ee]ffective(?: [Dd]ate)?:?\s*(\d{1,2}/\d{1,2}/\d{2,4})", idx); ed += f", effective {ef.group(1)}" if ef and ed else ""
    except Exception:
        pass
    out = {"src": DECODE, "ed": ed or "JO 7340.2", "at": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "L": L}
    with open("cnt.js", "w", encoding="utf-8") as f:
        f.write("window.CNT=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"contractions: wrote cnt.js with {len(L)} entries ({out['ed']})")
    return 0

if __name__ == "__main__":
    sys.exit(main())
