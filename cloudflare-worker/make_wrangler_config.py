"""Builds cloudflare-worker/wrangler.json from the LIVE Worker's settings, just before each deploy.

Why: the Worker's settings (D1/KV bindings, cron schedules, compatibility date, logs) were set by hand in the
Cloudflare dashboard. A deploy replaces them with whatever the config says, so this copies them from the live
Worker first. The deploy then changes only the code. Secrets (FAA_CLIENT_ID/SECRET, RESEND_KEY, STATS_KEY,
OPENSKY_*) and plain dashboard variables (FAA_NMS_HOST, SYNC_FROM, ...) are never in this repo: wrangler keeps
secrets on every deploy, and keep_vars keeps the plain variables.

If the live Worker has a binding type this script doesn't know, it stops so the deploy can't drop it.
Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in the environment.
"""
import json, os, sys, urllib.request

NAME = "airport-eval-wx"
HERE = os.path.dirname(os.path.abspath(__file__))
acct, tok = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip(), os.environ["CLOUDFLARE_API_TOKEN"].strip()


def get(path):
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{acct}/workers/scripts/{NAME}/{path}",
                                 headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    if not j.get("success"):
        sys.exit(f"Cloudflare said no to {path}: {j.get('errors')}")
    return j["result"]


s = get("settings")
crons = [c["cron"] for c in (get("schedules").get("schedules") or [])]

cfg = {
    "name": NAME,
    "main": "worker.js",
    "workers_dev": True,
    "keep_vars": True,
    "minify": False,
    "compatibility_date": s.get("compatibility_date") or "2024-09-23",
    "triggers": {"crons": crons},
}
if s.get("compatibility_flags"):
    cfg["compatibility_flags"] = s["compatibility_flags"]

d1, kv, kept, unknown = [], [], [], []
for b in s.get("bindings") or []:
    t, n = b.get("type"), b.get("name")
    if t == "d1":
        d1.append({"binding": n, "database_id": b.get("id") or b.get("database_id")})
    elif t == "kv_namespace":
        kv.append({"binding": n, "id": b["namespace_id"]})
    elif t == "ai":
        pass  # re-added below
    elif t in ("secret_text", "plain_text", "json"):
        kept.append(f"{n} ({t})")  # kept by wrangler (secrets) and keep_vars (plain/json)
    else:
        unknown.append(f"{n} ({t})")
if unknown:
    sys.exit("The live Worker has bindings this deploy doesn't know how to keep: " + ", ".join(unknown) +
             ". Add them to make_wrangler_config.py before deploying.")
cfg["ai"] = {"binding": "AI"}  # Workers AI for the picture reader fallback (free 10,000 neurons a day); unused unless called
if d1:
    cfg["d1_databases"] = d1
if kv:
    cfg["kv_namespaces"] = kv

obs = s.get("observability")
if isinstance(obs, dict) and "enabled" in obs:
    o = {k: obs[k] for k in ("enabled", "head_sampling_rate") if k in obs}
    if isinstance(obs.get("logs"), dict):
        o["logs"] = {k: obs["logs"][k] for k in ("enabled", "head_sampling_rate", "invocation_logs") if k in obs["logs"]}
    cfg["observability"] = o
if s.get("logpush"):
    cfg["logpush"] = True
pl = s.get("placement") or {}
if pl.get("mode") == "smart":
    cfg["placement"] = {"mode": "smart"}
tails = [t.get("service") for t in (s.get("tail_consumers") or []) if t.get("service")]
if tails:
    cfg["tail_consumers"] = [{"service": t} for t in tails]

with open(os.path.join(HERE, "wrangler.json"), "w") as f:
    json.dump(cfg, f, indent=2)

print("Live settings copied into wrangler.json:")
print("  D1:", ", ".join(f"{x['binding']}" for x in d1) or "none")
print("  KV:", ", ".join(f"{x['binding']}" for x in kv) or "none")
print("  Crons:", ", ".join(crons) or "none")
print("  Compatibility date:", cfg["compatibility_date"], cfg.get("compatibility_flags", ""))
print("  Kept untouched (secrets / dashboard variables):", ", ".join(kept) or "none")
