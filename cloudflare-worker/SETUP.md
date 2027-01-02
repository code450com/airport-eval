# Set up the Cloudflare helper (about 10 minutes, free)

The Airport Eval page can't fetch PIREPs from aviationweather.gov by itself, because that site blocks requests from other websites. This small Cloudflare "Worker" fetches them for the page. It may also be needed for TFRs. It answers only your site and only three addresses.

> **Automatic deploys (since 2026-12-16).** No more pasting. `worker.js` lives in the GitHub repo at
> `cloudflare-worker/worker.js`; when it changes on main, the GitHub Action **Deploy Cloudflare Worker** puts it live.
> Before each deploy it copies the live Worker's bindings (DB, DISPATCH, PUSH), cron triggers and settings, so only
> the code changes. Secrets and dashboard variables stay in Cloudflare and are never touched. To redeploy by hand:
> GitHub > Actions > Deploy Cloudflare Worker > Run workflow. Needs repo secrets `CLOUDFLARE_API_TOKEN`
> (Cloudflare token from the "Edit Cloudflare Workers" template) and `CLOUDFLARE_ACCOUNT_ID`.
> Where the steps below say "paste worker.js", that now happens by itself; the binding/secret steps still apply.

## 1. Make the account
1. Go to https://dash.cloudflare.com/sign-up and sign up with your email. The free plan is enough (100,000 requests a day).
2. Confirm your email.

## 2. Create the Worker
1. In the Cloudflare dashboard, open **Workers & Pages** in the left menu.
2. Click **Create**, then **Create Worker** (pick the "Hello World" starter if asked).
3. Name it something like `code450-wx`, then click **Deploy**.
4. Click **Edit code**.
5. Delete everything in the editor, then paste in the whole of `worker.js` from this folder.
6. Click **Deploy** (top right).

## 3. Copy its address
At the top of the Worker's page you'll see its address, like:

`https://code450-wx.YOUR-NAME.workers.dev`

Send that address back here. I'll put it into `index.html` as `HELPER_URL` (near the top of the hazards section). The PIREPs tile and, if needed, the TFRs tile will then start working on the live site.

## 4. Check it (optional)
Open `https://code450-wx.YOUR-NAME.workers.dev/pirep?id=KDEN` in your browser. You should see **"Not allowed from this site"**. That's correct: it only answers your Airport Eval page. A typo gives "Not found".

