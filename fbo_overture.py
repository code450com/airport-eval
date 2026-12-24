#!/usr/bin/env python3
"""Build fbos.json: FBOs and handlers at every airport in data.js / world.js, from Overture Maps places.

Steven 2026-12-20: "The taxi routes aren't finding a lot of FBOs; any way to increase the database?"
The app already asks OpenStreetMap live and reads Chart Supplement remarks. Most FBOs aren't mapped
in OpenStreetMap, and remarks have no map position, so the Taxi route had few places to start from.
Overture Maps places (Meta, Microsoft, Foursquare and others, CDLA-Permissive-2.0 / ODbL) list most
FBOs with a phone number and a map pin. This job keeps the ones that look like an FBO or handler and
sit on or next to an airport, and writes them per airport:

  fbos.json = {"rel": "2026-12-16.0", "built": "...", "a": {lid: [[name, phone, lat, lon, web], ...]}}

Runs weekly from .github/workflows/fbo-data.yml (Overture publishes monthly). Needs: pip install pyarrow numpy
Reads the places theme straight from the public S3 bucket, only the columns it needs (~5 min on a runner).
"""
import json, math, os, re, sys, time, urllib.request
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as pafs

BUCKET = "overturemaps-us-west-2"
US = set()  # FAA airport ids (data.js): filled in main()
ROOT = os.path.dirname(os.path.abspath(__file__))

# Names that are an FBO chain or handler on their own (only counted when the category is not obviously unrelated:
# "Signature Hair by Gigi" and "Atlantic Hardware" sit next to Teterboro too).
BRAND = re.compile(r"""\b(signature\s+(flight\s+support|aviation)|atlantic\s+aviation|million\s+air|sheltair|wilson\s+air|tac\s+air|
  clay\s+lacy|jet\s+aviation|meridian(\.aero|\s+(teterboro|jet|aviation))|ross\s+aviation|modern\s+aviation|cutter\s+aviation|banyan\s+air|
  pentastar|galaxy\s+(fbo|aviation)|avflight|lynx\s+(fbo|aviation)|mercury\s+air\s+cent|henriksen\s+jet|elliott\s+aviation|xjet|jetex|
  execujet|universal\s+aviation|skyservice|luxaviation|tag\s+aviation|harrods\s+aviation|swissport\s+executive|fontainebleau\s+aviation|
  avcenter|saker\s+aviation|odyssey\s+aviation|lane\s+aviation|hawthorne\s+global|jet\s+linx\s+(fbo|aviation)|pinnacle\s+aviation|
  wright\s+aviation|world\s+fuel\s+services|epic\s+fbo|cirrus\s+aviation\s+services|desert\s+jet|sun\s+air\s+jets|keystone\s+aviation|
  western\s+aircraft|landmark\s+aviation|piedmont\s+hawthorne|general\s+aviation\s+terminal|private\s+aviation\s+terminal|
  rectrix|ok3\s+air|jet\s+cent(er|re)|air\s+cent(er|re))\b""", re.I | re.X)
# FBO words strong enough on their own when the place is an aviation business
STRONG = re.compile(r"\b(fbo|f\.b\.o\.|fixed\s+base|flight\s+support|executive\s+(air\s+)?terminal|private\s+(jet\s+)?terminal|"
                    r"ga\s+terminal|business\s+aviation\s+(centre|center|terminal)|aviation\s+services?|aero\s+services?|"
                    r"air\s+services?|flight\s+services?|jet\s+services?|executive\s+aviation|aviation\s+cent(er|re)|ground\s+handling|handling)\b", re.I)
# Weaker: an aviation word, only if Overture itself files the place as an airport building
WEAK = re.compile(r"\b(aviation|aero|air|jet|jets|terminal)\b", re.I)
AV_CAT = {"airport", "airport_terminal", "airport_lounge", "private_jet_charter", "airline", "aircraft_service",
          "air_transport_facility_or_service", "lounge", "fueling_station", "gas_station", None}
