"""Build the runway-strength dataset for the G500 pavement tool from the FAA NASR 28-day subscription.

Usage:  python3 build_data.py            # finds the current cycle on faa.gov and downloads it
        python3 build_data.py --zip FILE [--atc ATCFILE]  # use already-downloaded *_APT_CSV.zip (and *_ATC_CSV.zip)

Writes data.js  (window.G5DATA = {...}) next to this script.
NASR is the FAA database the Chart Supplement is printed from; same fields, same cycle.
"""
import csv, io, json, re, sys, os, zipfile, datetime, urllib.request, urllib.parse, html, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SUB = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
UA = {"User-Agent": "Mozilla/5.0 (G500 pavement tool data builder)"}

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180).read()

EXTRA = {}
def current_cycle():
    html = get(SUB).decode("utf-8", "ignore")
    dates = sorted(set(re.findall(r"NASR_Subscription/(\d{4}-\d{2}-\d{2})", html)))
    today = datetime.date.today().isoformat()
    past = [d for d in dates if d <= today]
    if not past: raise SystemExit("No current NASR cycle found")
    cyc = past[-1]
    page = get(SUB + cyc + "/").decode("utf-8", "ignore")
    m = re.search(r'https?://[^"]+_APT_CSV\.zip', page)
    if not m: raise SystemExit("APT CSV link not found for " + cyc)
    nxt = [d for d in dates if d > cyc]
    t = re.search(r'https?://[^"]+_ATC_CSV\.zip', page)
    for k in ("FRQ", "AWOS", "AWY", "FIX", "NAV", "PFR", "CDR"):
        e = re.search(r'https?://[^"]+_' + k + r'_CSV\.zip', page); EXTRA[k] = e.group(0) if e else None
    return cyc, (nxt[0] if nxt else None), m.group(0), (t.group(0) if t else None)

def tpp_cycle(nasr_date):
    """AIRAC cycle number (YYNN) for a NASR effective date. 2601 = 2026-01-22; cycles are 28 days."""
    d = datetime.date.fromisoformat(nasr_date)
    ref = datetime.date(2026, 1, 22)
    k = (d - ref).days // 28
    start = ref + datetime.timedelta(days=28 * k)
    first = start
    while (first - datetime.timedelta(days=28)).year == start.year: first -= datetime.timedelta(days=28)
    return f"{start.year % 100:02d}{(start - first).days // 28 + 1:02d}"

def faa_links(nasr_date):
    """Map airport id -> (Chart Supplement page pdf, airport diagram pdf). Best effort: returns {} pieces on failure."""
    out, info = {}, {}
    try:
        lst = get("https://aeronav.faa.gov/afd/").decode("utf-8", "ignore")
        eds = []
        for f in set(re.findall(r'/afd/(\d{2}[A-Z]{3}\d{4})/', lst, re.I)):
            eds.append((datetime.datetime.strptime(f.title(), "%d%b%Y").date(), f))
        today = datetime.date.today()
        ed = max(e for e in eds if e[0] <= today)[1]
        x = get(f"https://aeronav.faa.gov/afd/{ed}/afd_{ed.upper()}.xml").decode("latin-1")
        for m in re.finditer(r"<aptid>([A-Z0-9]+)</aptid>.*?<pdf>([^<]+)</pdf>", x, re.S):
            out.setdefault(m.group(1), [None, None])[0] = m.group(2)
        info["cs"] = ed
    except Exception as e:
        print("Chart Supplement index unavailable:", e)
    try:
        cyc = tpp_cycle(nasr_date)
        x = get(f"https://aeronav.faa.gov/d-tpp/{cyc}/xml_data/d-tpp_Metafile.xml").decode("latin-1")
        for blk in re.finditer(r'apt_ident="([A-Z0-9]+)"(.*?)</airport_name>', x, re.S):
            m = re.search(r"<chart_code>APD</chart_code>.*?<pdf_name>([^<]+)</pdf_name>", blk.group(2), re.S)
            if m: out.setdefault(blk.group(1), [None, None])[1] = m.group(1)
            iap = re.findall(r"<chart_code>IAP</chart_code>\s*<chart_name>([^<]+)</chart_name>.*?<pdf_name>([^<]+)</pdf_name>", blk.group(2), re.S)
            for rec in re.finditer(r"<record>(.*?)</record>", blk.group(2), re.S):
                rr = rec.group(1)
                if "<chart_code>IAP</chart_code>" not in rr: continue
                g = lambda t: (re.search(f"<{t}>([^<]*)</{t}>", rr) or [None, ""])[1]
                info.setdefault("iapk", {})[g("pdf_name")] = (f"{g('amdtnum')}|{g('amdtdate')}", g("useraction"))
            if iap: info.setdefault("iap", {})[blk.group(1)] = [[html.unescape(n), p] for n, p in iap]
            alt = re.search(r"<chart_name>ALTERNATE MINIMUMS</chart_name>.*?<pdf_name>([^<]+)</pdf_name>", blk.group(2), re.S)
            if alt: info.setdefault("altp", {})[blk.group(1)] = alt.group(1)
            # SID charts (chart code DP) per airport, first page + CONT pages, for the SID climb gradients (add_sidclimb)
            dps = {}
            for rec in re.finditer(r"<record>(.*?)</record>", blk.group(2), re.S):
                rr = rec.group(1)
                if "<chart_code>DP</chart_code>" not in rr: continue
                g = lambda t: html.unescape((re.search(f"<{t}>([^<]*)</{t}>", rr) or [None, ""])[1]).strip()
                if g("pdf_name").upper().startswith("DELETED") or not g("pdf_name"): continue
                d = dps.setdefault(g("procuid") or re.sub(r",\s*CONT\.\d+$", "", g("chart_name")), {"n": re.sub(r",\s*CONT\.\d+$", "", g("chart_name")), "p": [], "ua": ""})
                d["p"].append(g("pdf_name")); d["ua"] = d["ua"] or g("useraction")
            if dps: info.setdefault("dp", {})[blk.group(1)] = list(dps.values())
            tom = re.search(r"<chart_name>TAKEOFF MINIMUMS</chart_name>.*?<pdf_name>([^<]+)</pdf_name>", blk.group(2), re.S)
            if tom: info.setdefault("top", {})[blk.group(1)] = tom.group(1)
        info["tpp"] = cyc
    except Exception as e:
        print("Airport diagram index unavailable:", e)
    return out, info

def rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"))

HARD = ("ASPH", "CONC", "PEM", "BRICK", "TRTD", "AM2", "PFC", "PSP")
RMK_KEEP = re.compile(r"(\b\d{1,3},?\d{3}\s*(LB|LBS|POUNDS)\b|\bGWT\b|\bGROSS W|WEIGHT|WT BEARING|WT LIMIT|BEARING CAPACITY|\bPCN\b|\bPCR\b|SINGLE WHEEL|DUAL WHEEL|\b[SD]-\d{2,3}\b)", re.I)
RMK_DROP = re.compile(r"\bFEE|\bFEES\b|LNDG FEE|LANDING FEE|PPR FOR|NOISE", re.I)

def num(v):
    try: return float(v) if v.strip() else None
    except ValueError: return None

LED_RE = re.compile(r"\bLEDS?\b")
EDGE = {"HIGH": "HIRL", "MED": "MIRL", "LOW": "LIRL", "NSTD": "NSTD", "PERI": "PERI", "STRB": "STRB", "FLD": "FLD"}
GRV_RE = re.compile(r"GROOV|\bGRVD\b|\bPFC\b|POROUS FRICTION")
RMK_SETS = {
    "nz": re.compile(r"NOISE|CURFEW|QUIET|\bPPR\b|PRIOR PERMISSION|STAGE\s*[1-4]\b|TOUCH AND GO|TGL|AFTER HRS|NIGHT OPS|OVERNIGHT|\bNO JET|TURBOJET|JET ACFT"),
    "cr": re.compile(r"CUSTOMS|\bCBP\b|USER FEE|\bAOE\b|LANDING RIGHTS|\bE?APIS\b|INTL ARR|INTERNATIONAL ARR"),
    "af": re.compile(r"\bARFF\b|CRASH|FIRE RESCUE|\bATNDD\b|\bATTENDED\b|UNATNDD|UNATTENDED|AFTER HOURS|AFTER HRS|CALLOUT|CALL OUT"),
    "hgr": re.compile(r"\bHANGARS?\b|\bHGRS?\b|\bFBO\b|\bFBOS\b|TRANSIENT PARKING|TRAN PRKG|PRKG"),
    "tp": re.compile(r"\bTPA\b|TRAFFIC PATTERN|\bTFC PAT|\bRGT TFC|\bRIGHT TFC|\bRIGHT TRAFFIC|\bLEFT TFC|CALM WI?ND|PREFERENTIAL|\bPREF RWY|RWY USE PROGRAM"),
    # "aph", not "ph": "ph" is the airport manager phone in data.js (a clash broke the daily job 2026-12-11)
    "aph": re.compile(r"(?=.*\b(CLNC|CD|CLEARANCE|ATCT|TWR|TOWER|APCH|TRACON|ARTCC|CTR|GND|FSS)\b)(?=.*\b\d{3}[-. ]\d{3}[-. ]\d{4}\b)"),
    "rsl": re.compile(r"\bRWSL\b|RUNWAY STATUS LIGHT|RWY STATUS LGT|RUNWAY ENTRANCE LIGHT|RWY ENTRANCE LGT|TAKEOFF HOLD LIGHT|TKOF HOLD LGT"),
    "ob": re.compile(r"(?=.*\bRWY)(?=.*\b(OBSTN|OBSTNS|OBST|OBSTRUCTIONS?|TREES?|TOWERS?|POLES?|HILLS?|TERRAIN|ANTENNAS?|BLDGS?|BUILDINGS?|STACKS?|CRANES?|POWERLINES?|PWR LINES?)\b)"),
}
CHECK_KEYS = ("cm", "x", "b", "nz", "cn", "cr", "af", "hgr", "ob", "tp", "lt", "led", "tr", "gr", "twr", "tz", "gc", "iap", "altp", "alt", "rsl", "to", "hs", "hsv", "aph", "sg")
# ---- time zone from state and position (no extra packages; split states use approximate boundaries) ----
TZ_STATE = {"AL": "America/Chicago", "AR": "America/Chicago", "AZ": "America/Phoenix", "CA": "America/Los_Angeles", "CO": "America/Denver",
    "CT": "America/New_York", "DC": "America/New_York", "DE": "America/New_York", "GA": "America/New_York", "HI": "Pacific/Honolulu",
    "IA": "America/Chicago", "IL": "America/Chicago", "LA": "America/Chicago", "MA": "America/New_York", "MD": "America/New_York",
    "ME": "America/New_York", "MN": "America/Chicago", "MO": "America/Chicago", "MS": "America/Chicago", "MT": "America/Denver",
    "NC": "America/New_York", "NH": "America/New_York", "NJ": "America/New_York", "NM": "America/Denver", "NV": "America/Los_Angeles",
    "NY": "America/New_York", "OH": "America/New_York", "OK": "America/Chicago", "PA": "America/New_York", "RI": "America/New_York",
    "SC": "America/New_York", "UT": "America/Denver", "VA": "America/New_York", "VT": "America/New_York", "WA": "America/Los_Angeles",
    "WI": "America/Chicago", "WV": "America/New_York", "WY": "America/Denver", "PR": "America/Puerto_Rico", "VI": "America/St_Thomas",
    "GU": "Pacific/Guam", "MP": "Pacific/Saipan", "AS": "Pacific/Pago_Pago"}
def tz_for(st, lat, lon):
    E, C, M, P = "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"
    if lat is None or lon is None: return TZ_STATE.get(st, "")
    if st == "AK": return "America/Adak" if lon < -169.5 else "America/Anchorage"
    if st == "FL": return C if lon < -85.0 and lat > 29.6 else E
    if st == "IN": return C if lon < -86.8 and (lat > 41.0 or lat < 38.4) else E
    if st == "KY": return C if lon < -85.9 else E
    if st == "TN": return E if lon > -85.1 else C
    if st == "MI": return C if lon < -87.5 and lat > 45.4 else E
    if st == "TX": return M if lon < -104.9 else C
    if st == "KS": return M if lon < -101.5 else C
    if st == "NE": return M if lon < -101.0 else C
    if st == "SD": return M if lon < -100.4 else C
    if st == "ND": return M if lon < -101.0 and lat < 47.4 else C
    if st == "ID": return P if lat > 45.6 else M
    if st == "OR": return M if lon > -117.7 and lat < 44.5 else P
    return TZ_STATE.get(st, "")

def add_tower(zbytes, apts):
    """Tower name and hours, approach/departure call, ATIS and ATC remarks from the NASR ATC file; time zone for each airport."""
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    for r in rows(z, "ATC_BASE.csv"):
        a = apts.get(r["FACILITY_ID"])
        if a is None or r["SITE_TYPE_CODE"] != "A": continue
        t = {"ft": r["FACILITY_TYPE"].strip(), "c": r["TWR_CALL"].strip(), "h": r["TWR_HRS"].strip(),
             "ap": r["PRIMARY_APCH_RADIO_CALL"].strip(), "dp": r["PRIMARY_DEP_RADIO_CALL"].strip()}
        a["twr"] = {k: v for k, v in t.items() if v}
    for r in rows(z, "ATC_ATIS.csv"):
        a = apts.get(r["FACILITY_ID"])
        if a is not None and "twr" in a: a["twr"].setdefault("atis", []).append([x.strip() for x in (r["DESCRIPTION"], r["ATIS_HRS"], r["ATIS_PHONE_NO"])])
    for r in rows(z, "ATC_RMK.csv"):
        a = apts.get(r["FACILITY_ID"])
        if a is not None and "twr" in a and r["REMARK"].strip(): a["twr"].setdefault("rk", []).append(r["REMARK"].strip())

def add_comms(frq_bytes, awos_bytes, apts):
    """ATIS, ASOS/AWOS, tower, ground, clearance and CTAF frequencies (NASR FRQ file) and weather phone numbers (NASR AWOS file)."""
    z = zipfile.ZipFile(io.BytesIO(frq_bytes))
    for r in rows(z, "FRQ.csv"):
        a = apts.get(r["SERVICED_FACILITY"])
        if a is None: continue
        f, use, ft, sec = r["FREQ"].strip(), r["FREQ_USE"].strip().upper(), r["FACILITY_TYPE"].strip(), r["SECTORIZATION"].strip()
        if not f: continue
        c = a.setdefault("cm", {})
        if ft == "ASOS_AWOS": c.setdefault("wx", []).append([r["SERVICED_SITE_TYPE"].strip(), f]); continue
        k = "atis" if "ATIS" in use else "ctaf" if use == "CTAF" else "twr" if use.startswith("LCL") else "gnd" if use.startswith("GND") else "cd" if use.startswith("CD") else "apch" if use.startswith("APCH") else None
        if k and [f, sec] not in c.setdefault(k, []): c[k].append([f, sec])
    if awos_bytes:
        z = zipfile.ZipFile(io.BytesIO(awos_bytes))
        for r in rows(z, "AWOS.csv"):
            a = apts.get(r["ASOS_AWOS_ID"])
            if a is not None and r["SITE_TYPE_CODE"].strip() == "A" and r["PHONE_NO"].strip():
                a.setdefault("cm", {})["wph"] = [r["ASOS_AWOS_TYPE"].strip(), r["PHONE_NO"].strip()]

def add_tz(z, apts):
    for r in rows(z, "APT_BASE.csv"):
        a = apts.get(r["ARPT_ID"])
        if a is not None and r["SITE_TYPE_CODE"] == "A": a["tz"] = tz_for(r["STATE_CODE"].strip(), num(r["LAT_DECIMAL"]), num(r["LONG_DECIMAL"]))

GAC = "https://ga-customs.com"
def _gac_page(path):
    """One ga-customs.com page as text, with the Next.js payload's escaped quotes undone."""
    return get(GAC + path).decode("utf-8", "ignore").replace('\\"', '"').replace("\\\\", "\\")
