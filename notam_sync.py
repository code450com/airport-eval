"""Daily full NOTAM refresh for the Airport Eval helper's NOTAM database (Cloudflare D1).

Runs once a day from GitHub Actions (.github/workflows/notam-sync.yml). The Cloudflare Worker pulls the
changes every 3 minutes; this job catches what change pulls miss (NOTAMs that simply expire) and fills the
database the first time.

FAA NMS-API production limit: one full load per 24 hours. Pulling each classification once
(DOMESTIC and FDC here) counts as one full load (FAA NMS FAQ).

Only rows that are new or changed are written, and NOTAMs no longer in the full load are deleted, to stay
inside D1's free plan (100,000 rows written per day; each row costs about 2 writes with its index).
A first load bigger than MAX_WRITES stops early and finishes on the next run.

Secrets (GitHub > Settings > Secrets and variables > Actions):
  FAA_CLIENT_ID, FAA_CLIENT_SECRET   the NMS production KEY and SECRET
  CF_ACCOUNT_ID, CF_API_TOKEN        Cloudflare account ID and an API token with D1 Edit
  CF_D1_ID                           the D1 database ID
Optional variable FAA_NMS_HOST (default https://api-nms.aim.faa.gov).
"""
import gzip, io, json, os, re, sys, time
import requests

HOST = os.environ.get("FAA_NMS_HOST", "https://api-nms.aim.faa.gov").rstrip("/")
HOST = re.sub(r"/nmsapi.*$", "", HOST)
CLASSES = [c for c in os.environ.get("NMS_CLASSES", "DOMESTIC,FDC").split(",") if c]
MAX_WRITES = int(os.environ.get("MAX_WRITES", "70000"))
UA = {"User-Agent": "Code450-AirportEval/1.0"}
D1 = "https://api.cloudflare.com/client/v4/accounts/{}/d1/database/{}/query".format(os.environ.get("CF_ACCOUNT_ID", ""), os.environ.get("CF_D1_ID", ""))
CF_H = {"Authorization": "Bearer " + os.environ.get("CF_API_TOKEN", ""), "Content-Type": "application/json"}


def token():
    r = requests.post(HOST + "/v1/auth/token", data={"grant_type": "client_credentials"},
                      auth=(os.environ["FAA_CLIENT_ID"], os.environ["FAA_CLIENT_SECRET"]), headers=UA, timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]


def get_json(url, tok):
    """GET with the bearer token; follows the content link by hand so the token is always sent."""
    h = {"Authorization": "Bearer " + tok, "nmsResponseFormat": "GEOJSON", "Accept": "application/json", **UA}
    r = requests.get(url, headers=h, timeout=600, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        loc = r.headers["Location"]
        r = requests.get(loc if loc.startswith("http") else HOST + loc, headers=h, timeout=900)
    r.raise_for_status()
    b = r.content
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    j = json.loads(b)
    d = j.get("data") if isinstance(j, dict) else None
    if isinstance(d, dict) and d.get("url") and not d.get("geojson"):  # relative content path, 5 minutes to use it
        return get_json(d["url"] if d["url"].startswith("http") else HOST + d["url"], tok)
    return j


def features(j):
    if isinstance(j, list):
        return j
    if isinstance(j, dict):
        if isinstance(j.get("features"), list):
            return j["features"]
        d = j.get("data")
        if isinstance(d, dict) and isinstance(d.get("geojson"), list):
            return d["geojson"]
    return []


def is_apt(ap):
    return bool(re.fullmatch(r"[A-Z0-9]{3,4}", ap)) and not re.fullmatch(r"K?Z[A-Z]{2}", ap)


def gps_area(n, ap, cls):
    t = str(n.get("text") or "")
    return bool(re.search(r"\b(GPS|GNSS)\b", t) and re.search(r"UNREL|UNAVBL|NOT BE AVBL|NOT AVBL|MAY NOT BE AVAILABLE|INTERFERENCE|INTERFERING|JAMMING|SPOOF", t, re.I)
                and (not is_apt(ap) or ap == "GPS" or re.search("INT", cls, re.I) or re.search(r"\bRADIUS\b|\bWI AN AREA\b|\bWI \d+NM\b", t)))


def row(f):
    p = f.get("properties", f) if isinstance(f, dict) else {}
    c = p.get("coreNOTAMData") or {}
    n = c.get("notam")
    if not n:
        return None
    nid = str(n.get("id") or "").replace("NMS_ID_", "")
    ap = str(n.get("icaoLocation") or n.get("location") or "").upper()
    cls = str(n.get("classification") or "")
    if n.get("type") != "C" and gps_area(n, ap, cls):
        ap = "GPS"  # GPS interference areas, read by the Worker's /gps (2026-12-16)
    elif not nid or n.get("type") == "C" or re.search("INT|MIL", cls, re.I) or not is_apt(ap):
        return None
    if not nid:
        return None
    end = str(n.get("effectiveEnd") or "")
    return {"id": nid, "cls": cls, "ap": ap, "end": "" if re.search("PERM", end, re.I) else end,
            "cxl": str(n.get("cancelationDate") or ""), "upd": str(n.get("lastUpdated") or n.get("issued") or ""),
            "j": json.dumps({"notam": n, "notamTranslation": c.get("notamTranslation") or []}, separators=(",", ":"))}


def q(sql, params=None, tries=4):
    for k in range(tries):
        r = requests.post(D1, headers=CF_H, json={"sql": sql, **({"params": params} if params else {})}, timeout=120)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 * (k + 1)); continue
        j = r.json()
        if not j.get("success"):
            raise SystemExit("D1 error: " + json.dumps(j.get("errors"))[:500])
        time.sleep(0.25)  # stay under Cloudflare's API rate limit
        res = j.get("result") or []
        return res[0].get("results", []) if res else []
    raise SystemExit("D1 kept failing")