AIRPORT_BLDG = {"airport", "airport_terminal", "airport_lounge"}
# Not an FBO, whatever else the name says
HARD = re.compile(r"\b(cater|catering|school|academy|institute|university|college|museum|hall of fame|limo|limousine|police|sheriff|"
                  r"faa\b|federal aviation|tsa\b|hertz|avis\b|car rental|rent a car|gym|fitness|instrument|radio|avionic|detail|"
                  r"club|simulator|insurance|broker|museum|exploration|kart|hotel|inn\b|suites|restaurant|cafe|grill|diner|"
                  r"shuttle|luggage|church|clinic|medical|medicine|dentist|law\b|cleaning|duct|hair|beauty|salon|plywood|hardware|"
                  r"hvac|cooling|real estate|realty|jet ?card|lease|leasing|capital|finance|loans?\b|water ?jet|jet ?ski|jetro|"
                  r"patio|gate\s+[a-z]?\d|baggage|security checkpoint|parking|"
                  # Steven 2026-12-22 (KLGA showed "Ozark Air Lines"): airline desks, cargo/warehouse firms and offices that the
                  # aviation words let through
                  r"check[\s-]?in|ticket|counter\b|boarding|crew room|crew reporting|first class|business class|super elite|salle d|ruang tunggu|"
                  r"\bflight\s+(?:[a-z]{2}\s?)?\d{2,4}\b|operations control|\bocc\b|material handling|bulk handling|logistic|air\s*\+\s*ocean|"
                  r"air-rail|rail station|traffic control|flight service station|civil air patrol|air (national )?guard|air mobility command|wyndham|marriott|hyatt|aloft|sheraton|westin|radisson|motel|reserve station|"
                  r"aviation security|security service|directorate|aviation administration|civil aviation|aviation department|^city of\b|"
                  r"playground|gallery|no longer in business|forever living|cooperative|employees|worldwide flight|\bwfs\b|allied aero|allied aviation)", re.I)
# Airlines (their desks and offices show up as "Air Canada", "Delta Air Lines"); dropped unless the name is an FBO chain
# ("KLM Jet Center" and "Delta Jet Center" are real FBOs and don't match these).
AIRLINE = re.compile(r"\b(air\s+lines?|airlines?|airways|air canada|air france|air india|air ?asia|air transat|air new zealand|air arabia|"
                     r"air astana|air botswana|air china|air corsica|air serbia|air seychelles|air tanzania|air mauritius|air nostrum|air inuit|"
                     r"air innuit|air tahiti|air europa|aer lingus|air lingus|air kbz|air korea|air choice one|allegiant|lufthansa|eva air|jeju air|"
                     r"go air|batik air|nok air|vietjet|cebu pacific|malindo|tiger ?air|t'way|turkish air|swiss air|thai air|tap air|calm air|"
                     r"endeavor air|colgan air(?!\s+services?)|kalitta|surf air|boutique air|sounds air|jet ?star|express ?jet|horizon air|oman air|gulf air|"
                     r"kam air|bek air|azman air|onur air|first air|royal air maroc|vieques air link|delta air\b|united airlines|american airlines|"
                     r"southwest airlines|alaska air\b|spirit air|frontier air(lines)?\b|sun country|westjet(?!\s+air\s+cent)|porter air|"
                     r"ozark air|pelita air|trigana air|gatari air|bassaka air|cinnamon air|penobscot island air)\b", re.I)
# Ground handlers that work for the airlines (ramp, cabin, wheelchairs), not for business jets, at U.S. airports.
# Abroad the same companies are often the GA handling agent (Menzies, Swissport), so they stay there.
US_AIRLINE_HANDLER = re.compile(r"\b(prime\s*flight|menzies|swissport(?!\s+executive)|dnata|unifi\b|g2 secure|prospect airport|eulen|huntleigh|"
                                r"aircraft service international|\basig\b|gate gourmet|piedmont airlines|envoy\b)", re.I)
# Not an FBO unless the name is a known FBO chain
SOFT = re.compile(r"\b(tower|atct|customs|cbp|parts|supply|supplies|paint|interior|upholster|sales|engine|propeller|repair|maintenance|"
                  r"mro|training|storage|consult|engineering|manufactur|aerospace|freight|cargo|courier|fedex|ups\b|dhl|heliport|"
                  r"seaplane|vertiport|airport|international|airfield|\bfield\b|tours?\b|flightseeing|skydiv|balloon|drone|"
                  r"lounge|centurion|priority pass|netjets|flexjet|wheels up|vistajet|xojet|airlines?\b|airways\b|jet ?blue|"
                  r"charters?\b|research|dassault|gulfstream|bombardier|embraer|textron|cessna|boeing|airbus|ibm\b|flight ops|"
                  r"flight department|national guard|air force|army|navy|coast guard|fire|rescue|medevac|life ?flight|care ?flight|"
                  r"angel|air ?ambulance|air terminal|air ?port\b|air ?strip|authority|\bunit\b|air traffic|naval|air base|air station|\bbase\b|"
                  r"office|\bpark\b|cape air|lion air|niugini|forest service|smokejumper|air center at thaden|harbor|private jets?$|jets$|systems|technolog|solutions|group$|holdings|"
                  r"management|services? inc$|llc$|inc\.?$|corp\.?$|ltd\.?$)", re.I)