def _gac_objs(t, key):
    """Every JSON object in the page payload that starts with "key":."""
    dec = json.JSONDecoder()
    for m in re.finditer(r'\{"' + key + '":', t):
        try: yield dec.raw_decode(t, m.start())[0]
        except ValueError: continue
def _gac_s(v):
    # React's payload writes a string that starts with "$" as "$$" ("$$50-$550")
    return v[1:] if isinstance(v, str) and v.startswith("$$") else v
def add_gacustoms(apts):
    """CBP service details from ga-customs.com (a directory built from CBP fact sheets). Skipped quietly if the site can't be read.
    Since late 2026 the site lists its airports on one page per state (/airports/<state>); the home page no longer carries them all."""
    try:
        states = sorted(set(re.findall(r'href="(/airports/[a-z-]+)"', _gac_page("/airports"))))
    except Exception as e:
        print("ga-customs.com not read:", e); return
    n, seen = 0, set()
    for sp in states:
        try: t = _gac_page(sp)
        except Exception as e:
            print("ga-customs.com", sp, "not read:", e); continue
        for o in _gac_objs(t, "code"):
            if "faa_code" not in o or not o.get("path"): continue
            lid = o.get("faa_code") or ""
            a = apts.get(lid) or apts.get((o.get("code") or "")[1:])
            if a is None or lid in seen: continue
            seen.add(lid)
            g = {"u": GAC + o["path"], "sh": o.get("service"), "oh": o.get("office"), "uf": o.get("user_fee_label"), "pk": o.get("parking"),
                 "st": o.get("availability"), "nt": o.get("notice"), "fe": _gac_s(o.get("fee_summary_label")), "ah": _gac_s(o.get("after_hours_fee_text")),
                 "pc": o.get("port_classification_label")}
            a["gc"] = {k: v for k, v in g.items() if v and v != "Unknown"}; n += 1
    print("ga-customs.com airports matched:", n, "from", len(states), "state pages")
    if states and n == 0: print("::warning::ga-customs.com matched 0 airports: its page format may have changed again")