## Notes
- Allowed site: `https://code450com.github.io` (the Squarespace page shows that site in a frame, so it's covered). If you ever move the tool to your own domain, add it to `ALLOWED_ORIGINS` at the top of `worker.js` and deploy again.
- Answers are cached for 5 minutes (PIREPs) and 10 minutes (TFRs), so busy days still make only a few requests to the FAA and NWS.
- aviationweather.gov asks for no more than 100 requests a minute. The cache keeps the Worker well under that.

## 5. Update the Worker after a new version (Dec 8)
`worker.js` now also has routes for FAA airport status (`/nas`), NOTAMs (`/notam`) and D-ATIS (`/datis`).
1. Open your Worker (`airport-eval-wx`) in **Workers & Pages**, click **Edit code**.
2. Select everything in the editor, paste in the new `worker.js`, and click **Deploy**.
The FAA Airport Status tile and the D-ATIS on the METAR tile work as soon as this is deployed. Nothing to sign up for. (If you already pasted an earlier copy today, paste this one again: it adds `/datis`.)

## 6. NOTAMs: the FAA NMS-API key
The Worker now uses the FAA's NOTAM Management Service (NMS-API). It gets a 30-minute sign-in token with your key, keeps reusing it, and saves each airport's NOTAMs for 10 minutes.
1. In Cloudflare, open your Worker, click **Edit code**, replace everything with the new `worker.js`, and click **Deploy**.
2. Open **Settings → Variables and Secrets**, click **Add**, choose type **Secret**, and add (from the FAA spreadsheet):
   - `FAA_CLIENT_ID` = the **KEY** value
   - `FAA_CLIENT_SECRET` = the **SECRET** value
   Never paste these into the page, GitHub, chat or email.
3. Click **Deploy**. The NOTAMs tile switches from the search link to the live list on its own. While the Worker uses the FAA test system, the tile says **TEST DATA**.
4. **Going live later:** when the FAA moves you to production, add a plain (not secret) variable `FAA_NMS_HOST` = `https://api-nms.aim.faa.gov` and replace the two secrets with the production KEY and SECRET if the FAA gives new ones. The TEST DATA label goes away by itself.
   Before that, ask the FAA (7-AWA-NAIMES@faa.gov) whether looking up one airport when a visitor asks, saved for 10 minutes, is OK in production. Their FAQ allows one update pull every 3 minutes and one full download a day without extra approval.
If the tile shows the search link instead of NOTAMs, open the Worker's **Logs**: "NOTAM service: token 401" means the KEY or SECRET is wrong; "notams 429" means the FAA's rate limit.
The key stays inside Cloudflare. It is never in the page or on GitHub.

## 7. Update the Worker for the trip, route and map features (Dec 8)
`worker.js` now also has bulk weather routes: `/metar`, `/taf`, `/metars` (METARs in a map area), `/pireps` (PIREPs in a map area), `/gairmet` and `/spc` (storm outlook).
1. Open your Worker (`airport-eval-wx`) in **Workers & Pages**, click **Edit code**.
2. Select everything in the editor, paste in the new `worker.js`, and click **Deploy**.
Nothing to sign up for. Until this is deployed, the route checks still work but leave out G-AIRMETs and PIREPs, the map's G-AIRMET, PIREP, METAR and SPC layers say "didn't load", and Find an Alternate and Takeoff Alternate read only the 8 nearest airports' TAFs.

## 8. Update the Worker for CWAs and international SIGMETs (Dec 9)
`worker.js` now also has `/cwa` (Center Weather Advisories) and `/isigmet` (international SIGMETs) for the Route Map.
1. Open your Worker in **Workers & Pages**, click **Edit code**.
2. Select everything, paste in the new `worker.js`, and click **Deploy**.
Until then those two map layers say "didn't load". Everything else keeps working.

## 9. NOTAMs in production (FAA NMS, free plan: Worker + daily GitHub job)
The FAA's production rules allow one pull of changes every 3 minutes and one full download a day. So in production the Worker never looks up an airport at the FAA. It keeps its own copy of U.S. airport NOTAMs in a free Cloudflare D1 database: the Worker pulls the changes every 3 minutes, and a GitHub job does the full refresh once a day.

**A. Make the database (Cloudflare)**
1. Cloudflare dashboard → **Storage & Databases → D1** → **Create database**. Name it `airport-eval-notams`. Copy its **Database ID**.
2. Open the database → **Console**, paste this and click **Execute**:
```
CREATE TABLE IF NOT EXISTS notams (id TEXT PRIMARY KEY, cls TEXT, ap TEXT, eff_end TEXT, cxl TEXT, upd TEXT, j TEXT) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS notams_ap ON notams(ap);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT) WITHOUT ROWID;
```

**B. Connect the Worker**
1. Replace the Worker code with the new `worker.js` and click **Deploy**.
2. Worker → **Settings → Bindings → Add → D1 database**. Variable name `DB`, database `airport-eval-notams`. Save.
3. Worker → **Settings → Variables and Secrets**: change `FAA_CLIENT_ID` and `FAA_CLIENT_SECRET` to the **production** KEY and SECRET, and add a plain variable `FAA_NMS_HOST` = `https://api-nms.aim.faa.gov`.
4. Worker → **Settings → Triggers → Cron Triggers → Add**: `*/3 * * * *` (every 3 minutes). Deploy.
Once `DB` is connected the Worker answers NOTAMs only from the database (no TEST DATA label). Without `DB` it goes back to test mode.

**C. The daily full refresh (GitHub)**
1. Cloudflare: **My Profile → API Tokens → Create Token → Custom token**. Permission: **Account · D1 · Edit**, for your account. Copy the token. Your **Account ID** is on the Workers & Pages overview page (right side).
2. GitHub repo `code450com/airport-eval` → **Settings → Secrets and variables → Actions → New repository secret**, add five:
   - `FAA_CLIENT_ID`, `FAA_CLIENT_SECRET` (production KEY and SECRET)
   - `CF_ACCOUNT_ID`, `CF_API_TOKEN`, `CF_D1_ID` (the database ID from A.1)
3. Upload `notam_sync.py` to the repo root, and create `.github/workflows/notam-sync.yml` with **Add file → Create new file** (paste the file's text; web upload skips the hidden `.github` folder).
4. **Actions → NOTAM daily full refresh → Run workflow** once to fill the database. It then runs daily at 08:41 UTC.

**Free-plan limits to know**
- D1 free allows 100,000 row writes a day. The job writes only new or changed NOTAMs, and stops at 70,000 writes; if the first fill is bigger, it finishes the next day (the log says "partial").
- Free Workers get 10 ms of computing per run. The 3-minute change pull is small, so it should fit; if the Worker's log shows "exceeded CPU", that's the sign to move to the $5 plan.
- Only U.S. airport NOTAMs (Domestic and FDC) are kept; international and military ones are skipped, as are center (ARTCC) NOTAMs.

**Checking it**: in D1 → Console run `SELECT k, v FROM meta;` → `delta_at` (last 3-minute pull), `full_at` (last full refresh), `delta_err` (last problem, if any).

## Files to upload to GitHub with this version
(Dec 9: also `notam_sync.py` at the root and `.github/workflows/notam-sync.yml`, see step 9.)
- `index.html` (changed)
- `airspace.js` (new: ARTCC and FIR outlines)
- the `leaflet` folder (new: the map library, with its license)
- `cloudflare-worker/worker.js` and `SETUP.md` (for your records; the Worker itself runs at Cloudflare)

## Briefing alerts (web push), added 2026-12-12

The KV namespace **airport-eval-push** already exists. In the Cloudflare dashboard:

1. Workers & Pages > **airport-eval-wx** > Settings > Bindings > Add binding > KV namespace. Variable name `PUSH`, namespace `airport-eval-push`. Save.
2. Same Worker > Settings > Trigger events (Cron Triggers) > Add > Cron expression `*/5 * * * *`. Save. (If a 3-minute NOTAM cron is ever added, alerts run on that one too.)
3. Edit code > paste the new worker.js > Deploy.

No secret is needed: the Worker makes its own push key pair the first time and keeps it in KV.
Phone: open https://code450com.github.io/airport-eval/ in Safari > Share > Add to Home Screen, open it from the Home Screen,
then My trips > Turn on alerts (iOS 16.4 or later). A test alert arrives right away.

Watch List alerts (added 2026-12-12) need no new steps: same PUSH binding and cron. The Worker checks each phone's Watch List
once an hour (Open-Meteo, all airports in one request, plus NWS alerts per U.S. airport) and alerts once when a trigger first trips.

## Dispatch (trips and crew), added 2026-12-12

The D1 database **airport-eval-dispatch** already exists (its tables are made automatically on first use). In the Cloudflare dashboard:

1. Workers & Pages > **airport-eval-wx** > Settings > Bindings > Add binding > **D1 database**. Variable name `DISPATCH`, database `airport-eval-dispatch`. Save.
2. Edit code > paste the new worker.js > Deploy.

No new cron: Dispatch alerts go out on the existing 5-minute cron, using the same push keys as briefing alerts (PUSH binding).
Then on the site: My Trips > Set up Dispatch (you become the admin and get a one-time recovery code; save it).
Add people in Roster & invites, send each an invite link, add aircraft, then + New trip.

## Feature use counts and your Stats window (added 2026-12-12)

The page now counts which tiles and tools pilots open (anonymous: just the tile's short name and the date). The counts live in the same
D1 database as Dispatch, so the Worker must have **DISPATCH** bound (see the Dispatch section above). The Worker makes its table
(`use_day`) by itself on first use.

1. Paste the new worker.js into the Worker and Deploy.
2. Add the secret for your private Stats window: Worker › Settings › Variables and Secrets › Add › Type **Secret**,
   name `STATS_KEY`, value: any long password you make up (for example 20+ letters and numbers). Deploy.
3. Open `https://code450com.github.io/airport-eval/?stats`, type that same key once. It's saved on that device only.
   After that, Customize › Feature counts has an "Open my stats" button.

Without STATS_KEY the counting and the "Pilots this week" line in Resources still work; only the Stats window is locked.

## Sync my devices (email sign-in code), added 2026-12-15

Pilots sign in with their email on each device (Customize › Sync my devices) and get a 6-digit code by email. My Trips, the briefing
schedule, saved routes, airplanes and the Watch List then sync between their devices. It uses the same D1 database as Dispatch
(DISPATCH, already bound); the Worker makes its tables (s_users, s_codes, s_devs, s_items, s_rate) by itself.

Email is sent through Resend (free: 3,000 emails a month, 100 a day; the Worker stops at 90 a day).

1. Sign up at https://resend.com (free plan). API Keys › Create API key, permission "Sending access". Copy the key (starts with re_).
2. Cloudflare › Workers & Pages › **airport-eval-wx** › Settings › Variables and Secrets › Add › Type **Secret**, name `RESEND_KEY`, value = that key.
3. Edit code › paste the new worker.js › Deploy.
4. Try it right away: until you add a domain, codes come from onboarding@resend.dev, and Resend only delivers those to the email
   address of your own Resend account. So sign in with that address on your iPhone, then on your iPad.
5. For other pilots: Resend › Domains › Add domain (for example code7700.com), add the DNS records it shows at your domain's DNS host,
   wait for Verified. Then in the Worker add a plain variable (Type Text) `SYNC_FROM` = `Airport Eval <signin@code7700.com>` and Deploy.

Without RESEND_KEY the page says "Email sign-in isn't switched on in the site's helper yet." Limits per email: one code every 45 s, 5 an hour;
12 an hour per network; 5 tries per code; codes last 10 minutes. The synced copy is plain JSON in D1, readable from your Cloudflare account.

## Severe storms (/storm), 2026-12-16

Paste the new worker.js (Edit code, select all, paste, Deploy). Nothing else to set up: no keys, no bindings.
- `/storm` gives the page live tornado/severe thunderstorm watches (NWS GIS), SPC mesoscale discussions with the chance of a watch, and SPC storm reports, cached 5 minutes. Without it the page uses the hourly copy from the airport-eval-layers job (storms.json), so it still works, just up to an hour behind.
- The Watch List alert cron now also reads storms.json: an SPC Enhanced risk or higher, a watch, or a "watch 60%+ likely" discussion at a watched airport counts as HANGAR, with the reason named.

## Drive times with typical traffic (TomTom, optional)

Drive times from an airport to the destination or the passengers' address use typical traffic for the day and time the drive starts
(landing + "Drive starts N min after landing"). Without a key they stay no-traffic times (OSRM), so nothing breaks.

1. Make a free account at https://developer.tomtom.com (no credit card). The free plan gives 20,000 routes a month.
2. In the TomTom dashboard, copy your API key (the default "My first API key" is fine).
3. Cloudflare dashboard → Workers & Pages → airport-eval-wx → Settings → Variables and Secrets → Add → Type **Secret**,
   Name `TOMTOM_KEY`, Value = the key → Deploy.

The Worker asks TomTom only for the 12 shortest drives in each list, and keeps each answer for 1 day.

## Email briefings (/e/...), 2026-12-19

Deploys with worker.js (GitHub Action). Nothing new to bind: it uses the DISPATCH D1 database (tables e_* are made automatically),
the existing `RESEND_KEY` secret and the existing every-3-minutes cron.
- Who can be emailed: the signed-in user's own address always. Other people only when the From address (`BRIEF_FROM`, else `SYNC_FROM`)
  is on a domain verified in Resend. With neither set, mail goes from onboarding@resend.dev, which Resend only delivers to the Resend
  account owner, so the page offers "your own address only".
- To allow other people: Resend → Domains → Add domain (for example code7700.com) → add the DNS records Resend lists (in Cloudflare:
  your domain → DNS → Records → Add record, one per row, proxy OFF) → Verify. Then Cloudflare → Workers & Pages → airport-eval-wx →
  Settings → Variables and Secrets → Add → Type Text, Name `SYNC_FROM` (or `BRIEF_FROM` for a different sender just for briefings),
  Value `Airport Eval <brief@code7700.com>` → Deploy.
- Optional `BRIEF_DAY_MAX` (default 60): the most briefing emails a day. Resend's free plan is 100 a day shared with sign-in codes.
- `WORKER_URL` (optional): the helper's own address for the Stop / Yes links, if it ever moves from airport-eval-wx.steven-f5b.workers.dev.
- Kept: email addresses, whether each confirmed, a random stop token each, and per trip its airports, times, last summary. A trip and its
  list are deleted a day after landing. /e/stop and /e/yes are the only routes that answer without the site's origin (they're links in emails);
  both show a page with a button, because mail scanners open GET links.

## "Wrong spot?" NOTAM reports (2027-01-02)
The button on NOTAM cards posts to `/r/notam`. Reports are kept in D1 table `n_reports` (made automatically) and read by the daily NOTAM audit.
They are also emailed when `RESEND_KEY` is set, to the Worker variable `REPORT_TO` (or, if that isn't set, `TIP_ADMIN`). Limits: 5 an hour and 20 a day
per device address, 300 kept a day, 30 emailed a day.