# Passenger terminals at airline airports ("Terminal 2"); a terminal only counts with one of these words
PAX_TERM = re.compile(r"\bterminal\b", re.I)
BIZ_TERM = re.compile(r"\b(executive|private|corporate|business|general aviation|ga|fbo|jet|vip\s+terminal\s*$|signature|jetex|ocean sky|harrods|tag)\b", re.I)
BAD_CAT = re.compile(r"school|restaurant|hotel|salon|automotive|car_|store|shop|museum|church|police|government|caterer|"
                     r"manufacturer|engineering|health|medical|dentist|legal|financial|insurance|real_estate|home_service|"
                     r"warehouse|freight|trucking|storage|cleaning|gym|club|bar$|cafe|food|wholesal|music|park|education|"
                     r"telecommunications|building_or_construction|rental|laboratory|travel_agent|contractor|aircraft_dealer|"
                     r"aircraft_parts|aircraft_manufacturer|corporate_or_business_office", re.I)


# quick name pre-filter run inside Arrow before the rows become Python dicts
PRE = r"(?i)\b(fbo|f\.b\.o|fixed base|aviation|aero|air|jet|jets|flight|hangar|terminal|handling|signature|sheltair|pentastar|avflight|xjet|jetex|execujet|skyservice|luxaviation|avcenter|rectrix|meridian)"


def is_fbo(name, cat, tax):
    if not name or HARD.search(name):
        return False
    if AIRLINE.search(name) and not BRAND.search(name) and not re.search(r"\b(fbo|f\.b\.o\.?|fixed base|jet cent(er|re)|executive)\b", name, re.I):
        return False
    brand = BRAND.search(name) or re.search(r"\b(fbo|f\.b\.o\.?|fixed base)\b", name, re.I)
    bad = (cat and BAD_CAT.search(cat)) or (tax and BAD_CAT.search(tax))
    if brand:
        # a chain name filed under a shop/office category is still the FBO at many airports (Jet Aviation PBI is "aircraft_dealer");
        # only drop it when the category is plainly not aviation
        return not (bad and re.search(r"salon|restaurant|hotel|automotive|car_|real_estate|home_service|hardware|food|music", (cat or "") + (tax or "")))
    if bad or SOFT.search(name):
        return False
    if PAX_TERM.search(name) and not BIZ_TERM.search(name):
        return False
    if STRONG.search(name) and (cat in AV_CAT or tax in AV_CAT):
        return True
    return bool(WEAK.search(name)) and (cat in AIRPORT_BLDG or tax in AIRPORT_BLDG)


def load_js(path):
    s = open(path, encoding="utf-8").read()
    return json.loads(s[s.index("=") + 1:].rstrip().rstrip(";"))


def airports():
    """[(key, lat0, lat1, lon0, lon1)] box around each airport's runway ends, about 1.5 km out."""
    out = []
    D = load_js(os.path.join(ROOT, "data.js"))["apts"]
    for lid, a in D.items():
        e = [(x[1], x[2]) for r in a.get("r", []) for x in (r[14] if len(r) > 14 and r[14] else []) if isinstance(x, list) and len(x) > 2 and x[1] is not None and x[2] is not None]
        if e:
            out.append((lid, e))
    try:
        W = load_js(os.path.join(ROOT, "world.js"))["apts"]
    except Exception:
        W = {}
    for icao, a in W.items():
        if icao in D:
            continue
        e = [(x[1], x[2]) for r in a.get("r", []) for x in r[5:7] if isinstance(x, list) and len(x) > 2 and x[1] is not None and x[2] is not None]
        if not e and a.get("la") is not None:
            e = [(a["la"], a["lo"])]
        if e:
            out.append((icao, e))
    B = []
    for k, e in out:
        la = [p[0] for p in e]; lo = [p[1] for p in e]; m = 0.014; ml = m / max(0.2, math.cos(math.radians(sum(la) / len(la))))
        B.append((k, min(la) - m, max(la) + m, min(lo) - ml, max(lo) + ml, sum(la) / len(la), sum(lo) / len(lo)))
    return B


def latest_release(s3):
    sel = pafs.FileSelector(BUCKET + "/release/", recursive=False)
    rel = sorted(i.base_name for i in s3.get_file_info(sel) if i.type == pafs.FileType.Directory)
    return rel[-1]