# ---- IFR alternate minimums: the FAA's regional "Alternate Minimums" pages (d-TPP), read with pdfplumber ----
SUP=str.maketrans("0123456789","⁰¹²³⁴⁵⁶⁷⁸⁹")
def parse_altmins(path):
    import pdfplumber
    out={}
    cur=None;city=None;pend=[]
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            ws=[w for w in pg.extract_words(extra_attrs=["size","upright"], x_tolerance=1.5) if w["upright"]]
            names=[w for w in ws if w['text']=='NAME']
            if not names: continue
            split=names[1]['x0']-3 if len(names)>1 else pg.width/2
            top0=max(w['bottom'] for w in names)
            for col in (0,1):
                cw=[w for w in ws if (w['x0']<split)==(col==0) and w['top']>top0+1 and w['size']>3.5]
                lines=[]
                for w in sorted(cw,key=lambda w:(w['top'],w['x0'])):
                    l=next((l for l in lines if abs(l['top']-w['top'])<1.6),None)
                    if l is None: l={'top':w['top'],'w':[],'big':False}; lines.append(l)
                    l['w'].append(w)
                    if w['size']>7.6: l['big']=True
                lines.sort(key=lambda l:l['top'])
                for l in lines:
                    s=""
                    for w in sorted(l['w'],key=lambda w:w['x0']):
                        if w['size']<5.5 and re.fullmatch(r"\d+",w['text']): s+=w['text'].translate(SUP)
                        else: s+=(" " if s and not s.endswith(("¹","²","³","⁴","⁵","⁶","⁷","⁸","⁹","⁰")) or (s and w['x0']-0 and s[-1:].isalnum()) else (" " if s else ""))+w['text']
                    s=re.sub(r"\s*[.…][.….\s]{2,}\s*"," … ",s); s=re.sub(r"\s+"," ",s).strip()
                    if re.fullmatch(r"\d{1,2} [A-Z]{3} \d{4} to \d{1,2} [A-Z]{3} \d{4}",s) or re.fullmatch(r"[A-Z]{1,3}-\d+",s) or not s: continue
                    s=re.sub(r"^(\d)(?=[A-Z]{2})",lambda m:m.group(1).translate(SUP)+" ",s)
                    s=s.replace("⁰","")
                    s=re.sub(r"(?<=\.)[¹²³⁴⁵⁶⁷⁸⁹]+","",s); s=re.sub(r"^[A-Z](?=[¹²³⁴⁵⁶⁷⁸⁹])","",s); s=re.sub(r"\s[A-Z]$","",s)
                    s=re.sub(r"^[¹²³⁴⁵⁶⁷⁸⁹]+(?=[¹²³⁴⁵⁶⁷⁸⁹]\s)","",s)
                    if re.match(r"^[¹²³⁴⁵⁶⁷⁸⁹]\s",s) and not re.search(r"\d-\d|\bNA\b|Cat\b|\d,",s[2:]): s=s[2:]
                    s=s.strip()
                    core=re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹\s]","",s)
                    if not core or re.fullmatch(r"[A-Za-z]",core) or re.fullmatch(r"ALTERNATEMINS|\d{5}|[A-Z]{1,2}\d{1,2}",core): continue
                    if l['big']: city=re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]","",s).strip(); cur=None; pend=[]; continue
                    m=re.search(r"\(([A-Z0-9]{3,4})\)",s)
                    if m and "…" in s and m.group(1) not in ("GPS","RNP","DME","LOC","VOR","NDB"):
                        if cur is not None:
                            while cur['lines'] and re.fullmatch(r"[A-Z0-9 /'’\-&.]+",cur['lines'][-1]) and not re.match(r"(VOR|NDB|LDA|GPS|RNAV|RADAR|TACAN|LOC|ILS|SDF|COPTER|ASR|PAR|GLS)\b",cur['lines'][-1]):
                                pend.insert(0,cur['lines'].pop())
                        cur={'city':city,'name':re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]","",re.sub(r"^(?:\S{1,2}\s+)+","",re.sub(r"([-/]) ",r"\1"," ".join(pend+[s[:s.index("(")].strip()])))).strip(),'lines':[s[s.index("…"):].lstrip("… ").strip()]}
                        out[m.group(1)]=cur; pend=[]; continue
                    if cur is None: pend.append(s)
                    else: cur['lines'].append(s)
    return out

def add_altmins(apts, tppcyc):
    try:
        import pdfplumber  # noqa: F401
    except ImportError:
        print("pdfplumber not installed; alternate minimums skipped"); return
    pdfs = sorted({a["altp"] for a in apts.values() if a.get("altp")}); n = 0
    for p in pdfs:
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{p}")); f.flush()
                for lid, v in parse_altmins(f.name).items():
                    if lid in apts and v["lines"]: apts[lid]["alt"] = v["lines"]; n += 1
        except Exception as e:
            print("alternate minimums", p, "skipped:", e)
    print("alternate minimums entries:", n)

# ---- takeoff minimums and (obstacle) departure procedures, and hot spots: text from the d-TPP volume pages ----
def _pdf_lines(pg, x0=None, x1=None, tol=1.8, words=None):
    ws = [w for w in (words if words is not None else pg.extract_words(extra_attrs=["size", "upright"], x_tolerance=1.5)) if w["upright"] and w["size"] > 3.5
          and (x0 is None or w["x0"] >= x0) and (x1 is None or w["x0"] < x1)]
    lines = []
    for w in sorted(ws, key=lambda w: (w["top"], w["x0"])):
        l = next((l for l in lines if abs(l["top"] - w["top"]) < tol), None)
        if l is None: l = {"top": w["top"], "w": [], "size": 0}; lines.append(l)
        l["w"].append(w); l["size"] = max(l["size"], w["size"])
    lines.sort(key=lambda l: l["top"])
    for l in lines: l["t"] = re.sub(r"\s+", " ", " ".join(w["text"] for w in sorted(l["w"], key=lambda w: w["x0"]))).strip()
    return [l for l in lines if l["t"]]

FOOT = re.compile(r"^(\d{1,2} [A-Z]{3} \d{4} to \d{1,2} [A-Z]{3} \d{4}\s*)+$|^\(?\d{5}\)?(\s+\(?\d{5}\)?)*$|^[A-Z]{2}-\d+$|^TAKEOFF MINIMUMS AND \(OBSTACLE\)|^TAKEOFF MINS$|^[A-Z]\d{0,2}$")
def _join(L): return re.sub(r"(\w)- (\w)", r"\1-\2", re.sub(r"(?<=[a-z])- (?=[a-z])", "", re.sub(r"\s+", " ", " ".join(L)))).strip()

REV = re.compile(r"^(ORIG|AMDT)(-?[A-Z0-9]{1,3})?\b")
def parse_tomins(path):
    """Takeoff minimums pages (d-TPP {vol}TO.PDF). Checked on the real 2613 cycle PDFs (2026-12-24): every page is ONE
    column, 387 pt wide: 8 pt airport lines ('CITY, ST' and 'AIRPORT NAME (ID)', in either order, '(CON'T)' on later
    pages), 7 pt section headers + ORIG/AMDT revision lines, 6 pt subheads (DEPARTURE PROCEDURE: ...) and items, one
    item per line, long items wrapping onto the next line. The cycle/volume stamps are single characters printed down
    both margins (x < 14 and x > 368). Earlier versions split each page into two columns at a word gap, which cut
    lines in half and scrambled the obstacle notes (obstacle heights apart from their obstacles, stray 'MSL.').
    Output: one line per item, '\n' between lines."""
    import pdfplumber
    out, cur = {}, None
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            H = pg.height
            ws = [w for w in pg.extract_words(extra_attrs=["size", "upright"], x_tolerance=1.5)
                  if w["upright"] and w["size"] > 3.5 and 14 <= w["x0"] < 368 and 30 < w["top"] < H - 40]
            rows = []
            for w in sorted(ws, key=lambda w: (w["top"], w["x0"])):
                r = rows[-1] if rows and abs(rows[-1]["top"] - w["top"]) < 2.2 else None
                if r is None: r = {"top": w["top"], "w": []}; rows.append(r)
                r["w"].append(w)
            prev_body = False
            for r in rows:
                R = sorted(r["w"], key=lambda w: w["x0"]); t = re.sub(r"\s+", " ", " ".join(w["text"] for w in R)).strip()
                size = max(w["size"] for w in R)
                if not t: continue
                if size >= 7.6:   # airport lines (8 pt) and the volume title (9-10 pt)
                    m = re.search(r"\(([A-Z0-9]{3,4})\)(?:\s*\(CON['’]T\))?\s*$", t)
                    if size < 8.6 and m:
                        lid = m.group(1)
                        cur = out[lid] if "CON" in t[m.start():] and lid in out else out.setdefault(lid, [])
                    elif size >= 8.6: cur = None
                    prev_body = False; continue
                if cur is None: continue
                if re.fullmatch(r"CON['’]T|\(?\d{5}\)?|[A-Z]{2}-\d+|L\d{1,3}|TAKEOFF MINS", t): continue
                if REV.match(t) and re.search(r"\d{1,2}[A-Z]{3}\d{2}", t): continue
                if t.startswith("TAKEOFF MINIMUMS AND (OBSTACLE)"): prev_body = False; continue
                head = size >= 6.6 or re.fullmatch(r"[A-Z][A-Z ()/]+:", t)
                if head: cur.append(t); prev_body = False; continue
                if prev_body and cur and (not re.search(r"[.:…]$", cur[-1]) or (t[:1].islower() and not re.search(r"(…|\.\.\.)$", cur[-1]))):
                    cur[-1] = re.sub(r"(?<=[a-z])- (?=[a-z])", "", cur[-1] + " " + t)
                else: cur.append(t)
                prev_body = True
    res = {}
    for lid, L in out.items():
        txt = "\n".join(L).strip()
        if len(txt) > 24000: txt = txt[:txt.rfind("\n", 0, 24000)] + "\n(More obstacle notes in the FAA PDF.)"
        if re.search(r"TAKEOFF MIN|DEPARTURE PROCEDURE|OBSTACLE NOTES|NOTE:|DIVERSE VECTOR", txt): res[lid] = txt
    return res

def add_tomins(apts, tppcyc, top):
    try:
        import pdfplumber  # noqa: F401
    except ImportError:
        print("pdfplumber not installed; takeoff minimums skipped"); return
    n = 0
    # Alaska, Pacific and Caribbean pages print the ICAO id (PANC, PHNL, TJSJ): map it back through each airport's ICAO id (audit 2027-01-01: 0 of 54 AK, 0 of 14 HI had takeoff minimums)
    icao = {a.get("i"): k for k, a in apts.items() if a.get("i")}
    for p in sorted(set(v for v in top.values() if not v.upper().startswith("DELETED"))):
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{p}")); f.flush()
                for lid, v in parse_tomins(f.name).items():
                    k = lid if lid in apts else lid[1:] if len(lid) == 4 and lid[0] == "K" and lid[1:] in apts else icao.get(lid)  # military entries print the ICAO id (KSLI)
                    if k: apts[k]["to"] = v; n += 1
        except Exception as e:
            print("takeoff minimums", p, "skipped:", e)
    print("takeoff minimums entries:", n)

HS_VOLS = [f"{r}{i}" for r, k in (("NE", 4), ("SE", 4), ("SC", 5), ("NC", 3), ("EC", 3), ("SW", 4), ("NW", 2)) for i in range(1, k + 1)] + ["AK", "PAC"]  # AK/HI are one file each (AKHOTSPOT.PDF, PACHOTSPOT.PDF)
HS_PAGE = {}  # airport id -> page number in the volume PDF, filled by parse_hotspots
def parse_hotspots(path):
    """Hot spot pages: 'CITY, ST' / 'AIRPORT NAME (ID)' at the left, 'HS n description' beside or below it."""
    import pdfplumber
    out, cur, hs, mode, pend = {}, None, None, None, []
    HS_PAGE.clear()
    with pdfplumber.open(path) as pdf:
        for pno, pg in enumerate(pdf.pages, 1):
            ws = [w for w in pg.extract_words(x_tolerance=1.5) if w.get("upright", True)]
            bad = [l["top"] for l in _pdf_lines(pg) if FOOT.match(l["t"])]
            hx = [w["x0"] for i, w in enumerate(ws[:-1]) if w["text"] == "HS" and re.fullmatch(r"\d{1,2}", ws[i + 1]["text"])]
            split = min(hx) - 2 if hx else None
            two = bool(split and split > 60)
            left = _pdf_lines(pg, None, split) if two else []
            right = _pdf_lines(pg, split, None) if two else _pdf_lines(pg)
            rows = sorted([(l["top"], 0, l["t"]) for l in left] + [(l["top"], 1, l["t"]) for l in right])
            for top, side, t in rows:
                if any(abs(top - b) < 1.8 for b in bad) or FOOT.match(t): continue
                if re.fullmatch(r"[A-Z][A-Z .'/\-]+, ?[A-Z]{2}", t): mode, pend, hs, cur = "name", [], None, None; continue
                h = re.match(r"^HS ?(\d{1,2})\b[\s.:-]*(.*)$", t)
                if mode == "name":
                    m = None if h else re.search(r"\(([A-Z0-9]{3,4})\)", t)
                    if m:
                        cur = out.setdefault(m.group(1), []); HS_PAGE.setdefault(m.group(1), pno); cur.extend(pend); pend = []; mode = None; t = t[m.end():].strip()
                        if not t: continue
                        h = re.match(r"^HS ?(\d{1,2})\b[\s.:-]*(.*)$", t)
                    elif h: hs = [int(h.group(1)), [h.group(2)]]; pend.append(hs); continue
                    elif side == 0 or not two:
                        if not hs: continue
                if h: hs = [int(h.group(1)), [h.group(2)]]; (cur if cur is not None else pend).append(hs); continue
                if hs and (side == 1 or not two): hs[1].append(t)
    return {k: [[n, _join(L)] for n, L in v if _join(L)] for k, v in out.items() if v}

def add_hotspots(apts, tppcyc):
    try:
        import pdfplumber  # noqa: F401
    except ImportError:
        print("pdfplumber not installed; hot spots skipped"); return
    n = 0
    for v in HS_VOLS:
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{v}HOTSPOT.PDF")); f.flush()
                for lid, L in parse_hotspots(f.name).items():
                    if lid in apts: apts[lid]["hs"] = L; apts[lid]["hsv"] = [v, HS_PAGE.get(lid, 1)]; n += 1
        except Exception as e:
            print("hot spots", v, "skipped:", e)
    print("airports with hot spots:", n)

# ---- outside the U.S.: OurAirports (public domain) for positions, runways and frequencies; written to world.js ----
OA = "https://davidmegginson.github.io/ourairports-data/"
rnd = lambda v: None if v is None else round(v, 5)
PAVED = re.compile(r"ASP|CON|PEM|BIT|TAR|PAV|MAC|BRI|COP", re.I)
def build_world(fetch=None):
    fetch = fetch or (lambda n: get(OA + n))
    rd = lambda n: csv.DictReader(io.StringIO(fetch(n).decode("utf-8", "ignore")))
    keep = {}
    for r in rd("airports.csv"):
        if r["iso_country"] == "US" or r["type"] not in ("large_airport", "medium_airport", "small_airport"): continue
        icao = (r["icao_code"] or r["gps_code"] or "").strip()
        if not re.fullmatch(r"[A-Z]{4}", icao): continue
        keep[r["ident"]] = {"k": icao, "n": r["name"], "c": r["municipality"], "s": r["iso_country"], "e": num(r["elevation_ft"]),
                            "i": r["iata_code"].strip(), "la": rnd(num(r["latitude_deg"])), "lo": rnd(num(r["longitude_deg"])), "r": [], "f": []}
    for r in rd("runways.csv"):
        a = keep.get(r["airport_ident"])
        if a is None or r["closed"] == "1": continue
        L = num(r["length_ft"])
        if not L: continue
        pt = lambda p: [r[p + "_ident"].strip(), rnd(num(r[p + "_latitude_deg"])), rnd(num(r[p + "_longitude_deg"]))]
        a["r"].append([f'{r["le_ident"].strip()}/{r["he_ident"].strip()}'.strip("/"), int(L), int(num(r["width_ft"]) or 0), r["surface"].strip().upper()[:12], 1 if r["lighted"] == "1" else 0, pt("le"), pt("he")])
    for r in rd("airport-frequencies.csv"):
        a = keep.get(r["airport_ident"])
        if a is not None and r["type"].strip().upper() in ("TWR", "GND", "ATIS", "APP", "DEP", "CTAF", "UNIC", "AFIS", "TOWER", "CLD", "DEL", "A/D", "RDO"):
            a["f"].append([r["type"].strip().upper(), r["frequency_mhz"].strip(), r["description"].strip()[:30]])
    out = {}
    for a in keep.values():
        if not any(x[1] >= 3000 and PAVED.search(x[3] or "") for x in a["r"]): continue
        out[a.pop("k")] = a
    iata = {a["i"]: k for k, a in out.items() if a["i"]}
    with open(os.path.join(HERE, "world.js"), "w") as f:
        f.write("window.G5W=" + json.dumps({"apts": out, "iata": iata}, separators=(",", ":")) + ";\n")
    print("world airports:", len(out))

def add_checks(z, apts):
    """Extra data for the quick checks: per runway end approach/obstacle data, airport ARFF/customs/attendance, and keyword remarks."""
    keep = {(lid, x[0]) for lid, a in apts.items() for x in a["r"]}
    for r in rows(z, "APT_RWY_END.csv"):
        lid = r["ARPT_ID"]
        if (lid, r["RWY_ID"]) not in keep: continue
        v = lambda k: r[k].strip()
        n = lambda k: (lambda x: int(x) if x is not None and x == int(x) else x)(num(r[k]))
        e = [v("ILS_TYPE"), v("APCH_LGT_SYSTEM_CODE"), v("VGSI_CODE"), n("VISUAL_GLIDE_PATH_ANGLE"), n("THR_CROSSING_HGT"),
             v("RWY_VISUAL_RANGE_EQUIP_CODE"), v("RWY_END_LGTS_FLAG"), v("CNTRLN_LGTS_AVBL_FLAG"), v("TDZ_LGT_AVBL_FLAG"),
             v("OBSTN_TYPE"), v("OBSTN_MRKD_CODE"), n("OBSTN_HGT"), n("DIST_FROM_THR"), n("CNTRLN_OFFSET"), v("CNTRLN_DIR_CODE"),
             v("FAR_PART_77_CODE"), n("OBSTN_CLNC_SLOPE"), v("RIGHT_HAND_TRAFFIC_PAT_FLAG"), n("DISPLACED_THR_LEN")]
        while e and e[-1] in (None, ""): e.pop()
        apts[lid].setdefault("x", {})[r["RWY_END_ID"]] = e
    for r in rows(z, "APT_BASE.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a or r["SITE_TYPE_CODE"] != "A": continue
        b = {"arff": r["FAR_139_TYPE_CODE"].strip(), "arffd": r["ARFF_CERT_TYPE_DATE"].strip(), "uf": r["USER_FEE_FLAG"].strip(),
             "lf": r["LNDG_FEE_FLAG"].strip(), "ox": (r["BOTTLED_OXY_TYPE"].strip() or r["BULK_OXY_TYPE"].strip()), "nf": r["NOTAM_ID"].strip(),
             "hg": r["TRNS_STRG_HGR_FLAG"].strip(), "td": r["TRNS_STRG_TIE_FLAG"].strip(), "afr": r["AIRFRAME_REPAIR_SER_CODE"].strip(),
             "ppr": r["PWR_PLANT_REPAIR_SER"].strip(), "os": r["OTHER_SERVICES"].strip(), "cf": r["CONTR_FUEL_AVBL"].strip()}
        if b["nf"] == r["ARPT_ID"]: b["nf"] = ""
        a["b"] = {k: v for k, v in b.items() if v}
    for r in rows(z, "APT_ATT.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a or r["SITE_TYPE_CODE"] != "A": continue
        a.setdefault("b", {}).setdefault("att", []).append([r["MONTH"].strip(), r["DAY"].strip(), r["HOUR"].strip()])
    for r in rows(z, "APT_RMK.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        t = r["REMARK"].strip()
        el = r.get("ELEMENT", "").strip()
        tt = (("RWY " if "/" in el or el[:1].isdigit() else "") + el + ": " + t) if el and not el.startswith("H") else t
        # sourced pilot brief (Steven picked F1/P1/P2, 2026-12-16): every Chart Supplement remark, word for word, kept in brief.json + shards
        if t and [el, t] not in a.setdefault("brk", []): a["brk"].append([el, t])
        # landing fee (Steven 2026-12-16): the NASR yes/no flag (b.lf) is stale at some fields (KVNY says N, its remark says LDG FEES), so a remark that names a landing fee counts too
        if re.search(r"\b(?:LDG|LNDG|LANDING) FEES?\b", t, re.I): a.setdefault("b", {})["lfr"] = "Y"
        for k, rx in RMK_SETS.items():
            if rx.search(t) and tt not in a.setdefault(k, []): a[k].append(tt)
    for a in apts.values():
        for k in RMK_SETS:
            if k in a and not a[k]: del a[k]

def add_grooving(z, apts):
    """Runway surface treatment (grooved, PFC, etc.) and remarks that mention grooving."""
    for r in rows(z, "APT_RWY.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        c = r["TREATMENT_CODE"].strip()
        a.setdefault("tr", {})[r["RWY_ID"]] = c or "NONE"
    for r in rows(z, "APT_RMK.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        t = r["REMARK"].strip()
        if GRV_RE.search(t):
            el = r.get("ELEMENT", "").strip()
            t = (("RWY " if "/" in el or el[:1].isdigit() else "") + el + ": " + t) if el else t
            if t not in a.setdefault("gr", []): a["gr"].append(t)

def add_lighting(z, apts):
    """Runway edge lights, approach lights per end, and any remark that mentions LED lighting."""
    for r in rows(z, "APT_RWY.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        e = EDGE.get(r["RWY_LGT_CODE"].strip())
        if e: a.setdefault("lt", {}).setdefault(r["RWY_ID"], [e, {}])[0] = e
    for r in rows(z, "APT_RWY_END.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        als = r["APCH_LGT_SYSTEM_CODE"].strip()
        if als: a.setdefault("lt", {}).setdefault(r["RWY_ID"], ["", {}])[1][r["RWY_END_ID"]] = als
    for r in rows(z, "APT_RMK.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        t = r["REMARK"].strip()
        if LED_RE.search(t):
            el = r.get("ELEMENT", "").strip()
            t = (("RWY " if "/" in el or el[:1].isdigit() else "") + el + ": " + t) if el else t
            if t not in a.setdefault("led", []): a["led"].append(t)
    for a in apts.values():
        if "lt" in a: a["lt"] = [[k, v[0], v[1]] for k, v in a["lt"].items()]

# ---- approach minimums read from the plates (see plate_mins.py); cached by plate + amendment so only changed plates are re-read ----
MINS_PV = "8"  # 8: self-check fixes (Cat A leading digit, exact RVR match, category order, plausibility) 2026-12-31. 7: plate circling notes (cn) read from the full plate text (Steven 2026-12-13). 6: circling rows also carry x:1 when the plate has the expanded-circling boxed C (Steven 2026-12-13)
#  # 5: also keeps the plate's missed approach descent note ("md"), so every plate is read again once
MD_NOTES = {}  # LID -> plate -> note text, written into procs.js by add_procs
_MD_RE = re.compile(r"[^.]{0,160}\b(?:MISSED APPROACH|MISSED APCH)\b[^.]{0,160}\bDESCEN[DT](?!\s*ANGLE)[^.]{0,120}\.?|[^.]{0,160}\bDESCEN[DT](?!\s*ANGLE)[^.]{0,160}\b(?:MISSED APPROACH|MISSED APCH)\b[^.]{0,120}\.?", re.I)
def missed_descent_note(tx):
    """The plate note that warns a missed approach may need a descent (e.g. "early missed approach may require descent"); "" if none.
    Wording varies by plate, so any sentence with both "missed approach" and "descend/descent" counts (Steven picked T1 + T4, 2026-12-12)."""
    t = re.sub(r"\s+", " ", tx or "")
    m = _MD_RE.search(t)
    return re.sub(r"^(?:\W|NOTES?\b:?)+", "", m.group(0), flags=re.I).strip()[:300] if m else ""
# ---- circling notes on the plate (Steven 2026-12-13, "implement as recommended"): the local circling rules that FAA prints on the plate.
# FAA wording seen on plates: "Circling NA northeast of Rwy 13-31." (SUN), "Circling NA for Cat C southwest of Rwy 15-33." (ASE),
# "Circling NA for Cats C and D north of Rwy 7-25." (SBA), "Circling Rwy 16L NA at night." (VNY), "Procedure NA at night." (SUN, ASE).
# Output per plate: {"t": [sentences as printed], "s": [[dir, rwy, rwy, cats, night]], "r": [[rwy, cats, night]], "a": [cats, night], "pn": 1}
#   s = no circling on that side of the runway line; r = no circling to that runway; a = no circling at all; pn = whole procedure NA at night.
#   cats "" = every category; night 1 = only at night. Anything not understood stays in "t" so the page can still show it.
_CN_DIR = r"(north(?:east|west)?|south(?:east|west)?|east|west|NE|NW|SE|SW|N|S|E|W)"
_CN_RWY = r"(\d{1,2}[LRC]?)"
_CN_SENT = re.compile(r"[^.]*?\bCircling\b[^.]*?\bN/?A\b[^.]*\.?|[^.]*?\bN/?A\b[^.]*?\bCircling\b[^.]*\.?|[^.]*?\bProcedure\s+N/?A\s+at\s+night\b[^.]*\.?", re.I)
_CN_DABR = {"NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW"}
def _cn_cats(t):
    m = re.search(r"\bfor\s+(?:Cat(?:egor(?:y|ies))?s?\.?)\s*([A-E](?:\s*(?:,|and|&|/|-|or)\s*[A-E])*)", t, re.I)
    if not m: return ""
    c = re.findall(r"\b[A-E]\b", re.sub(r"\b(?:and|or)\b", " ", m.group(1), flags=re.I).upper())
    if "-" in m.group(1) and len(c) == 2: c = [chr(x) for x in range(ord(c[0]), ord(c[1]) + 1)]
    return "".join(sorted(set(c)))
def circ_notes(tx):
    t = re.sub(r"-\s*\n\s*", "-", tx or ""); t = re.sub(r"\s+", " ", t)
    out = {"t": [], "s": [], "r": [], "a": None}
    for m in _CN_SENT.finditer(t):
        sn = re.sub(r"^(?:\W|NOTES?\b:?)+", "", m.group(0)).strip()
        if not sn or len(sn) > 260 or re.search(r"\bhelicopter|visibility reduction|altimeter setting|\barrivals?\b|\bvia\b|\bV\d{2,3}\b", sn, re.I): continue
        if sn in out["t"]: continue
        night = 1 if re.search(r"\bnight\b", sn, re.I) else 0
        if re.match(r"Procedure\s+N/?A\s+at\s+night", sn, re.I) and not re.search(r"circling", sn, re.I):
            out["pn"] = 1; out["t"].append(sn); continue
        if not re.search(r"circling", sn, re.I): continue
        cats = _cn_cats(sn); got = False
        for d, a, b in re.findall(_CN_DIR + r"\s+of\s+(?:Rwys?|Runways?)\s*" + _CN_RWY + r"\s*[-/]\s*" + _CN_RWY, sn, re.I):
            out["s"].append([_CN_DABR.get(d.upper(), d.upper()), a.lstrip("0") or "0", b.lstrip("0") or "0", cats, night]); got = True
        rm = re.search(r"Circling\s+(?:to\s+)?(?:Rwys?|Runways?)\s+((?:[\dLRC,/&\s]|and\b)+?)\s+N/?A|Circling\s+N/?A\s+(?:to|for)\s+(?:Rwys?|Runways?)\s+((?:[\dLRC,/&\s]|and\b)+)", sn, re.I)
        if rm and not got:
            for rw in re.findall(r"\d{1,2}[LRC]?(?:\s*/\s*[LRC])*", rm.group(1) or rm.group(2)):
                base = re.match(r"\d{1,2}", rw).group(0).lstrip("0") or "0"
                sides = re.findall(r"[LRC]", rw) or [""]
                for sd in sides: out["r"].append([base + sd, cats, night])
            got = True
        if not got and re.match(r"(?:\W)*Circling\s+N/?A\b(?!\s+(?:north|south|east|west|[NSEW]{1,2}\s+of))", sn, re.I):
            out["a"] = [cats, night]; got = True
        out["t"].append(sn)
    if not out["t"]: return None
    for k in ("s", "r"):
        if not out[k]: del out[k]
    if out["a"] is None: del out["a"]
    return out
def elev_map(z):
    """airport id -> elevations a plate's DA/MDA minus HAT can match: field, runway ends, displaced thresholds, touchdown zones"""
    E = {}
    for r in rows(z, "APT_BASE.csv"):
        v = num(r["ELEV"])
        if v is not None: E.setdefault(r["ARPT_ID"], set()).add(round(v))
    for r in rows(z, "APT_RWY_END.csv"):
        for k in ("RWY_END_ELEV", "DISPLACED_THR_ELEV", "TDZ_ELEV"):
            v = num(r.get(k, ""))
            if v is not None: E.setdefault(r["ARPT_ID"], set()).add(round(v))
    return E

def add_mins(apts, tppcyc, keys, elevs, pdfdir=None):
    import concurrent.futures
    from plate_mins import parse
    cpath = os.path.join(HERE, "mins_cache.json")
    try: cache = json.load(open(cpath))
    except Exception: cache = {}
    todo, out, new = [], {}, {}
    for lid, a in apts.items():
        for name, pdf in a.get("iap", []):
            k, ua = keys.get(pdf, ("", ""))
            key = f"{MINS_PV}|{k}|{','.join(map(str, sorted(elevs.get(lid, ()))))}"
            c = cache.get(pdf)
            if c and c.get("k") == key and not (ua in ("A", "C") and c.get("cy") != tppcyc):
                new[pdf] = c
            else:
                todo.append((lid, pdf, key))
    print(f"approach minimums: {len(todo)} plates to read, {len(new)} from cache")
    tmp = tempfile.mkdtemp()
    def work(t):
        lid, pdf, key = t
        p = os.path.join(pdfdir, pdf) if pdfdir and os.path.exists(os.path.join(pdfdir, pdf)) else None
        if not p:
            p = os.path.join(tmp, pdf)
            for k in range(3):
                try:
                    with open(p, "wb") as f: f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{pdf}"))
                    break
                except Exception: time.sleep(2 * (k + 1))
            else:
                return pdf, None
        try: r = parse(p, elevs.get(lid, ()))
        except Exception: r = None
        alts, ctr, md, tx = [], "", "", ""
        try:
            import pymupdf
            with pymupdf.open(p) as d: tx = " ".join(pg.get_text() for pg in d)
            md = missed_descent_note(tx)
            alts = sorted({int(n) for n in re.findall(r"\b(\d{2,3}00)\b", tx) if 1000 <= int(n) <= 25000})
            cm = re.search(r"MSA([A-Z0-9]{2,5}?)\d{2}NM", re.sub(r"\s+", "", tx))
            ctr = cm.group(1) if cm else ""
        except Exception: pass
        if not pdfdir:
            try: os.remove(p)
            except Exception: pass
        rows_ = [dict({"l": x["l"], "v": [[v["c"], v["m"], v["h"], 1 if v["ok"] else 0] for v in x["v"]]}, **({"x": 1} if x.get("x") else {})) for x in (r or [])]
        cn = None
        try: cn = circ_notes(tx)
        except Exception: cn = None
        return pdf, {"k": key, "cy": tppcyc, "r": rows_, "a": alts, "z": ctr, "md": md, **({"cn": cn} if cn else {})}
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for i, (pdf, res) in enumerate(ex.map(work, todo)):
            if res: new[pdf] = res
            if i % 1000 == 0: print("  ", i, "of", len(todo))
    json.dump(new, open(cpath, "w"), separators=(",", ":"), ensure_ascii=False)
    for lid, a in apts.items():
        m = {pdf: new[pdf]["r"] for _, pdf in a.get("iap", []) if pdf in new}
        if m: out[lid] = m
        for _, pdf in a.get("iap", []):
            if new.get(pdf, {}).get("md"): MD_NOTES.setdefault(lid, {})[pdf] = new[pdf]["md"]
            if new.get(pdf, {}).get("cn"): a.setdefault("cn", {})[pdf] = new[pdf]["cn"]
    print(f"early missed approach descent notes: {sum(len(v) for v in MD_NOTES.values())} plates")
    CN = [c for a in apts.values() for c in a.get("cn", {}).values()]
    print(f"circling notes: {len(CN)} plates at {sum(1 for a in apts.values() if a.get('cn'))} airports; "
          f"{sum(len(c.get('s', [])) for c in CN)} NA sides, {sum(len(c.get('r', [])) for c in CN)} NA runways, {sum(1 for c in CN if c.get('a'))} circling NA, "
          f"{sum(1 for c in CN if c.get('pn'))} procedure NA at night, {sum(1 for c in CN if not (c.get('s') or c.get('r') or c.get('a') or c.get('pn')))} text only")
    nc = sum(1 for v in out.values() for rs in v.values() for x in rs if x["l"] == "CIRCLING")
    nx = sum(1 for v in out.values() for rs in v.values() for x in rs if x.get("x"))
    print(f"expanded circling symbol (boxed C): {nx} of {nc} circling rows")
    # cx: the symbol reader works (enough plates found), so a circling row without x means the standard (pre-2012) area
    G = {"tpp": tppcyc, "apts": out}
    if nc and nx >= max(50, nc * 0.05): G["cx"] = 1
    with open(os.path.join(HERE, "mins.js"), "w") as f:
        f.write("window.G5M=" + json.dumps(G, separators=(",", ":"), ensure_ascii=False) + ";\n")
    print(f"approach minimums: {sum(len(v) for v in out.values())} plates in mins.js")

# ---- SID climb gradients from the TAKEOFF MINIMUMS box on each SID chart (see sid_climb.py; Steven 2026-12-24) ----
# X.sg = [[SID name, first pdf, status, rules]]; status ok / none (no box on the chart) / img (chart text can't be read) / x (download failed).
# rules = [[runways, kind, segments, text]] as sid_climb.parse. Cached in sid_cache.json by pdf, read again when the chart changes (useraction A/C in a new cycle).
SID_PV = "1"
def add_sidclimb(apts, tppcyc, dp):
    import concurrent.futures
    from sid_climb import read_pdf, parse
    cpath = os.path.join(HERE, "sid_cache.json")
    try: cache = json.load(open(cpath))
    except Exception: cache = {}
    new, todo = {}, []
    for lid, L in dp.items():
        if lid not in apts: continue
        for d in L:
            k = "|".join(d["p"]); c = cache.get(k)
            if c and c.get("v") == SID_PV and c.get("st") != "x" and not (d["ua"] in ("A", "C") and c.get("cy") != tppcyc): new[k] = c
            else: todo.append(d)
    print(f"SID climb gradients: {len(todo)} charts to read, {len(new)} from cache")
    tmp = tempfile.mkdtemp()
    def work(d):
        k = "|".join(d["p"]); st, lines = "x", []
        for pdf in d["p"]:
            p = os.path.join(tmp, pdf.replace("/", "_"))
            for i in range(3):
                try:
                    with open(p, "wb") as f: f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{pdf}"))
                    break
                except Exception: time.sleep(2 * (i + 1))
            else: continue
            try: s1, l1 = read_pdf(p)
            except Exception: s1, l1 = "img", []
            try: os.remove(p)
            except Exception: pass
            if s1 == "ok": st, lines = "ok", l1; break
            if s1 == "none" or st == "x": st = s1
        return k, {"v": SID_PV, "cy": tppcyc, "st": st, "r": parse(lines) if lines else []}
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for i, (k, res) in enumerate(ex.map(work, todo)):
            new[k] = res
            if i % 500 == 0: print("  ", i, "of", len(todo))
    json.dump(new, open(cpath, "w"), separators=(",", ":"), ensure_ascii=False)
    from collections import Counter
    C = Counter()
    for lid, L in dp.items():
        if lid not in apts: continue
        out = []
        for d in L:
            c = new.get("|".join(d["p"]))
            if not c: continue
            C[c["st"]] += 1
            out.append([d["n"], d["p"][0], c["st"], c["r"]])
        if out: apts[lid]["sg"] = sorted(out, key=lambda x: x[0])
    print(f"SID climb gradients: {dict(C)} at {sum(1 for a in apts.values() if a.get('sg'))} airports")

# ---- minimum safe altitudes from the FAA CIFP (ARINC 424 airport MSA records), matched to the plates that show them ----
_CIFP = {}
def cifp_open(cyc):
    """The CIFP zip for this cycle, downloaded once and shared by MSAs and procedures."""
    yymmdd = cyc[2:4] + cyc[5:7] + cyc[8:10]
    if yymmdd not in _CIFP:
        _CIFP[yymmdd] = get(f"https://aeronav.faa.gov/Upload_313-d/cifp/CIFP_{yymmdd}.zip")
    zf = zipfile.ZipFile(io.BytesIO(_CIFP[yymmdd]))
    name = next(n for n in zf.namelist() if os.path.basename(n).startswith("FAACIFP"))
    return yymmdd, zf, name

# ---- SIDs, STARs and approaches with their transitions, fixes and navaids, for the NOTAM checker (Steven, 2026-12-10) ----
# ARINC 424 airport procedure records: section P, subsection D (SID), E (STAR), F (approach); primary records only.
# procs.js: window.G5P = {cifp, apts: {LID: {D|E|F: {PROC: {TRANS: "FIX FIX *NAVAID ..."}}}}}, fl, fx; TRANS "" = common route / final segment; "*" marks a recommended navaid.
def _cifp_ll(la, lo):
    try:
        if not la.strip() or not lo.strip(): return None
        a = int(la[1:3]) + int(la[3:5]) / 60 + int(la[5:9]) / 360000
        o = int(lo[1:4]) + int(lo[4:6]) / 60 + int(lo[6:10]) / 360000
        return [round(-a if la[0] == "S" else a, 4), round(-o if lo[0] == "W" else o, 4)]
    except ValueError: return None
def add_procs(apts, cyc):
    """SIDs (D), STARs (E) and approaches (F) per airport: transition -> fixes in flight order; G5P.fl flags (r = RNAV, f = RF legs);
    G5P.fx = fix/navaid positions used by them (a list of candidates per ident; the page takes the one nearest the airport)."""
    yymmdd, zf, name = cifp_open(cyc)
    icao = {(a.get("i") or ("K" + lid)): lid for lid, a in apts.items()}
    P, FL, used = {}, {}, set()
    MA, mstate = {}, {}  # missed approach legs (after the MAP, waypoint description col 43 = "M"), Steven picked MA1/MA3 2026-12-10
    FA, fstate = {}, {}  # highest final-segment altitude from the FAF (col 43 = "F") to the MAP, for the early missed approach check (Steven picked T1 + T4, 2026-12-12)
    for ln in io.TextIOWrapper(zf.open(name), encoding="latin-1"):
        if len(ln) < 60 or ln[0] != "S" or ln[4] != "P" or ln[12] not in "DEF" or ln[38] not in "01": continue
        lid = icao.get(ln[6:10].strip())
        if not lid: continue
        proc, tr = ln[13:19].strip(), ln[20:25].strip()
        if not proc: continue
        fx, nv = ln[29:34].strip(), ln[50:54].strip()
        L = P.setdefault(lid, {}).setdefault(ln[12], {}).setdefault(proc, {}).setdefault(tr, [])
        if fx and fx not in L: L.append(fx); used.add(fx)
        if nv and "*" + nv not in L: L.append("*" + nv)  # recommended navaid: for NOTAM matching, not a point on the path
        if ln[12] == "F" and ln[38] in "01":
            k = (lid, proc, tr)
            if ln[42] == "F": fstate[k] = True
            if fstate.get(k) and not mstate.get(k):  # FAF (or glide slope intercept) and step-down altitudes before the MAP
                for v in (ln[84:89], ln[89:94]):
                    v = v.strip(); a = int(v[2:]) * 100 if v.startswith("FL") and v[2:].isdigit() else int(v) if v.isdigit() else None
                    if a and ln[42] != "M": FA.setdefault(lid, {})[proc] = max(a, FA.get(lid, {}).get(proc, 0))
            if ln[42] == "M": fstate[k] = False; mstate[k] = True; MA.setdefault(lid, {})[proc] = [["MAP", fx]]; used.add(fx) if fx else None
            elif mstate.get(k):
                def _alt(v):
                    v = v.strip(); return int(v[2:]) * 100 if v.startswith("FL") and v[2:].isdigit() else int(v) if v.isdigit() else None
                crs = ln[70:74].strip()
                MA[lid][proc].append([ln[47:49], fx, ln[43].strip(), int(crs) / 10 if crs.isdigit() else None, ln[74:78].strip(), ln[82].strip(), _alt(ln[84:89]), _alt(ln[89:94]), nv])
                if fx: used.add(fx)
                if nv: used.add(nv)
        f = FL.setdefault(lid, {}).setdefault(ln[12], {}).setdefault(proc, set())
        if ln[12] in "DE" and ln[19] in "456": f.add("r")
        if ln[47:49] == "RF": f.add("f")
    FX = {}
    for ln in io.TextIOWrapper(zf.open(name), encoding="latin-1"):
        if len(ln) < 60 or ln[0] != "S": continue
        sec = ln[4:6]
        if sec == "EA" or (ln[4] == "P" and ln[12] == "C"):
            if ln[21] not in "01": continue
            idn, ll = ln[13:18].strip(), _cifp_ll(ln[32:41], ln[41:51])
        elif sec in ("D ", "DB") or (ln[4] == "P" and ln[5] == "N"):
            if ln[21] not in "01": continue
            idn = ln[13:17].strip(); ll = _cifp_ll(ln[32:41], ln[41:51]) or (sec == "D " and _cifp_ll(ln[55:64], ln[64:74]))
        else: continue
        if idn in used and ll:
            c = FX.setdefault(idn, [])
            if not any(abs(c0[0] - ll[0]) < .02 and abs(c0[1] - ll[1]) < .02 for c0 in c): c.append(ll)
    out = {lid: {k: {p: {t: " ".join(v) for t, v in T.items()} for p, T in S.items()} for k, S in A.items()} for lid, A in P.items()}
    fl = {lid: {k: {p: "".join(sorted(v)) for p, v in S.items() if v} for k, S in A.items()} for lid, A in FL.items()}
    with open(os.path.join(HERE, "procs.js"), "w") as f:
        f.write("window.G5P=" + json.dumps({"cifp": yymmdd, "apts": out, "fl": fl, "fx": FX, "ma": MA, "fa": FA}, separators=(",", ":")) + ";\n")
    # mat.js: small missed approach summary for the tricky missed approach tags (Steven picked T1 + T4, 2026-12-12), so the page needn't load procs.js for them.
    # LID -> CIFP approach id -> final missed altitude, or [final, cap altitude, cap fix, 1 if "at or below", highest final approach altitude]; md = plate notes.
    MT = {}
    for lid, P_ in MA.items():
        for proc, L in P_.items():
            legs = L[1:]; al = [l[6] for l in legs if l[6]]
            if not al: continue
            top, cap = max(al), None
            for i, l in enumerate(legs):
                if l[6] and l[5] != "+" and l[6] < top:
                    fx = l[1] or next((q[1] for q in legs[i + 1:] if q[1]), "")
                    cap = [l[6], fx, 1 if l[5] == "-" else 0]; break
            fa = FA.get(lid, {}).get(proc, 0)
            MT.setdefault(lid, {})[proc] = [top] + (cap or [0, "", 0]) + [fa] if cap or fa > top or (fa and fa > (cap or [top])[0]) else top
    with open(os.path.join(HERE, "mat.js"), "w") as f:
        f.write("window.G5MT=" + json.dumps({"cifp": yymmdd, "a": MT, "md": MD_NOTES}, separators=(",", ":")) + ";\n")
    n = sum(len(S) for A in out.values() for S in A.values())
    print(f"procedures: {n} SIDs/STARs/approaches at {len(out)} airports, {len(FX)} fix positions in procs.js")

# ---- special events (Steven picked X1, 2026-12-10): FAA Domestic Notices "Major Sporting, Entertainment, and other Events" + "Airshows" -> events.js ----
DOM_IX = "https://www.faa.gov/air_traffic/publications/domesticnotices/index.html"
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
EV_STOP = set("FAA IFR VFR ATC NAS FBO PPR TMI STMP VIP AND THE FOR ALL ARE NOT EST EDT CST CDT MST MDT PST PDT UTC GMT TFR SID STAR IAP RWY TWY DEP ARR APT USA NAVY ARMY CBP TSA DHS FSS ETA ETD ETE NEW OLD ONE TWO SIX TEN RNAV GPS ILS LOC VOR NDB DME ALS IMC VMC AGL MSL".split())
def _txt(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", h)))).strip()
def ev_dates(t, yr0):
    out = []
    M = r"(january|february|march|april|may|june|july|august|september|october|november|december)"
    for m in re.finditer(M + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*(?:-|–|through|thru|to|until)\s*(?:" + M + r"\.?\s+)?(\d{1,2})(?:st|nd|rd|th)?)?(?:,?\s*(\d{4}))?", t, re.I):
        y = int(m.group(5)) if m.group(5) else yr0
        try:
            a = datetime.date(y, MONTHS[m.group(1).lower()], int(m.group(2))); out.append(a)
            if m.group(4): out.append(datetime.date(y, MONTHS[(m.group(3) or m.group(1)).lower()], int(m.group(4))))
        except ValueError: pass
    return out
EV_STATES = {n.lower(): a for a, n in {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"}.items()}
def add_events(apts):
    ix = get(DOM_IX).decode("utf-8", "ignore")
    # links in the events and airshows sections (fall back to every *_sp.html link)
    secs = re.split(r"(?i)<h[1-4][^>]*>", ix)
    links = []
    for sec in secs:
        head = _txt(sec.split("</h", 1)[0])[:120]
        if re.search(r"(?i)sporting|entertainment|events|airshow", head):
            links += re.findall(r'href="([^"]+?\.html?)"[^>]*>(.*?)</a>', sec, re.I | re.S)
    if not links: links = re.findall(r'href="([^"]*_sp\.html?)"[^>]*>(.*?)</a>', ix, re.I | re.S)
    by_code = {}
    for lid, a in apts.items():
        by_code[lid] = lid
        if a.get("i"): by_code[a["i"]] = lid
    today = datetime.date.today(); EV = []; seen = set()
    for href, lab in links:
        u = urllib.parse.urljoin(DOM_IX, href)
        if u in seen or u.endswith("index.html") or "foreword" in u: continue
        seen.add(u)
        try: t = _txt(get(u).decode("utf-8", "ignore"))
        except Exception as e: print("event notice not read:", u, e); continue
        ds = ev_dates(t, today.year)
        if not ds: continue
        fr, to = min(ds), max(ds)
        if to < today - datetime.timedelta(days=1) or (to - fr).days > 60: continue
        codes = []
        for c in re.findall(r"\(([A-Z0-9]{3,4})\)|\b(K[A-Z]{3})\b|\b([A-Z]{3})\b(?=\s*(?:,|/|\)|and\b))", t):
            c = next(x for x in c if x)
            if c in EV_STOP: continue
            lid = by_code.get(c)
            if lid and lid not in codes: codes.append(lid)
        # also by airport name within the notice's state ("California. Super Bowl ..." lists "Van Nuys, Burbank, ...")
        st = EV_STATES.get(_txt(lab).split(".")[0].strip().lower())
        if st:
            T = t.upper()
            for lid, ap in apts.items():
                if ap.get("s") != st or lid in codes or ap.get("u", "PU") != "PU": continue
                core = re.sub(r"\b(INTL|INTERNATIONAL|MUNI|MUNICIPAL|ARPT|AIRPORT|REGIONAL|RGNL|FIELD|FLD|COUNTY|CO|EXECUTIVE|EXEC|METRO|METROPOLITAN)\b", " ", ap.get("n", "").upper())
                core = re.sub(r"[^A-Z ]", " ", core); core = re.sub(r"\s+", " ", core).strip()
                city = re.sub(r"\s+", " ", re.sub(r"[^A-Z ]", " ", ap.get("c", "").upper())).strip()
                if len(core) >= 5 and re.search(r"\b" + re.escape(core) + r"\b", T): codes.append(lid)
                elif len(city) >= 5 and ap.get("tw", "NON-ATCT") != "NON-ATCT" and re.search(r"\b" + re.escape(city) + r"\b", T): codes.append(lid)
        if not codes: continue
        rsv = bool(re.search(r"(?i)reservation|e-?STMP|slot|PPR|prior permission", t))
        title = _txt(lab) or t[:80]
        EV.append({"t": title[:120], "u": u, "a": codes[:40], "fr": fr.isoformat(), "to": to.isoformat(), "rsv": rsv, "x": t[:400]})
    with open(os.path.join(HERE, "events.js"), "w") as f:
        f.write("window.G5E=" + json.dumps({"asOf": today.isoformat(), "src": DOM_IX, "ev": EV}, separators=(",", ":")) + ";\n")
    print(f"special events: {len(EV)} notices -> events.js")

# ---- daily code7700.com article (Steven picked A1, 2026-12-10): titles + links only, from the site's menu pages -> c7700.js ----
C77 = "https://www.code7700.com/"
def add_c7700():
    home = get(C77).decode("utf-8", "ignore")
    menus = []
    for h in re.findall(r'href="([^"]*menu_[^"]+\.htm)"', home, re.I):
        u = urllib.parse.urljoin(C77, h)
        if u not in menus: menus.append(u)
    A = {}; 
    for mu in menus[:80]:
        try: pg = get(mu).decode("utf-8", "ignore")
        except Exception as e: print("code7700 menu not read:", mu, e); continue
        sec = _txt((re.search(r"(?is)<title>(.*?)</title>", pg) or [None, ""])[1]).replace("Code 7700", "").strip(" -|:") or mu.rsplit("/", 1)[-1]
        for h, lab in re.findall(r'href="([^"#?]+\.htm)"[^>]*>(.*?)</a>', pg, re.I | re.S):
            u = urllib.parse.urljoin(mu, h)
            if not u.startswith(C77) or "/menu_" in u or u.rstrip("/") in (C77.rstrip("/"), C77 + "index.htm"): continue
            t = _txt(lab)
            if len(t) < 4 or len(t) > 140 or u in A: continue
            A[u] = [t, u[len(C77):], sec[:60]]
    L = sorted(A.values(), key=lambda x: x[1])
    if len(L) < 20: raise RuntimeError(f"only {len(L)} articles found")
    with open(os.path.join(HERE, "c7700.js"), "w") as f:
        f.write("window.G5A=" + json.dumps({"asOf": datetime.date.today().isoformat(), "a": L}, separators=(",", ":")) + ";\n")
    print(f"code7700: {len(L)} articles from {len(menus)} menu pages -> c7700.js")

# ---- Code7700 accident case studies (Steven picked S1, 2026-12-12): each case study's fact block -> cases.js ----
# A row: [title, page, year, type, phase, [airports where it happened], [airports the flight was to or from], family].
# Airport keys are the page's own: FAA LID for U.S. airports (data.js), ICAO for the rest (world.js). Unsure matches are left off.
CS_INDEX = C77 + "menu_case_studies.htm"
CS_STOP = {"AIRPORT", "INTERNATIONAL", "INTL", "FIELD", "FLD", "REGIONAL", "RGNL", "MUNICIPAL", "MUNI", "COUNTY", "CO", "AIR", "BASE", "AFB", "THE", "OF", "AND", "EXECUTIVE", "EXEC", "MEMORIAL", "MEML", "AIRFIELD", "AIRPARK", "CITY", "INTERCONTINENTAL", "NATIONAL"}
def _cs_tok(t):
    return [w for w in re.sub(r"[^A-Z0-9 ]", " ", t.upper().replace("-", " ")).split() if len(w) > 1]
def _cs_lines(h):
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<\s*(br|/p|/li|/div|/tr|/h\d|/td|/dd|/dt)\b[^>]*>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    return [re.sub(r"\s+", " ", x).strip() for x in t.split("\n") if x.strip()]
def cs_family(ty):
    u = re.sub(r"GULFSTREAM\s+", "G", re.sub(r"GULFSTREAM\s+(?=G)", "", " " + ty.upper().replace("-", "") + " "))
    if re.search(r"G650|G 650", u): return "g650"
    if re.search(r"\bG(IV|4|300|350|400|450)\b|GIVSP|GIV SP", u): return "giv"
    if re.search(r"\bG(V|5|550)\b|GVSP", u): return "gv"
    if re.search(r"\bG(III|3|1159A)\b", u): return "giii"
    if re.search(r"\bG(II|2|IIB|1159)\b", u): return "gii"
    if re.search(r"\bG(500|600|700|800)\b", u): return "gvii"
    return ""
def cs_airports(data_apts, wpath):
    I4, I3, NM = {}, {}, []
    for lid, a in data_apts.items():
        if a.get("i"): I4[a["i"]] = lid
        if len(lid) == 3: I4.setdefault("K" + lid, lid); I3[lid] = lid
        else: I4.setdefault(lid, lid)
        NM.append((lid, [w for w in _cs_tok(a.get("n", "")) if w not in CS_STOP]))
    try:
        w = json.loads(open(wpath).read().split("=", 1)[1].rstrip().rstrip(";"))["apts"]
        for ic, a in w.items():
            I4.setdefault(ic, ic)
            if a.get("i"): I3.setdefault(a["i"], ic)
            NM.append((ic, [x for x in _cs_tok(a.get("n", "")) if x not in CS_STOP]))
    except Exception as e: print("cases: world.js not read:", e)
    return I4, I3, NM
def cs_resolve(seg, I4, I3, NM):
    for c in re.findall(r"\b([A-Z][A-Z0-9]{3})\b", seg):
        if c in I4 and re.search(r"[(/]\s*" + c + r"\s*[)/]", seg): return I4[c]
    for c in re.findall(r"\(\s*([A-Z]{3})\s*[)/]", seg):
        if c in I3: return I3[c]
    t = set(_cs_tok(seg.split(",")[0] if "(" not in seg else seg))
    best, hits = 0, []
    for k, toks in NM:
        if toks and all(x in t for x in toks):
            if len(toks) > best: best, hits = len(toks), [k]
            elif len(toks) == best: hits.append(k)
    return hits[0] if len(hits) == 1 and best >= 2 else None
def cs_parse(pg, I4, I3, NM):
    L = _cs_lines(pg)
    i0 = next((i for i, x in enumerate(L) if re.match(r"(?i)date\s*:", x)), None)
    if i0 is None: return None
    B = L[max(0, i0 - 2): i0 + 25]
    f = lambda k: [re.split(r":", x, 1)[1].strip() for x in B if re.match(r"(?i)" + k + r"\s*:", x)]
    d, ty, ph = f("date"), f("type"), f("phase")
    yr = int((re.search(r"(1[89]\d\d|20\d\d)", d[0] if d else "") or [0, 0])[1])
    role, dep, arr, loc = None, None, None, None
    for x in B:
        lab = x.split(":", 1)[0]
        if not re.search(r"(?i)airport|departure|destination|arrival|location", lab) or len(lab) > 40: continue
        if re.match(r"(?i)location", lab): loc = loc or cs_resolve(x.split(":", 1)[1], I4, I3, NM); continue
        parts = re.split(r"(?i)(departure|destination|arrival)", x)
        for j in range(1, len(parts), 2):
            k = cs_resolve(parts[j + 1].lstrip(" ):").strip(), I4, I3, NM)
            if not k: continue
            if parts[j].lower() == "departure": dep = dep or k
            else: arr = arr or k
    p = (ph[0] if ph else "").strip().rstrip(".")
    pl = p.lower()
    at = loc or (dep if re.search(r"takeoff|take-off|take off|taxi|initial climb|rejected|ground|standing|departure", pl) else arr if re.search(r"approach|landing|go-around|go around|missed|final", pl) else None)
    via = [k for k in (dep, arr) if k and k != at]
    tys = " / ".join(dict.fromkeys(ty))[:120]
    return [yr, tys, p[:30], [at] if at else [], list(dict.fromkeys(via)), cs_family(tys)]
def add_cases(data_apts):
    idx = get(CS_INDEX).decode("utf-8", "ignore")
    pages = []
    for h in re.findall(r'href="([^"#?]*case_study_[^"#?]+\.htm)"', idx, re.I):
        u = urllib.parse.urljoin(CS_INDEX, h).replace("://code7700.com", "://www.code7700.com")
        if u.startswith(C77) and u not in pages: pages.append(u)
    if len(pages) < 50: raise RuntimeError(f"only {len(pages)} case study links found")
    old = {}
    try: old = {r[1]: r for r in json.loads(open(os.path.join(HERE, "cases.js")).read().split("=", 1)[1].rstrip().rstrip(";"))["c"]}
    except Exception: pass
    full = datetime.date.today().weekday() == 6 or not old   # Sundays re-read every page; other days only new ones
    I4, I3, NM = cs_airports(data_apts, os.path.join(HERE, "world.js"))
    R, miss = [], 0
    for u in pages:
        pg_ = u[len(C77):]
        if not full and pg_ in old: R.append(old[pg_]); continue
        try: pg = get(u).decode("utf-8", "ignore"); time.sleep(0.3)
        except Exception as e:
            print("case study not read:", pg_, e)
            if pg_ in old: R.append(old[pg_])
            continue
        t = _txt((re.search(r"(?is)<title>(.*?)</title>", pg) or [None, ""])[1]).replace("Code 7700", "").strip(" -|:")
        r = cs_parse(pg, I4, I3, NM)
        if not r: miss += 1; print("case study fact block not found:", pg_); continue
        R.append([t or pg_, pg_] + r)
    R.sort(key=lambda r: (-r[2], r[0]))
    with open(os.path.join(HERE, "cases.js"), "w") as f:
        f.write("window.G5CS=" + json.dumps({"asOf": datetime.date.today().isoformat(), "c": R}, separators=(",", ":")) + ";\n")
    print(f"cases: {len(R)} case studies ({miss} without a fact block), {sum(1 for r in R if r[5])} tied to an airport, "
          f"{sum(1 for r in R if r[5] or r[6])} with any airport, {sum(1 for r in R if r[7])} Gulfstream family -> cases.js")

REG_URL = "https://registry.faa.gov/database/ReleasableAircraft.zip"
def add_registry():
    """FAA Releasable Aircraft Database -> reg/m.json (models) + reg/<2 chars>.json (N-number -> [model index, year]).
    Only the N-number, model code and year are kept: no owner names, addresses or serial numbers."""
    z = zipfile.ZipFile(io.BytesIO(get(REG_URL)))
    def rows(name):
        n = next(x for x in z.namelist() if x.upper().endswith(name))
        raw = z.read(n)
        if raw.startswith(b"\xef\xbb\xbf"): raw = raw[3:]  # UTF-8 BOM: read as latin-1 it became "ï»¿" and hid the first column (0 aircraft read, 2026-12-11)
        t = raw.decode("latin-1").lstrip("\ufeff")
        R = csv.reader(io.StringIO(t)); H = [h.strip().upper().lstrip("﻿") for h in next(R)]
        for r in R:
            if len(r) >= len(H) - 1: yield {H[i]: (r[i].strip() if i < len(r) else "") for i in range(len(H))}
    M, MI = [], {}
    for r in rows("ACFTREF.TXT"):
        c = r.get("CODE", "")
        if not c: continue
        MI[c] = len(M)
        M.append([r.get("MFR", ""), r.get("MODEL", ""), r.get("TYPE-ENG", ""), r.get("NO-ENG", "").lstrip("0") or "0", r.get("AC-WEIGHT", "").replace("CLASS ", ""), r.get("TYPE-ACFT", "")])
    S = {}; n = 0
    for r in rows("MASTER.TXT"):
        nn, c = r.get("N-NUMBER", "").upper(), r.get("MFR MDL CODE", "")
        if not nn or c not in MI: continue
        eng = r.get("TYPE ENGINE", "")
        if eng and not M[MI[c]][2]: M[MI[c]][2] = eng
        yr = r.get("YEAR MFR", "")
        S.setdefault(nn[:2], {})[nn] = [MI[c], int(yr) if yr.isdigit() else 0]; n += 1
    if n < 100000: raise RuntimeError(f"only {n} aircraft read ({len(M)} models; files {z.namelist()[:6]})")
    used = sorted({v[0] for sh in S.values() for v in sh.values()}); remap = {o: i for i, o in enumerate(used)}
    d = os.path.join(HERE, "reg"); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.endswith(".json"): os.remove(os.path.join(d, f))
    with open(os.path.join(d, "m.json"), "w") as f: json.dump({"asOf": datetime.date.today().isoformat(), "m": [M[o] for o in used]}, f, separators=(",", ":"))
    for k, sh in S.items():
        with open(os.path.join(d, k + ".json"), "w") as f: json.dump({nn: [remap[v[0]], v[1]] for nn, v in sh.items()}, f, separators=(",", ":"))
    print(f"registry: {n} aircraft, {len(used)} models, {len(S)} files -> reg/")

# ---- Non-U.S. registrations (Steven 2026-12-11: "as many tails as possible") -> wreg/m.json + wreg/<2 chars>.json ----
# Official bulk registers first (Transport Canada, CASA Australia, ANAC Brazil), then the OpenSky aircraft database as a
# crowd-sourced fallback. Kept: registration, maker, model, ICAO type, engine kind/count, year. No owner data.
# Key = registration upper-case with dashes/spaces removed (C-FABC -> CFABC). N-registered aircraft stay in reg/ (FAA).
WREG_SRC = ["Transport Canada register", "CASA Australia register", "ANAC Brazil register", "OpenSky aircraft database (crowd-sourced)"]
CA_URL = "https://wwwapps.tc.gc.ca/Saf-Sec-Sur/2/CCARCS-RIACC/download/ccarcsdb.zip"
AU_URL = "https://services.casa.gov.au/CSV/acrftreg.csv"
BR_URL = "https://sistemas.anac.gov.br/dadosabertos/Aeronaves/RAB/Historico_RAB/{ym}.csv"
OS_URLS = ["https://s3.opensky-network.org/data-samples/metadata/aircraft-database-complete-{ym}.csv", "https://s3.opensky-network.org/data-samples/metadata/aircraftDatabase.csv"]
def _wkind(*txt):
    """J jet, T turboprop/turboshaft, P piston, E electric, '' unknown. Accepts ICAO class (L2J) or engine words."""
    for t in txt:
        u = str(t or "").upper().strip()
        if not u: continue
        if re.fullmatch(r"[LSAHGTW][1-8C][JTPE]", u): return u[2]
        if re.search(r"FAN|JET|JATO", u): return "J"
        if re.search(r"PROP|SHAFT|TURBO|TURBINA|TURBO-HELICE|TURBOELICE|TURBOÉLICE", u): return "T"
        if re.search(r"PISTON|PISTÃO|PISTAO|RECIP|ALTERNATIVO|CONVENCIONAL", u): return "P"
        if re.search(r"ELECTRIC|ELÉTRICO|ELETRICO", u): return "E"
    return ""
def _wyear(v):
    m = re.search(r"(19[0-9]{2}|20[0-9]{2})", str(v or "")); return int(m.group(1)) if m else 0
def _wcol(H, *cands, avoid=()):
    """first header whose normalized name equals, then contains, one of cands (and none of avoid)"""
    N = [re.sub(r"[^a-z0-9]", "", h.lower()) for h in H]
    for c in cands:
        for i, h in enumerate(N):
            if h == c: return i
    for c in cands:
        for i, h in enumerate(N):
            if c in h and not any(a in h for a in avoid): return i
    return None
def _wcsv(raw, delim=None, skip=0):
    if raw.startswith(b"\xef\xbb\xbf"): raw = raw[3:]
    try: t = raw.decode("utf-8")
    except UnicodeDecodeError: t = raw.decode("latin-1")
    L = t.replace("\0", "").splitlines()[skip:]
    if not L: return [], iter(())
    first = L[0]
    if delim is None: delim = max([",", ";", "\t", "|"], key=first.count)
    q = "'" if first.count("'") > first.count('"') else '"'
    R = csv.reader(L, delimiter=delim, quotechar=q)
    return [h.strip().strip("'\"") for h in next(R)], R
def add_world_registry():
    M, MI, S, cnt = [], {}, {}, {}
    def put(reg, mfr, model, tc, kind, ne, yr, src, prefix=""):
        k = re.sub(r"[^A-Z0-9]", "", (prefix + str(reg or "")).upper())
        if len(k) < 3 or re.fullmatch(r"N[1-9][0-9A-Z]{0,4}", k): return  # U.S. aircraft come from the FAA file
        mfr, model, tc = str(mfr or "").strip()[:40], str(model or "").strip()[:40], str(tc or "").strip().upper()[:4]
        if not (model or tc): return
        sh = S.setdefault(k[:2], {})
        if k in sh and sh[k][2] <= src: return  # an official register wins over OpenSky; the first row wins
        key = (mfr.upper(), model.upper(), tc, kind, ne)
        if key not in MI: MI[key] = len(M); M.append([mfr, model, tc, kind, ne])
        if k not in sh: cnt[src] = cnt.get(src, 0) + 1
        sh[k] = [MI[key], yr, src]
    # Transport Canada: carscurr.txt, no prefix in the mark (4 letters -> C-xxxx, 3 letters -> CF-xxx)
    try:
        z = zipfile.ZipFile(io.BytesIO(get(CA_URL))); nm = next(x for x in z.namelist() if x.lower().startswith("carscurr"))
        H, R = _wcsv(z.read(nm), ","); n0 = cnt.get(0, 0)
        for r in R:
            if len(r) < 32: continue
            m = r[0].strip().upper()
            if not re.fullmatch(r"[A-Z]{3,4}", m): continue
            put(m, r[3], r[4], "", _wkind(r[15]), int(r[17]) if r[17].strip().isdigit() else 0, _wyear(r[31]), 0, "CF" if len(m) == 3 else "C")
        print(f"world registry: Transport Canada {cnt.get(0, 0) - n0} aircraft (header {H[:6]})")
    except Exception as e: print("world registry: Transport Canada skipped:", e)
    # CASA Australia: acrftreg.csv, marks without VH
    try:
        H, R = _wcsv(get(AU_URL)); print("world registry: CASA columns", H)
        cm, cf, cmo, ct, cn, ce, cy = _wcol(H, "mark"), _wcol(H, "manu", "manufacturer", avoid=("eng", "prop", "date")), _wcol(H, "model", avoid=("eng", "prop")), _wcol(H, "icaotypedesig", "icaotype"), _wcol(H, "engnum", "noengines", "numberofengines"), _wcol(H, "engtype", "enginetype", "engtyp"), _wcol(H, "yearmanu", "yearofmanufacture", "manuyear", "yearbuilt")
        if cm is None or (cmo is None and ct is None): raise RuntimeError(f"columns not found: {H}")
        g = lambda r, i: r[i] if i is not None and i < len(r) else ""
        for r in R:
            m = g(r, cm).strip().upper().replace("VH-", "")
            if re.fullmatch(r"[A-Z0-9]{3}", m): put(m, g(r, cf), g(r, cmo), g(r, ct), _wkind(g(r, ce)), int(g(r, cn)) if g(r, cn).strip().isdigit() else 0, _wyear(g(r, cy)), 1, "VH")
        print(f"world registry: CASA {cnt.get(1, 0)} aircraft")
    except Exception as e: print("world registry: CASA skipped:", e)
    # ANAC Brazil: monthly RAB file, ';' separated, first line is a title
    try:
        d = datetime.date.today().replace(day=1); raw = None
        for _ in range(4):
            try: raw = get(BR_URL.format(ym=d.strftime("%Y-%m"))); break
            except Exception: d = (d - datetime.timedelta(days=1)).replace(day=1)
        if not raw: raise RuntimeError("no monthly file in the last 4 months")
        H, R = _wcsv(raw, ";", 1); print("world registry: ANAC columns", H)
        cm, cf, cmo, ct, cn, ce, cy, cc = _wcol(H, "marca", "matricula"), _wcol(H, "nmfabricante", "fabricante"), _wcol(H, "dsmodelo", "modelo", avoid=("motor",)), _wcol(H, "cdtipoicao", "tipoicao", "icao"), _wcol(H, "qtmotor", "nrmotor", "motores"), _wcol(H, "tpmotor", "tipomotor"), _wcol(H, "nrano", "anofabricacao", "ano"), _wcol(H, "cdcls", "cls", "classe")
        if cm is None: raise RuntimeError(f"columns not found: {H}")
        g = lambda r, i: r[i] if i is not None and i < len(r) else ""
        for r in R: put(g(r, cm), g(r, cf), g(r, cmo), g(r, ct), _wkind(g(r, cc), g(r, ce)), int(g(r, cn)) if g(r, cn).strip().isdigit() else 0, _wyear(g(r, cy)), 2)
        print(f"world registry: ANAC {cnt.get(2, 0)} aircraft ({d:%Y-%m})")
    except Exception as e: print("world registry: ANAC skipped:", e)
    # OpenSky (crowd-sourced, CC BY-SA per OpenSky's terms): newest complete monthly dump, else the daily file
    try:
        raw, used = None, ""
        d = datetime.date.today().replace(day=1)
        for _ in range(30):
            u = OS_URLS[0].format(ym=d.strftime("%Y-%m"))
            try: raw = get(u); used = u; break
            except Exception: d = (d - datetime.timedelta(days=1)).replace(day=1)
        if not raw: raw = get(OS_URLS[1]); used = OS_URLS[1]
        H, R = _wcsv(raw, ","); print("world registry: OpenSky", used, "columns", H[:12])
        cr, cf, cmo, ct, cc, cb = _wcol(H, "registration"), _wcol(H, "manufacturername"), _wcol(H, "model"), _wcol(H, "typecode"), _wcol(H, "icaoaircraftclass", "icaoaircrafttype"), _wcol(H, "built")
        if cr is None: raise RuntimeError(f"columns not found: {H}")
        g = lambda r, i: r[i].strip().strip("'") if i is not None and i < len(r) else ""
        for r in R:
            cl = g(r, cc); put(g(r, cr), g(r, cf), g(r, cmo), g(r, ct), _wkind(cl), int(cl[1]) if re.fullmatch(r"[A-Z][1-8][A-Z]", cl) else 0, _wyear(g(r, cb)), 3)
        print(f"world registry: OpenSky {cnt.get(3, 0)} aircraft")
    except Exception as e: print("world registry: OpenSky skipped:", e)
    if sum(cnt.values()) < int(os.environ.get("WREG_MIN", "1000")): raise RuntimeError(f"only {sum(cnt.values())} aircraft read")
    d = os.path.join(HERE, "wreg"); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.endswith(".json"): os.remove(os.path.join(d, f))
    with open(os.path.join(d, "m.json"), "w") as f: json.dump({"asOf": datetime.date.today().isoformat(), "src": WREG_SRC, "m": M}, f, separators=(",", ":"))
    big = 0
    for k, sh in S.items():
        with open(os.path.join(d, k + ".json"), "w") as f: json.dump(sh, f, separators=(",", ":"))
        big = max(big, os.path.getsize(os.path.join(d, k + ".json")))
    print(f"world registry: {sum(cnt.values())} aircraft, {len(M)} models, {len(S)} files (largest {big // 1024} KB) -> wreg/  by source {cnt}")

ACD_URL = "https://www.faa.gov/airports/engineering/aircraft_char_database/aircraft_data"
def add_acd():
    """FAA Aircraft Characteristics Database (public, AC 150/5300-13) -> acd.json: generic numbers per model for the page's
    "pick a common aircraft" list. Columns are found by header words, so small header changes don't break it."""
    import openpyxl
    raw = get(ACD_URL)
    if raw[:2] != b"PK":  # the page may link to the file instead of serving it
        h = raw.decode("utf-8", "ignore"); m = re.search(r'href="([^"]+\.xlsx?)"', h, re.I)
        if not m: raise RuntimeError("no xlsx link found")
        raw = get(urllib.parse.urljoin(ACD_URL, html.unescape(m.group(1))))
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = max(wb.worksheets, key=lambda w: w.max_row or 0)
    R = list(ws.iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(R[:15]) if r and sum(1 for c in r if c and re.search(r"(?i)model|manufacturer|mtow|wingspan", str(c))) >= 3)
    H = [re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in R[hi]]
    def col(*pats, nope=None):
        for i, h in enumerate(H):
            if all(re.search(p, h) for p in pats) and not (nope and re.search(nope, h)): return i
        return None
    C = {"mfr": col(r"manufacturer"), "model": col(r"^model|model$", nope=r"faa|icao"), "icao": col(r"icao"), "cls": col(r"physical class|engine type|physical"),
         "ne": col(r"engines?", nope=r"class|type"), "aac": col(r"\baac\b|approach category"), "adg": col(r"\badg\b|design group"),
         "vref": col(r"approach speed|vref"), "span": col(r"wingspan|wing span", nope=r"winglet.*no|w/o"), "mtow": col(r"mtow|max(imum)? take ?off"), "mlw": col(r"malw|mlw|max(imum)? landing")}
    if C["model"] is None or C["mtow"] is None: raise RuntimeError(f"columns not found: {H}")
    num = lambda v: (lambda x: int(round(float(x))) if x else 0)(re.sub(r"[^0-9.]", "", str(v)) if v is not None else "")
    out, seen = [], set()
    for r in R[hi + 1:]:
        g = lambda k: (r[C[k]] if C[k] is not None and C[k] < len(r) else None)
        mfr, model = str(g("mfr") or "").strip(), str(g("model") or "").strip()
        if not model: continue
        cl = str(g("cls") or "").lower(); kind = "jet" if "jet" in cl else "pi" if "piston" in cl else "tp" if ("turbo" in cl or "prop" in cl) else ""
        key = (mfr, model)
        if key in seen: continue
        seen.add(key)
        try: mt = num(g("mtow"))
        except Exception: mt = 0
        if not mt: continue
        def n(k):
            try: return num(g(k))
            except Exception: return 0
        out.append([mfr, model, str(g("icao") or "").strip(), kind, n("ne"), str(g("aac") or "").strip()[:1].upper(), str(g("adg") or "").strip(), n("vref"), float(re.sub(r"[^0-9.]", "", str(g("span") or "")) or 0), mt, n("mlw")])
    if len(out) < 100: raise RuntimeError(f"only {len(out)} models read")
    out.sort(key=lambda x: (x[0].lower(), x[1].lower()))
    with open(os.path.join(HERE, "acd.json"), "w") as f:
        json.dump({"asOf": datetime.date.today().isoformat(), "cols": ["mfr", "model", "icao", "kind", "engines", "aac", "adg", "vref", "span", "mtow", "mlw"], "a": out}, f, separators=(",", ":"))
    print(f"aircraft characteristics: {len(out)} models -> acd.json")

def add_msa(apts, cyc):
    yymmdd, zf, name = cifp_open(cyc)
    icao = {(a.get("i") or ("K" + lid)): lid for lid, a in apts.items()}
    M = {}
    for ln in io.TextIOWrapper(zf.open(name), encoding="latin-1"):
        if len(ln) < 60 or ln[0] != "S" or ln[4] != "P" or ln[12] != "S" or ln[38] not in "01": continue
        lid = icao.get(ln[6:10].strip())
        if not lid: continue
        sec = []
        for i in range(7):
            g = ln[42 + i * 11: 53 + i * 11]
            if not g.strip() or not g[:9].strip().isdigit(): break
            sec.append([int(g[0:3]), int(g[3:6]), int(g[6:9]) * 100, int(g[9:11] or 25)])
        if not sec: continue
        M.setdefault(lid, []).append({"c": ln[13:18].strip(), "m": ln[22].strip(), "r": sec[0][3], "t": "T" if ln[119:120] == "T" else "M", "s": [x[:3] for x in sec], "p": []})
    try: cache = json.load(open(os.path.join(HERE, "mins_cache.json")))
    except Exception: cache = {}
    for lid, L in M.items():
        for _, pdf in apts[lid].get("iap", []):
            c = cache.get(pdf) or {}
            nums, z = set(c.get("a") or ()), c.get("z") or ""
            best = None
            for j, m in enumerate(L):
                al = {x[2] for x in m["s"]}
                if not al <= nums: continue
                sc = len(m["s"]) + (3 if z and z == m["c"] else 0)
                if best is None or sc > best[0]: best = (sc, j)
            if best: L[best[1]]["p"].append(pdf)
    with open(os.path.join(HERE, "msa.js"), "w") as f:
        f.write("window.G5S=" + json.dumps({"cifp": yymmdd, "apts": M}, separators=(",", ":")) + ";\n")
    print(f"MSA: {sum(len(v) for v in M.values())} MSAs at {len(M)} airports")

def build(zbytes, cyc, nxt):
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    base = {}
    for r in rows(z, "APT_BASE.csv"):
        if r["SITE_TYPE_CODE"] != "A" or r.get("ARPT_STATUS", "O") not in ("O", ""): continue
        base[r["SITE_NO"]] = r
    apts = {}
    soft = {}                                                         # grass/dirt/gravel runways, drawn on diagrams only (Steven 2026-12-27 KBZN 11G/29G)
    for r in rows(z, "APT_RWY.csv"):
        b = base.get(r["SITE_NO"])
        if not b: continue
        rid = r["RWY_ID"]
        if rid.startswith("H") and "/" not in rid: continue           # helipads
        surf = r["SURFACE_TYPE_CODE"]
        if not any(h in surf for h in HARD):                          # paved only for every check; soft runways kept aside for the diagrams
            if "WATER" not in surf: soft.setdefault(r["ARPT_ID"], []).append([rid, int(num(r["RWY_LEN"]) or 0), int(num(r["RWY_WIDTH"]) or 0), surf.strip()[:12]])
            continue
        ln = int(num(r["RWY_LEN"]) or 0)
        a = apts.setdefault(r["ARPT_ID"], {"i": b["ICAO_ID"], "n": b["ARPT_NAME"], "c": b["CITY"], "s": b["STATE_CODE"],
                                            "u": b["FACILITY_USE_CODE"], "e": num(b["ELEV"]), "f": b["FUEL_TYPES"].strip(),
                                            "cu": b["CUST_FLAG"].strip(), "lr": b["LNDG_RIGHTS_FLAG"].strip(),
                                            "tw": b["TWR_TYPE_CODE"].strip(), "r": [], "k": []})
        if "mv" not in a:                                             # magnetic variation, east +, west -
            mvv = num(b.get("MAG_VARN", "")); a["mv"] = None if mvv is None else (-mvv if b.get("MAG_HEMIS", "").strip() == "W" else mvv)
        g = lambda k: (lambda x: (int(x) if x is not None and x == int(x) else x))(num(r[k]))
        a["r"].append([rid, ln, int(num(r["RWY_WIDTH"]) or 0), surf,
                       r["PAVEMENT_CLASSIFICATION"].strip(), g("PCN_PCR_NUMBER"),
                       r["PAVEMENT_TYPE_CODE"].strip(), r["SUBGRADE_STRENGTH_CODE"].strip(),
                       r["TIRE_PRES_CODE"].strip(), r["DTRM_METHOD_CODE"].strip(),
                       g("GROSS_WT_SW"), g("GROSS_WT_DW"), g("GROSS_WT_DTW"), g("GROSS_WT_DDTW")])
    ends = {}
    for r in rows(z, "APT_RWY_END.csv"):
        rnd = lambda v, d: (round(num(v), d) if num(v) is not None else None)
        if not ends: print("runway end columns found:", {k: k in r for k in ("TKOF_DIST_AVBL", "ACLT_STOP_DIST_AVBL", "TDZ_ELEV", "LAHSO_ALD")})
        e = [r["RWY_END_ID"], rnd(r["LAT_DECIMAL"], 4), rnd(r["LONG_DECIMAL"], 4),
             rnd(r["RWY_END_ELEV"], 0), rnd(r["TKOF_RUN_AVBL"], 0), rnd(r["LNDG_DIST_AVBL"], 0), rnd(r["DISPLACED_THR_LEN"], 0),
             rnd(r["RWY_GRAD"], 1), r["RWY_GRAD_DIRECTION"].strip(),
             # runway detail window (Steven 2026-12-11): TODA, ASDA, touchdown zone elevation, LAHSO distance.
             # Column names not verified against the live file; .get() keeps the build going if one is missing.
             rnd(r.get("TKOF_DIST_AVBL", ""), 0), rnd(r.get("ACLT_STOP_DIST_AVBL", ""), 0), rnd(r.get("TDZ_ELEV", ""), 0), rnd(r.get("LAHSO_ALD", ""), 0)]
        e = [int(v) if isinstance(v, float) and v == int(v) and i > 2 else v for i, v in enumerate(e)]
        while e and e[-1] in (None, "", 0): e.pop()                     # trim empty tail
        ends.setdefault((r["ARPT_ID"], r["RWY_ID"]), []).append(e)
    for lid, a in apts.items():
        for x in a["r"]: x.append(ends.get((lid, x[0]), []))
        gr = [x + [[e[:4] for e in ends.get((lid, x[0]), [])]] for x in soft.get(lid, [])]
        gr = [x for x in gr if len([e for e in x[4] if len(e) > 2 and e[1] is not None and e[2] is not None]) == 2]   # ends trim empty tails, so a short end has no position
        if gr: a["sft"] = gr                                          # NOT "gr" (that is grooving, a checks.js key) [id, len, width, surface, [[end id, lat, lon, elev], ...]]
    phones = {}
    for r in rows(z, "APT_CON.csv"):
        if r["TITLE"].strip().upper() in ("MANAGER", "ARPT MGR", "AIRPORT MANAGER") and r["PHONE_NO"].strip():
            phones.setdefault(r["ARPT_ID"], r["PHONE_NO"].strip())
    for lid, a in apts.items():
        if lid in phones: a["ph"] = phones[lid]
    # keep airports with at least one paved runway of 3,000 ft or more (anything a G500 could plausibly use)
    apts = {k: v for k, v in apts.items() if max(x[1] for x in v["r"]) >= 3000}
    for r in rows(z, "APT_RMK.csv"):
        a = apts.get(r["ARPT_ID"])
        if not a: continue
        t = r["REMARK"].strip()
        if RMK_KEEP.search(t) and not RMK_DROP.search(t) and t not in a["k"]:
            a["k"].append(t)
    for a in apts.values():
        a["r"].sort(key=lambda x: -x[1])
        if not a["k"]: del a["k"]
    add_lighting(z, apts)
    add_grooving(z, apts)
    add_checks(z, apts)
    add_tz(z, apts)
    links, info = faa_links(cyc) if cyc != "unknown" else ({}, {})
    for lid, a in apts.items():
        if lid in info.get("iap", {}): a["iap"] = info["iap"][lid]
        if lid in info.get("altp", {}): a["altp"] = info["altp"][lid]
    if info.get("tpp"): add_altmins(apts, info["tpp"])
    if info.get("tpp"):
        try: add_tomins(apts, info["tpp"], info.get("top", {}))
        except Exception as e: print("takeoff minimums not rebuilt:", e)
        try: add_hotspots(apts, info["tpp"])
        except Exception as e: print("hot spots not rebuilt:", e)
    if info.get("tpp"):
        try: add_sidclimb(apts, info["tpp"], info.get("dp", {}))
        except Exception as e: print("SID climb gradients not rebuilt:", e)
    if info.get("tpp"):
        try: add_mins(apts, info["tpp"], info.get("iapk", {}), elev_map(z))
        except Exception as e: print("approach minimums not rebuilt:", e)
    if cyc != "unknown":
        try: add_msa(apts, cyc)
        except Exception as e: print("MSA not rebuilt:", e)
        try: add_procs(apts, cyc)
        except Exception as e: print("procedures not rebuilt:", e)
    for lid, a in apts.items():
        if lid in links:
            if links[lid][0]: a["cs"] = links[lid][0]
            if links[lid][1]: a["ad"] = links[lid][1]
    return {"cycle": cyc, "next": nxt, "cs_ed": info.get("cs"), "tpp": info.get("tpp"), "apts": apts}

# ---- outside the U.S.: waypoints and navaids for reading foreign route words (Steven picked W2 + W3, 2026-12-17) -> intl.js ----
# window.G5I = {cifp, n, p: {IDENT: [[lat, lon, type, source, country], ...]}}; type F fix, V VOR, N NDB, T TACAN, D DME; source a = FAA (CIFP/NASR, public domain),
# o = OurAirports navaids.csv (public domain, volunteer-kept: the page marks these "check"). Several candidates per ident: the page takes the one nearest the route.
# No free worldwide set of IFR fixes/airways may be copied (Jeppesen/Lido/NAV CANADA are licensed), so foreign fixes beyond these come from the pilot's own pasted flight plan.
US_REG = re.compile(r"^(K.|PA|PH|PG|PO|PP|TJ|TI|NS|PW|PJ|PM|PK|PL|PT)$")
def add_intl(cyc, fetch=None):
    P = {}
    def put(i, la, lo, t, src, cc):
        if not i or la is None or lo is None: return
        la, lo = round(la, 4), round(lo, 4); L = P.setdefault(i, [])
        if any(abs(x[0] - la) < .02 and abs(x[1] - lo) < .02 for x in L): return
        L.append([la, lo, t, src, cc])
    n = {"cifp": 0, "nasr": 0, "oa": 0}
    # W3a: FAA CIFP enroute waypoints and navaids in foreign ICAO regions (Canada, Bahamas, Mexico edge, Caribbean...): add_procs keeps only the ones its procedures use
    yymmdd = None
    try:
        yymmdd, zf, name = cifp_open(cyc)
        for ln in io.TextIOWrapper(zf.open(name), encoding="latin-1"):
            if len(ln) < 60 or ln[0] != "S": continue
            sec = ln[4:6]
            if sec == "EA": idn, t = ln[13:18].strip(), "F"
            elif sec == "D ": idn, t = ln[13:17].strip(), ("V" if ln[27] == "V" else "T" if ln[28] == "T" else "D")
            elif sec == "DB": idn, t = ln[13:17].strip(), "N"
            else: continue
            if ln[21] not in "01": continue
            reg = ln[19:21]
            if US_REG.match(reg): continue
            ll = _cifp_ll(ln[32:41], ln[41:51]) or (sec == "D " and _cifp_ll(ln[55:64], ln[64:74]))
            if ll: put(idn, ll[0], ll[1], t, "a", reg.strip()); n["cifp"] += 1
    except Exception as e: print("intl.js: CIFP part skipped:", e)
    # W3b: NASR fixes and navaids outside the U.S. (the FAA keeps some foreign points for flight plans); add_enroute keeps only fixes on U.S. airways
    for k, part, idk in (("FIX", "FIX_BASE", ("FIX_ID",)), ("NAV", "NAV_BASE", ("NAV_ID",))):
        if not EXTRA.get(k): continue
        try:
            for r in _zcsv(get(EXTRA[k]), part):
                cc = _g(r, "COUNTRY_CODE", "CNTRY_CODE").upper()
                if not cc or cc == "US": continue
                i = _g(r, *idk)
                try: la, lo = float(_g(r, "LAT_DECIMAL")), float(_g(r, "LONG_DECIMAL"))
                except Exception: continue
                ty = _g(r, "NAV_TYPE").upper()
                t = "F" if k == "FIX" else ("N" if "NDB" in ty else "T" if ty == "TACAN" else "V" if "VOR" in ty else "D")
                put(i, la, lo, t, "a", cc); n["nasr"] += 1
        except Exception as e: print("intl.js: NASR", k, "skipped:", e)
    # W2: OurAirports navaids outside the U.S. (public domain)
    try:
        raw = (fetch or (lambda nm: get(OA + nm)))("navaids.csv")
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "ignore"))):
            cc = (r.get("iso_country") or "").strip()
            if not cc or cc == "US": continue
            ty = (r.get("type") or "").upper()
            t = "N" if ty.startswith("NDB") else "T" if ty == "TACAN" else "V" if ty.startswith("VOR") else "D"
            la, lo = num(r.get("latitude_deg")), num(r.get("longitude_deg"))
            put((r.get("ident") or "").strip().upper(), la, lo, t, "o", cc); n["oa"] += 1
    except Exception as e: print("intl.js: OurAirports navaids skipped:", e)
    if not P: print("intl.js: nothing read, old file kept"); return
    with open(os.path.join(HERE, "intl.js"), "w") as f:
        f.write("window.G5I=" + json.dumps({"cifp": yymmdd, "n": n, "p": P}, separators=(",", ":")) + ";\n")
    print(f"intl.js: {len(P)} idents (CIFP {n['cifp']}, NASR {n['nasr']}, OurAirports {n['oa']}), {os.path.getsize(os.path.join(HERE, 'intl.js')) // 1024} KB")

# ---- en route: airway MEA/MOCA and likely Center frequencies (Steven 2026-12-10, "MEA & Center" route tile) -> enroute.js ----
ARTCC_NAMES = {"ZAB": "Albuquerque", "ZAU": "Chicago", "ZBW": "Boston", "ZDC": "Washington", "ZDV": "Denver", "ZFW": "Fort Worth", "ZHU": "Houston", "ZID": "Indianapolis",
               "ZJX": "Jacksonville", "ZKC": "Kansas City", "ZLA": "Los Angeles", "ZLC": "Salt Lake City", "ZMA": "Miami", "ZME": "Memphis", "ZMP": "Minneapolis", "ZNY": "New York",
               "ZOA": "Oakland", "ZOB": "Cleveland", "ZSE": "Seattle", "ZTL": "Atlanta", "ZAN": "Anchorage", "ZHN": "Honolulu", "ZSU": "San Juan"}
def _zcsv(zb, part):
    z = zipfile.ZipFile(io.BytesIO(zb)); names = [n for n in z.namelist() if part.upper() in n.upper() and n.lower().endswith(".csv")]
    if not names: raise ValueError(part + " not in zip")
    return rows(z, names[0])
def _g(r, *ks):
    for k in ks:
        v = r.get(k)
        if v not in (None, ""): return v.strip()
    return ""
def _alt(v):
    try: return int(float(v))
    except Exception: return None
def add_enroute():
    if not EXTRA.get("AWY"): print("enroute.js: no AWY file link"); return
    W, used = {}, set()
    for r in _zcsv(get(EXTRA["AWY"]), "AWY_SEG_ALT"):
        a = _g(r, "AWY_ID", "AWY_DESIGNATION"); loc = _g(r, "AWY_LOCATION")
        if not a or loc not in ("", "C"): continue
        try: seq = int(float(_g(r, "POINT_SEQ") or 0))
        except Exception: seq = 0
        f, t = _g(r, "FROM_POINT"), _g(r, "TO_POINT")
        if not f: continue
        W.setdefault(a, []).append((seq, f, t, _alt(_g(r, "MIN_ENROUTE_ALT")), _alt(_g(r, "MIN_OBSTN_CLNC_ALT")), _alt(_g(r, "GPS_MIN_ENROUTE_ALT"))))
        used.add(f); used.add(t)
    W = {a: [list(x[1:]) for x in sorted(L)] for a, L in W.items()}
    P, VW = {}, {}
    for k, part, idk in (("NAV", "NAV_BASE", ("NAV_ID",)), ("FIX", "FIX_BASE", ("FIX_ID",))):
        if not EXTRA.get(k): continue
        try:
            for r in _zcsv(get(EXTRA[k]), part):
                i = _g(r, *idk)
                # FAA VFR waypoints are all named VPxxx (FAA JO 7400.2 / VFR Waypoint Chart Program); kept for the circling map (Steven 2026-12-13)
                if k == "FIX" and re.fullmatch(r"VP[A-Z]{3}", i or ""):
                    try: VW[i] = [round(float(_g(r, "LAT_DECIMAL")), 5), round(float(_g(r, "LONG_DECIMAL")), 5)]
                    except Exception: pass
                if not i or (k == "FIX" and i not in used): continue
                try: P.setdefault(i, [round(float(_g(r, "LAT_DECIMAL")), 4), round(float(_g(r, "LONG_DECIMAL")), 4)])
                except Exception: pass
        except Exception as e: print(k, "points not added:", e)
    S = []
    try:
        if EXTRA.get("FRQ"):
            for r in _zcsv(get(EXTRA["FRQ"]), "FRQ"):
                ty = _g(r, "FAC_TYPE", "FACILITY_TYPE").upper(); ctr = _g(r, "ARTCC_OR_FSS_ID", "SERVICED_FACILITY").upper()
                if "RCAG" not in ty and not (ctr.startswith("Z") and "ARTCC" in ty): continue
                fq = _g(r, "FREQ")
                try:
                    if not 118 <= float(fq) < 137: continue
                except Exception: continue
                sec = _g(r, "SECTORIZATION", "FREQ_USE").upper()
                st = "U" if "ULTRA" in sec else "H" if "HIGH" in sec and "LOW" not in sec else "B" if "HIGH" in sec and "LOW" in sec else "L" if "LOW" in sec else "?"
                try: S.append([ctr, _g(r, "FAC_NAME", "FACILITY"), round(float(_g(r, "LAT_DECIMAL")), 3), round(float(_g(r, "LONG_DECIMAL")), 3), fq, st])
                except Exception: pass
    except Exception as e: print("Center frequencies not added:", e)
    with open(os.path.join(HERE, "enroute.js"), "w") as f:
        f.write("window.G5R=" + json.dumps({"w": W, "p": P, "s": S, "n": ARTCC_NAMES}, separators=(",", ":")) + ";\n")
    print(f"enroute.js: {len(W)} airways, {len(P)} points, {len(S)} Center sites")
    if len(VW) >= 100:
        with open(os.path.join(HERE, "vfrwp.js"), "w") as f:
            f.write("window.G5VW=" + json.dumps(VW, separators=(",", ":")) + ";\n")
        print(f"vfrwp.js: {len(VW)} VFR waypoints")
    else: print(f"vfrwp.js: only {len(VW)} VFR waypoints found; keeping the old file")

# ---- FAA preferred routes + coded departure routes (Steven 2026-12-11, L1 likely route) -> routes/<origin LID>.json ----
def _lid4(x):
    x = (x or "").strip().upper()
    return x[1:] if len(x) == 4 and x[0] == "K" and x[1:].isalnum() else x
def add_prefroutes():
    out = {}
    if EXTRA.get("PFR"):
        zb = get(EXTRA["PFR"]); n = 0
        try: R = list(_zcsv(zb, "PFR_RMT_FMT")); fmt = "rmt"
        except Exception: R = list(_zcsv(zb, "PFR_BASE")); fmt = "base"
        if R: print("  PFR", fmt, "columns:", ", ".join(list(R[0].keys())[:20]))
        for r in R:
            o, d = _lid4(_g(r, "Orig", "ORIGIN_ID")), _lid4(_g(r, "Dest", "DSTN_ID")); rs = _g(r, "Route String", "ROUTE_STRING")
            if not o or not d or not rs: continue
            out.setdefault(o, {"p": {}, "c": {}})["p"].setdefault(d, []).append([_g(r, "Type", "PFR_TYPE_CODE"), " ".join(rs.split()), _g(r, "Altitude", "ALT_DESCRIP"),
                _g(r, "Aircraft", "AIRCRAFT"), _g(r, "Hours1", "HOURS"), _g(r, "Direction", "ROUTE_DIR_DESCRIP"), _g(r, "Area", "SPECIAL_AREA_DESCRIP")]); n += 1
        print(f"  preferred routes: {n}")
    else: print("  no PFR file link")
    if EXTRA.get("CDR"):
        z = zipfile.ZipFile(io.BytesIO(get(EXTRA["CDR"]))); nm = [x for x in z.namelist() if re.search(r"(^|/)CDR\.csv$", x, re.I)] or [x for x in z.namelist() if x.lower().endswith(".csv") and "STRUCT" not in x.upper()]
        R = list(rows(z, nm[0])); n = 0
        if R: print("  CDR columns:", ", ".join(list(R[0].keys())[:20]))
        for r in R:
            o, d = _lid4(_g(r, "Orig", "ORIG")), _lid4(_g(r, "Dest", "DEST")); rs = _g(r, "Route String", "ROUTE_STRING")
            if not o or not d or not rs: continue
            out.setdefault(o, {"p": {}, "c": {}})["c"].setdefault(d, []).append([_g(r, "RCode", "RCODE"), " ".join(rs.split()), _g(r, "DepFix", "DEP_FIX"), _g(r, "CoordReq", "COORD_REQ"), _g(r, "NavEqp", "NAV_EQP"), _g(r, "Length", "LENGTH")]); n += 1
        print(f"  coded departure routes: {n}")
    else: print("  no CDR file link")
    if not out: return
    d0 = os.path.join(HERE, "routes"); os.makedirs(d0, exist_ok=True)
    for f in os.listdir(d0):
        if f.endswith(".json"): os.remove(os.path.join(d0, f))
    for o, v in out.items():
        if not re.match(r"^[A-Z0-9]{2,5}$", o): continue
        with open(os.path.join(d0, o + ".json"), "w") as f: json.dump(v, f, separators=(",", ":"))
    print(f"routes/: {len(out)} origins")

# ---- trauma centers (Steven 2026-12-10, T1-T4): HIFLD Open Hospitals TRAUMA field; HIFLD Open went offline 2025-08-26, so read the NASA NCCS mirror -> trauma.js ----
TRAUMA_URL = "https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/public_health/MapServer"
def get4(url):
    # the GitHub runner got "[Errno 101] Network is unreachable" from the NASA host (2026-12-11): retry over IPv4 only
    try: return get(url)
    except Exception as e:
        print("  retrying over IPv4:", url[:80], e)
        import socket
        orig = socket.getaddrinfo
        socket.getaddrinfo = lambda *a, **k: [x for x in orig(*a, **k) if x[0] == socket.AF_INET] or orig(*a, **k)
        try: return get(url)
        finally: socket.getaddrinfo = orig

WORKER_URL = "https://airport-eval-wx.steven-f5b.workers.dev"
def trauma_get(url):
    """NASA's server is unreachable from GitHub's runners (2026-12-11), so after a direct try this asks Steven's Cloudflare Worker
    (/trauma route) to fetch the same ArcGIS page. The Worker only answers requests that carry the site's Origin."""
    try: return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()
    except Exception as e:
        rest = url[len(TRAUMA_URL) + 1:]; path, _, qs = rest.partition("?")
        wu = f"{WORKER_URL}/trauma?p={urllib.parse.quote(path, safe='/')}" + (f"&{qs}" if qs else "")
        print("  NASA direct failed (", e, ") -> via Worker", wu[:90])
        return urllib.request.urlopen(urllib.request.Request(wu, headers={**UA, "Origin": "https://code450com.github.io"}), timeout=120).read()

# Second source (2026-12-12): NASA's mirror fails from GitHub's runners and from the Worker (502), so fall back to a public
# ArcGIS Online copy of the same HIFLD Hospitals layer (same fields, upper case, 2,000 rows a page).
TRAUMA_ALT = "https://services.arcgis.com/XG15cJAlne2vxtgt/ArcGIS/rest/services/Hospitals_hifld/FeatureServer/0"

def tcase(v):
    """Title case without Python's "St. Mary'S" / "Children'S" quirk."""
    return re.sub(r"(\w)'(\w)\b", lambda m: m.group(1) + "'" + m.group(2).lower(), str(v or "").strip().title())

CERT_NAME = {"JOINT": "Joint Commission", "TJC": "Joint Commission", "DNVGL": "DNV", "DNV": "DNV", "HFAP": "HFAP", "ACHC": "ACHC", "STATE": "State program"}

def trauma_level(t):
    """HIFLD's TRAUMA field is written ~60 ways ("1", "I", "LEVEL 1", "LEVEL I, PEDIATRIC II", "I , II PEDIATRICS", "PEDIATRIC LEVEL I",
    "LEVEL II / PEDIATRIC", "LEVEL I ADULT & PEDIATRIC"...). Returns (level 1|2 or 0, pediatric 0 none | 1 also | 2 pediatric only)."""
    t = str(t or "").upper().replace("PROVISIONAL", "")
    adult, kid = [], []
    for part in re.split(r"[,/&;]| AND ", t):
        m = re.search(r"(?<![A-Z])(IV|V|III|II|I|[1-5])(?![A-Z0-9])", part)
        n = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}.get(m.group(1), int(m.group(1)) if m and m.group(1).isdigit() else 0) if m else 0
        if re.search(r"PED|PAED", part): kid.append(n or (adult[-1] if adult else 0))
        elif n: adult.append(n)
    a = min(adult) if adult else 0; k = min([x for x in kid if x] or [0])
    if a and a <= 2: return a, 1 if k and k <= 2 else 0
    if k and k <= 2: return k, 2
    return 0, 0

def trauma_rows(get, base, page):
    out, off = [], 0
    while True:
        q = urllib.parse.urlencode({"where": "TRAUMA IS NOT NULL", "outFields": "NAME,CITY,STATE,TELEPHONE,TRAUMA,HELIPAD,STATUS,LATITUDE,LONGITUDE",
                                    "returnGeometry": "true", "outSR": "4326", "f": "json", "resultOffset": off, "resultRecordCount": page})
        j = json.loads(get(f"{base}/query?{q}").decode("utf-8", "ignore"))
        if j.get("error"): raise ValueError(f"ArcGIS error {j['error']}")
        F = j.get("features", [])
        for f in F:
            # NASA's copy names fields in lower case, the ArcGIS Online copy in upper case
            a, g = {str(k).upper(): v for k, v in (f.get("attributes") or {}).items()}, f.get("geometry") or {}
            y, x = g.get("y", a.get("LATITUDE")), g.get("x", a.get("LONGITUDE"))
            if str(a.get("STATUS") or "OPEN").upper() == "CLOSED" or x is None or y is None: continue
            lv, ped = trauma_level(a.get("TRAUMA"))
            if not lv: continue
            out.append([round(float(y), 4), round(float(x), 4), lv, ped, tcase(a.get("NAME")), tcase(a.get("CITY")), a.get("STATE") or "", a.get("TELEPHONE") or "", 1 if str(a.get("HELIPAD") or "").upper() == "Y" else 0])
        if len(F) < page and not j.get("exceededTransferLimit"): break
        off += len(F) or page
    return out

def add_trauma():
    tries = []
    def nasa():
        lay = json.loads(trauma_get(TRAUMA_URL + "/layers?f=json").decode("utf-8", "ignore"))
        hid = next((l["id"] for l in lay.get("layers", []) if "HOSPITAL" in l.get("name", "").upper()), 0)
        return trauma_rows(trauma_get, f"{TRAUMA_URL}/{hid}", 1000), "HIFLD Open hospitals (archived copy, NASA NCCS mirror)"
    def alt(): return trauma_rows(get4, TRAUMA_ALT, 2000), "HIFLD hospitals (copy on ArcGIS Online)"
    for fn in (nasa, alt):
        try:
            out, src = fn()
            if len(out) >= 50: break
            tries.append(f"{fn.__name__}: only {len(out)} rows")
        except Exception as e: tries.append(f"{fn.__name__}: {e}")
    else: raise ValueError("; ".join(tries) + " (keeping the old file)")
    if tries: print("  trauma sources skipped:", "; ".join(tries))
    with open(os.path.join(HERE, "trauma.js"), "w") as f:
        f.write("window.G5T=" + json.dumps({"src": src, "at": datetime.date.today().isoformat(), "h": out}, separators=(",", ":")) + ";\n")
    print(f"trauma.js: {len(out)} Level I/II trauma centers ({src})")

# Stroke centers (2026-12-12, Steven): CDC Atlas of Heart Disease and Stroke overlay layers (certifications from The Joint Commission,
# DNV, ACHC and state programs, 2022). Layer 11 Comprehensive, 12 Thrombectomy-capable / Primary Plus, 13 Primary, 14 Acute Stroke Ready.
STROKE_URL = "https://onemap.cdc.gov/onemapservices/rest/services/NCCDPHP/CDC_hospitals/MapServer"
STROKE_LAYERS = [(11, 1), (12, 2), (13, 3), (14, 4)]

def add_stroke():
    seen, out, yr = {}, [], set()
    for lid, lv in STROKE_LAYERS:
        off = 0
        while True:
            q = urllib.parse.urlencode({"where": "1=1", "outFields": "Year,Certifier,CertificationProgram,Site_Name,City,State,LAT,LONG",
                                        "returnGeometry": "true", "outSR": "4326", "f": "json", "resultOffset": off, "resultRecordCount": 1000})
            j = json.loads(get4(f"{STROKE_URL}/{lid}/query?{q}").decode("utf-8", "ignore"))
            if j.get("error"): raise ValueError(f"layer {lid}: ArcGIS error {j['error']}")
            F = j.get("features", [])
            for f in F:
                a, g = {str(k).upper(): v for k, v in (f.get("attributes") or {}).items()}, f.get("geometry") or {}
                y, x = g.get("y", a.get("LAT")), g.get("x", a.get("LONG"))
                try: y, x = float(y), float(x)
                except (TypeError, ValueError): continue
                if a.get("YEAR"): yr.add(str(a["YEAR"]))
                k = (round(y, 3), round(x, 3))
                if k in seen and out[seen[k]][2] <= lv: continue  # same site on two lists: keep the higher level
                row = [round(y, 4), round(x, 4), lv, tcase(a.get("SITE_NAME")), tcase(a.get("CITY")), str(a.get("STATE") or "").strip(), CERT_NAME.get(str(a.get("CERTIFIER") or "").strip().upper(), str(a.get("CERTIFIER") or "").strip())]
                if k in seen: out[seen[k]] = row
                else: seen[k] = len(out); out.append(row)
            if len(F) < 1000 and not j.get("exceededTransferLimit"): break
            off += len(F) or 1000
    if len(out) < 200: raise ValueError(f"only {len(out)} stroke centers; keeping the old file")
    with open(os.path.join(HERE, "stroke.js"), "w") as f:
        f.write("window.G5K=" + json.dumps({"src": "CDC Atlas of Heart Disease and Stroke (certifications from The Joint Commission, DNV, ACHC and state programs)",
                                            "yr": "/".join(sorted(yr)) or "2022", "at": datetime.date.today().isoformat(), "h": out}, separators=(",", ":")) + ";\n")
    print(f"stroke.js: {len(out)} certified stroke centers")

if __name__ == "__main__":
    if "--zip" in sys.argv:
        zp = sys.argv[sys.argv.index("--zip") + 1]
        cyc = re.search(r"(\d{2})_(\w{3})_(\d{4})", zp)
        cyc = datetime.datetime.strptime(cyc.group(0), "%d_%b_%Y").date().isoformat() if cyc else "unknown"
        data = build(open(zp, "rb").read(), cyc, None)
        if "--atc" in sys.argv: add_tower(open(sys.argv[sys.argv.index("--atc") + 1], "rb").read(), data["apts"])
    else:
        cyc, nxt, url, atc = current_cycle()
        print("cycle", cyc, "next", nxt, url, atc)
        data = build(get(url), cyc, nxt)
        if atc: add_tower(get(atc), data["apts"])
        try:
            if EXTRA.get("FRQ"): add_comms(get(EXTRA["FRQ"]), get(EXTRA["AWOS"]) if EXTRA.get("AWOS") else None, data["apts"])
        except Exception as e: print("frequencies not added:", e)
        add_gacustoms(data["apts"])
    # the quick checks' extra data goes in checks.js, loaded only when a check other than Weight Bearing runs
    BRK = {lid: a.pop("brk") for lid, a in data["apts"].items() if "brk" in a}
    X = {}
    for lid, a in data["apts"].items():
        x = {k: a.pop(k) for k in CHECK_KEYS if k in a}
        if x: X[lid] = x
    with open(os.path.join(HERE, "checks.js"), "w") as f:
        f.write("window.G5X=" + json.dumps({"cycle": data["cycle"], "apts": X}, separators=(",", ":")) + ";\n")
    # every remark for the airports that have checks, read only through the per-airport shards (make_shards.py) so no page loads the whole file
    with open(os.path.join(HERE, "brief.json"), "w") as f:
        json.dump({"cycle": data["cycle"], "cs": data.get("cs_ed"), "apts": {l: v for l, v in BRK.items() if l in X}}, f, separators=(",", ":"))
    print(f"brief.json: remarks for {sum(1 for l in BRK if l in X)} airports ({os.path.getsize(os.path.join(HERE, 'brief.json')) // 1024} KB)")
    try: build_world()
    except Exception as e: print("world.js not rebuilt:", e)
    try: add_enroute()
    except Exception as e: print("enroute.js not rebuilt:", e)
    try: add_intl(data["cycle"])
    except Exception as e: print("intl.js not rebuilt:", e)
    try: add_trauma()
    except Exception as e: print("trauma.js not rebuilt:", e)
    try: add_stroke()
    except Exception as e: print("stroke.js not rebuilt:", e)
    try: add_prefroutes()
    except Exception as e: print("routes/ not rebuilt:", e)
    try: add_events(data["apts"])
    except Exception as e: print("events.js not rebuilt:", e)
    try: add_c7700()
    except Exception as e: print("c7700.js not rebuilt:", e)
    try: add_cases(data["apts"])
    except Exception as e: print("cases.js not rebuilt:", e)
    try: add_registry()
    except Exception as e: print("reg/ not rebuilt:", e)
    try: add_acd()
    except Exception as e: print("acd.json not rebuilt:", e)
    try: add_world_registry()
    except Exception as e: print("wreg/ not rebuilt:", e)
    out = os.path.join(HERE, "data.js")
    with open(out, "w") as f:
        f.write("window.G5DATA=" + json.dumps(data, separators=(",", ":")) + ";\n")
    print(f"{len(data['apts'])} airports, {sum(len(a['r']) for a in data['apts'].values())} runways -> {out} ({os.path.getsize(out)//1024} KB)")
