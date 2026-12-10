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
    for k in ("FRQ", "AWOS"):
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
    "rsl": re.compile(r"\bRWSL\b|RUNWAY STATUS LIGHT|RWY STATUS LGT|RUNWAY ENTRANCE LIGHT|RWY ENTRANCE LGT|TAKEOFF HOLD LIGHT|TKOF HOLD LGT"),
    "ob": re.compile(r"(?=.*\bRWY)(?=.*\b(OBSTN|OBSTNS|OBST|OBSTRUCTIONS?|TREES?|TOWERS?|POLES?|HILLS?|TERRAIN|ANTENNAS?|BLDGS?|BUILDINGS?|STACKS?|CRANES?|POWERLINES?|PWR LINES?)\b)"),
}
CHECK_KEYS = ("cm", "x", "b", "nz", "cr", "af", "hgr", "ob", "tp", "lt", "led", "tr", "gr", "twr", "tz", "gc", "iap", "altp", "alt", "rsl", "to", "hs")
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

GAC_URL = "https://ga-customs.com/"
def add_gacustoms(apts):
    """CBP service details from ga-customs.com (a directory built from CBP fact sheets). Skipped quietly if the site can't be read."""
    try:
        t = get(GAC_URL).decode("utf-8", "ignore").replace('\\"', '"').replace("\\\\", "\\")
    except Exception as e:
        print("ga-customs.com not read:", e); return
    dec, n = json.JSONDecoder(), 0
    for m in re.finditer(r'\{"icao_code":', t):
        try: o, _ = dec.raw_decode(t, m.start())
        except ValueError: continue
        lid = o.get("faa_code") or ""
        a = apts.get(lid) or apts.get((o.get("icao_code") or "")[1:])
        if a is None or not o.get("has_customs_service"): continue
        sv = o.get("service_availability") or {}
        g = {"u": "https://ga-customs.com" + (o.get("public_url") or ""), "sh": o.get("service_hours_summary"), "oh": o.get("office_hours_summary"),
             "uf": (o.get("user_fee_display") or {}).get("label"), "pk": o.get("parking_summary"), "st": sv.get("label"), "nt": sv.get("notice"),
             "cbp": o.get("cbp_port_directory_url"), "up": (o.get("content_updated_at") or "")[:10]}
        a["gc"] = {k: v for k, v in g.items() if v}; n += 1
    print("ga-customs.com airports matched:", n)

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
def _pdf_lines(pg, x0=None, x1=None, tol=1.8):
    ws = [w for w in pg.extract_words(extra_attrs=["size", "upright"], x_tolerance=1.5) if w["upright"] and w["size"] > 3.5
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
TOHEAD = re.compile(r"^(TAKEOFF MINIMUMS AND \(OBSTACLE\)|DIVERSE VECTOR AREA|TAKEOFF MINIMUMS:|DEPARTURE PROCEDURE:|TAKEOFF OBSTACLE NOTES:|NOTE:)")
def parse_tomins(path):
    """Takeoff minimums pages: two columns. Entry = 'CITY, ST', 'AIRPORT NAME (ID)', then optional section headers
    (DIVERSE VECTOR AREA (RADAR VECTORS) / TAKEOFF MINIMUMS AND (OBSTACLE) DEPARTURE PROCEDURES), each with its own
    ORIG/AMDT revision line, then TAKEOFF MINIMUMS: / DEPARTURE PROCEDURE: / TAKEOFF OBSTACLE NOTES:.
    (2026-12-09: the first version wanted the ORIG/AMDT line right after the name, so the section header in between
    made it miss nearly every airport.)"""
    import pdfplumber
    out, cur = {}, None
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            mid = pg.width / 2
            for col in ((None, mid), (mid, None)):
                L = _pdf_lines(pg, *col)
                body = [l for l in L if not FOOT.match(l["t"]) or l["t"].startswith("TAKEOFF MINIMUMS AND")]
                for i, l in enumerate(body):
                    t = l["t"]
                    ahead = [z["t"] for z in body[i + 1:i + 4]]
                    m = re.search(r"\(([A-Z0-9]{3,4})\)\s*$", t)
                    if re.fullmatch(r"(\d{1,2} )?[A-Z]{3} \d{4}( to( \d{1,2}( [A-Z]{3}( \d{4})?)?)?)?|to \d{1,2} [A-Z]{3} \d{4}|TAKEOFF MINS( [A-Z]{2}-\d+)?|L\d{1,3}|(TAKEOFF MINIMUMS )?AND \(OBSTACLE\)( DEPARTURE PROCEDURES)?|DEPARTURE PROCEDURES|TAKEOFF MINIMUMS", t): continue
                    if m and not TOHEAD.match(t) and not REV.match(t) and any(REV.match(a) or TOHEAD.match(a) for a in ahead[:2]):
                        cur = out[m.group(1)] = []; continue
                    if re.fullmatch(r"[A-Z][A-Z .'/\-]+, ?[A-Z]{2}", t) and (l["size"] > 7.6 or any(re.search(r"\([A-Z0-9]{3,4}\)\s*$", a) for a in ahead[:2])): cur = None; continue
                    if re.fullmatch(r"[A-Z0-9 .'/\-&]+", t) and ahead and re.fullmatch(r"[A-Z0-9 .'/\-&]*\([A-Z0-9]{3,4}\)", ahead[0]): continue
                    if cur is None: continue
                    if REV.match(t) and re.search(r"\d{2}[A-Z]{3}\d{2}", t): continue
                    if t.startswith("TAKEOFF MINIMUMS AND"): continue
                    cur.append(t)
    res = {}
    for lid, L in out.items():
        txt = _join(L)
        txt = re.sub(r"\s*\((?:\d{2}[A-Z]{3}\d{2}|\d{5})\)\s*$", "", txt)
        txt = re.sub(r"\s*\((?:FAA|USAF|USN|USA|ARMY|NAVY)\)\s*", " ", txt).strip()
        if re.search(r"TAKEOFF MIN|DEPARTURE PROCEDURE|OBSTACLE NOTES|NOTE:|DIVERSE VECTOR", txt): res[lid] = txt[:6000]
    return res

def add_tomins(apts, tppcyc, top):
    try:
        import pdfplumber  # noqa: F401
    except ImportError:
        print("pdfplumber not installed; takeoff minimums skipped"); return
    n = 0
    for p in sorted(set(top.values())):
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(get(f"https://aeronav.faa.gov/d-tpp/{tppcyc}/{p}")); f.flush()
                for lid, v in parse_tomins(f.name).items():
                    if lid in apts: apts[lid]["to"] = v; n += 1
        except Exception as e:
            print("takeoff minimums", p, "skipped:", e)
    print("takeoff minimums entries:", n)

HS_VOLS = [f"{r}{i}" for r, k in (("NE", 4), ("SE", 4), ("SC", 5), ("NC", 3), ("EC", 3), ("SW", 4), ("NW", 2), ("AK", 4), ("PC", 1)) for i in range(1, k + 1)]
def parse_hotspots(path):
    """Hot spot pages: 'CITY, ST' / 'AIRPORT NAME (ID)' at the left, 'HS n description' beside or below it."""
    import pdfplumber
    out, cur, hs, mode, pend = {}, None, None, None, []
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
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
                        cur = out.setdefault(m.group(1), []); cur.extend(pend); pend = []; mode = None; t = t[m.end():].strip()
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
                    if lid in apts: apts[lid]["hs"] = L; n += 1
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
MINS_PV = "4"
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
        alts, ctr = [], ""
        try:
            import pymupdf
            with pymupdf.open(p) as d: tx = " ".join(pg.get_text() for pg in d)
            alts = sorted({int(n) for n in re.findall(r"\b(\d{2,3}00)\b", tx) if 1000 <= int(n) <= 25000})
            cm = re.search(r"MSA([A-Z0-9]{2,5}?)\d{2}NM", re.sub(r"\s+", "", tx))
            ctr = cm.group(1) if cm else ""
        except Exception: pass
        if not pdfdir:
            try: os.remove(p)
            except Exception: pass
        rows_ = [{"l": x["l"], "v": [[v["c"], v["m"], v["h"], 1 if v["ok"] else 0] for v in x["v"]]} for x in (r or [])]
        return pdf, {"k": key, "cy": tppcyc, "r": rows_, "a": alts, "z": ctr}
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for i, (pdf, res) in enumerate(ex.map(work, todo)):
            if res: new[pdf] = res
            if i % 1000 == 0: print("  ", i, "of", len(todo))
    json.dump(new, open(cpath, "w"), separators=(",", ":"), ensure_ascii=False)
    for lid, a in apts.items():
        m = {pdf: new[pdf]["r"] for _, pdf in a.get("iap", []) if pdf in new}
        if m: out[lid] = m
    with open(os.path.join(HERE, "mins.js"), "w") as f:
        f.write("window.G5M=" + json.dumps({"tpp": tppcyc, "apts": out}, separators=(",", ":"), ensure_ascii=False) + ";\n")
    print(f"approach minimums: {sum(len(v) for v in out.values())} plates in mins.js")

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
# procs.js: window.G5P = {cifp, apts: {LID: {D|E|F: {PROC: {TRANS: "FIX FIX NAVAID ..."}}}}}; TRANS "" = common route / final segment.
def add_procs(apts, cyc):
    yymmdd, zf, name = cifp_open(cyc)
    icao = {(a.get("i") or ("K" + lid)): lid for lid, a in apts.items()}
    P = {}
    for ln in io.TextIOWrapper(zf.open(name), encoding="latin-1"):
        if len(ln) < 60 or ln[0] != "S" or ln[4] != "P" or ln[12] not in "DEF" or ln[38] not in "01": continue
        lid = icao.get(ln[6:10].strip())
        if not lid: continue
        proc, tr = ln[13:19].strip(), ln[20:25].strip()
        if not proc: continue
        fx, nv = ln[29:34].strip(), ln[50:54].strip()
        L = P.setdefault(lid, {}).setdefault(ln[12], {}).setdefault(proc, {}).setdefault(tr, [])
        for v in (fx, nv):
            if v and v not in L: L.append(v)
    out = {lid: {k: {p: {t: " ".join(v) for t, v in T.items()} for p, T in S.items()} for k, S in A.items()} for lid, A in P.items()}
    with open(os.path.join(HERE, "procs.js"), "w") as f:
        f.write("window.G5P=" + json.dumps({"cifp": yymmdd, "apts": out}, separators=(",", ":")) + ";\n")
    n = sum(len(S) for A in out.values() for S in A.values())
    print(f"procedures: {n} SIDs/STARs/approaches at {len(out)} airports in procs.js")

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
    for r in rows(z, "APT_RWY.csv"):
        b = base.get(r["SITE_NO"])
        if not b: continue
        rid = r["RWY_ID"]
        if rid.startswith("H") and "/" not in rid: continue           # helipads
        surf = r["SURFACE_TYPE_CODE"]
        if not any(h in surf for h in HARD): continue                 # paved only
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
        e = [r["RWY_END_ID"], rnd(r["LAT_DECIMAL"], 4), rnd(r["LONG_DECIMAL"], 4),
             rnd(r["RWY_END_ELEV"], 0), rnd(r["TKOF_RUN_AVBL"], 0), rnd(r["LNDG_DIST_AVBL"], 0), rnd(r["DISPLACED_THR_LEN"], 0),
             rnd(r["RWY_GRAD"], 1), r["RWY_GRAD_DIRECTION"].strip()]
        e = [int(v) if isinstance(v, float) and v == int(v) and i > 2 else v for i, v in enumerate(e)]
        while e and e[-1] in (None, "", 0): e.pop()                     # trim empty tail
        ends.setdefault((r["ARPT_ID"], r["RWY_ID"]), []).append(e)
    for lid, a in apts.items():
        for x in a["r"]: x.append(ends.get((lid, x[0]), []))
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
    X = {}
    for lid, a in data["apts"].items():
        x = {k: a.pop(k) for k in CHECK_KEYS if k in a}
        if x: X[lid] = x
    with open(os.path.join(HERE, "checks.js"), "w") as f:
        f.write("window.G5X=" + json.dumps({"cycle": data["cycle"], "apts": X}, separators=(",", ":")) + ";\n")
    try: build_world()
    except Exception as e: print("world.js not rebuilt:", e)
    try: add_events(data["apts"])
    except Exception as e: print("events.js not rebuilt:", e)
    try: add_c7700()
    except Exception as e: print("c7700.js not rebuilt:", e)
    out = os.path.join(HERE, "data.js")
    with open(out, "w") as f:
        f.write("window.G5DATA=" + json.dumps(data, separators=(",", ":")) + ";\n")
    print(f"{len(data['apts'])} airports, {sum(len(a['r']) for a in data['apts'].values())} runways -> {out} ({os.path.getsize(out)//1024} KB)")