def main():
    t0 = time.time()
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    s3 = pafs.S3FileSystem(anonymous=True, region="us-west-2", **({"proxy_options": proxy} if proxy else {}))
    rel = os.environ.get("OVERTURE_RELEASE") or latest_release(s3)
    print("Overture release", rel)
    B = airports()
    US.update(load_js(os.path.join(ROOT, "data.js"))["apts"])
    print(len(B), "airports")
    # 0.1 degree grid -> airport boxes that touch it
    G = {}
    for i, b in enumerate(B):
        for gy in range(math.floor(b[1] * 10), math.floor(b[2] * 10) + 1):
            for gx in range(math.floor(b[3] * 10), math.floor(b[4] * 10) + 1):
                G.setdefault((gy, gx), []).append(i)
    path = f"{BUCKET}/release/{rel}/theme=places/type=place/"
    files = sorted(i.path for i in s3.get_file_info(pafs.FileSelector(path)) if i.path.endswith(".parquet"))
    cols = {"id": ds.field("id"), "n": ds.field("names", "primary"), "c": ds.field("basic_category"), "t": ds.field("taxonomy", "primary"),
            "x": ds.field("bbox", "xmin"), "y": ds.field("bbox", "ymin"), "ph": ds.field("phones"), "w": ds.field("websites"),
            "cf": ds.field("confidence"), "st": ds.field("operating_status")}
    raw_in = os.environ.get("RAW_IN")
    if raw_in:
        files = [raw_in]
    want = np.array([gy * 100000 + gx for gy, gx in G], dtype=np.int64)
    found = {}
    for fi, f in enumerate(files):
        for att in range(4):
            if raw_in:
                R = [json.loads(l) for l in open(raw_in)]; break
            try:
                T = ds.dataset(f, filesystem=s3, format="parquet").to_table(columns=cols)
                break
            except Exception as e:
                print("retry", f, e); time.sleep(10 * (att + 1))
        else:
            raise SystemExit("could not read " + f)
        if not raw_in:
            x = T.column("x").to_numpy(zero_copy_only=False); y = T.column("y").to_numpy(zero_copy_only=False)
            gk = np.floor(y * 10).astype(np.int64) * 100000 + np.floor(x * 10).astype(np.int64)
            near = np.isin(gk, want)
            nm = pc.fill_null(pc.match_substring_regex(T.column("n"), PRE), False)
            R = T.filter(pc.and_(pa.array(near), nm)).to_pylist()
            if os.environ.get("RAW_DUMP"):
                with open(os.environ["RAW_DUMP"], "a") as fh:
                    for r in R:
                        fh.write(json.dumps(r) + "\n")
        n = 0
        for r in R:
            if (r["st"] or "open") != "open" or (r["cf"] or 0) < 0.4 or not is_fbo(r["n"], r["c"], r["t"]):
                continue
            la, lo = r["y"], r["x"]
            best = None
            for i in G.get((math.floor(la * 10), math.floor(lo * 10)), []):
                b = B[i]
                if b[1] <= la <= b[2] and b[3] <= lo <= b[4]:
                    d = (la - b[5]) ** 2 + ((lo - b[6]) * math.cos(math.radians(la))) ** 2
                    if best is None or d < best[0]:
                        best = (d, b[0])
            if not best:
                continue
            if best[1] in US and US_AIRLINE_HANDLER.search(r["n"]):
                continue
            ph = next((p for p in (r["ph"] or []) if p), "")
            web = next((w for w in (r["w"] or []) if w), "")
            nm = re.sub(r"\s+[-\u2013|]\s+.*?\b(airport|airfield|field|int'?l|international|aeropuerto|a[ée]roport)\b.*$", "", r["n"].strip(), flags=re.I)
            found.setdefault(best[1], []).append({"n": nm.strip() or r["n"].strip(), "ph": ph, "la": la, "lo": lo, "w": web, "cf": r["cf"] or 0})
            n += 1
        print(f"{fi + 1}/{len(files)} {f.rsplit('/', 1)[-1][:12]} kept {n}  ({time.time() - t0:.0f}s)")
    A = {}
    for k, L in found.items():
        L.sort(key=lambda p: -p["cf"])
        keep = []
        for p in L:
            dig = re.sub(r"\D", "", p["ph"])[-10:]
            nk = re.sub(r"[^a-z]", "", p["n"].lower())[:14]
            dup = False
            for q in keep:
                dm = math.hypot(p["la"] - q["la"], (p["lo"] - q["lo"]) * math.cos(math.radians(p["la"]))) * 111000
                if (dig and dig == re.sub(r"\D", "", q["ph"])[-10:]) or (nk and nk == re.sub(r"[^a-z]", "", q["n"].lower())[:14] and dm < 600):
                    dup = True; break
            if not dup:
                keep.append(p)
        A[k] = [[p["n"][:60], p["ph"][:24], round(p["la"], 6), round(p["lo"], 6), p["w"][:120]] for p in keep[:12]]
    out = {"rel": rel, "built": time.strftime("%Y-%m-%d", time.gmtime()), "src": "Overture Maps Foundation places (CDLA-Permissive-2.0 / ODbL)",
           "a": dict(sorted(A.items()))}
    with open(os.path.join(ROOT, "fbos.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"), ensure_ascii=False)
    print(f"fbos.json: {sum(len(v) for v in A.values())} FBOs at {len(A)} airports, {os.path.getsize(os.path.join(ROOT, 'fbos.json')) // 1024} KB, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