def lit(v):
    return "'" + str(v).replace("'", "''") + "'"


SCHEMA = [
    "CREATE TABLE IF NOT EXISTS notams (id TEXT PRIMARY KEY, cls TEXT, ap TEXT, eff_end TEXT, cxl TEXT, upd TEXT, j TEXT) WITHOUT ROWID",
    "CREATE INDEX IF NOT EXISTS notams_ap ON notams(ap)",
    "CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT) WITHOUT ROWID",
]


def main():
    for s in SCHEMA:
        q(s)
    tok = token()
    have = {r["id"]: r["upd"] for r in q("SELECT id, upd FROM notams")}
    print(f"database has {len(have)} NOTAMs")
    fresh, seen_cls = {}, set()
    for c in CLASSES:
        j = get_json(f"{HOST}/nmsapi/v1/notams?classification={c}", tok)
        fs = features(j)
        n0 = len(fresh)
        for f in fs:
            r = row(f)
            if r:
                fresh[r["id"]] = r
                seen_cls.add(r["cls"])
        print(f"{c}: {len(fs)} NOTAMs in the full load, {len(fresh) - n0} kept (U.S. airports)")
    if not fresh:
        raise SystemExit("Full load came back empty; nothing changed in the database.")
    changed = [r for r in fresh.values() if have.get(r["id"]) != r["upd"]]
    gone = [i for i in have if i not in fresh]
    if len(have) > 1000 and len(fresh) < 0.5 * len(have):
        print("Full load is less than half the database; not deleting anything this run (FAA answer looks incomplete).")
        gone = []
    print(f"to write: {len(changed)} new or changed, {len(gone)} to delete")
    writes = 0
    # deletes only within the classifications this load covered (the Worker's change pulls may hold others)
    for k in range(0, len(gone), 200):
        part = gone[k:k + 200]
        q(f"DELETE FROM notams WHERE id IN ({','.join(lit(i) for i in part)}) AND cls IN ({','.join(lit(c) for c in seen_cls)})")
        writes += 2 * len(part)
    batch, size = [], 0
    done = 0

    def flush():
        nonlocal batch, size, writes, done
        if not batch:
            return
        q("INSERT INTO notams (id, cls, ap, eff_end, cxl, upd, j) VALUES " + ",".join(batch) +
          " ON CONFLICT(id) DO UPDATE SET cls=excluded.cls, ap=excluded.ap, eff_end=excluded.eff_end, cxl=excluded.cxl, upd=excluded.upd, j=excluded.j")
        writes += 2 * len(batch); done += len(batch); batch, size = [], 0

    for r in changed:
        if writes + 2 * (len(batch) + 1) > MAX_WRITES:
            print(f"stopping at {done} rows to stay under the daily write limit; the rest come next run")
            break
        v = "(" + ",".join(lit(r[x]) for x in ("id", "cls", "ap", "end", "cxl", "upd", "j")) + ")"
        if len(v) > 90000:
            print("skipping one very large NOTAM", r["id"]); continue
        if size + len(v) > 90000:
            flush()
        batch.append(v); size += len(v)
    flush()
    complete = done == len(changed)
    q("INSERT INTO meta (k, v) VALUES ('full_at', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
      [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())] if complete else [""])
    print(f"wrote {done} rows, deleted {len(gone)}, about {writes} D1 row writes{'' if complete else ' (partial: run again tomorrow)'}")


if __name__ == "__main__":
    main()
