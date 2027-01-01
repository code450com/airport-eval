# Code450 Airport Eval (Gulfstream G450 to G800)

A one-page tool: pick the aircraft (G450, G550, G500, G600, G650, G650ER, G700 or G800), enter an airport, get a weight-bearing analysis for every paved runway, using the same logic as the GVII-G500 Runway Weight Bearing pilot guide. G500 data matches the guide's tables; G600 data comes from the GVII-G600 AOM (Rev 24) sections 06-10-30 and 06-10-40: 216 psi tires, 1.26 × S, MTOW 94,600 lb, MLW 76,800 lb, Class Y up to 75,000 lb.

- `index.html` — the page (layout, styles, small scripts). Its main script is `app.js`; the page loads the built copy `app.min.js?v=…` (run `bash build_app.sh` after editing `app.js`, see CLAUDE.md).
- `data.js` — runway strength data, runway-end positions, declared distances, airport details and weight remarks from the FAA NASR 28-day subscription (the database the Chart Supplement is printed from), plus links to each airport's Chart Supplement page and FAA airport diagram.
- `build_data.py` — rebuilds `data.js` from the current FAA cycle.
- `.github/workflows/update-faa-data.yml` — runs `build_data.py` every day and commits only when the FAA publishes a new cycle.

For training purposes only. Not a Gulfstream resource. Corrections and/or suggestions: steven@code7700.com

## One-time setup (about 10 minutes)

1. Create a free account at github.com if you don't have one.
2. New repository: name it `airport-eval`, set it to **Public**, and create it.
3. Click **uploading an existing file** and drag in everything from this folder, including the hidden `.github` folder. (On a Mac, press Cmd+Shift+. in Finder to show it.) Commit.
4. **Settings → Pages**: Source = *Deploy from a branch*, Branch = `main`, folder `/ (root)`. Save. After a minute the tool is live at
   `https://YOUR-USERNAME.github.io/airport-eval/`
5. **Settings → Actions → General → Workflow permissions**: choose *Read and write permissions*. Save.
6. **Actions** tab → *Update FAA runway data* → **Run workflow** once to confirm it works. From then on it runs by itself every day and updates the data on each 28-day FAA cycle.

## Put it on your Squarespace site

**Option A: embed it in a page** (needs a Squarespace plan that allows code blocks with scripts)

Add a **Code** block and paste the contents of `squarespace-embed.html`, replacing `YOUR-USERNAME`. The frame grows to fit each report.

**Option B: a button or link** (works on every plan)

Add a **Button** block that links to `https://YOUR-USERNAME.github.io/airport-eval/`.

**Linking straight to an airport:** add the identifier after `#`, for example
`https://YOUR-USERNAME.github.io/airport-eval/#KTEX` (G500), or add the aircraft: `#KTEX-G650ER`, `#KTEX-G700`.

## What the tool checks, and what it doesn't

Checks, for every paved runway: gear-type ratings (D, or 1.23 × S when only S is published), PCN and PCR tables (rounded down to 500 lb), the tire letter (Y means Class Y on a PCR only; Z is a no-go), and the lower limit wins. It lists the airport's weight remarks word for word and flags any with a number below MTOW. The report draws the runways to scale from FAA coordinates, colored by G500 result, shows each runway as a card with its max weight, a ✓ or ✕ at MTOW and MLW, and what works instead (a reduced weight, or mains at 181 psi as Class Y), explains the findings in plain language (big picture first, details on demand), and plots the airport's numbers on recreations of the AOM's ACN charts and ACR tables (including Class Y). Each runway also gets the guide's decoder key filled in with its code, and the guide's decision flowchart traced at MTOW.

If an airport isn't in the FAA data (for example, outside the U.S.), the page shows a short tutorial on finding the strength line, a calculator where you type the code you found, and the reference tables for PCN, PCR, Class Y and gear ratings.

Doesn't check: runway length or performance, NOTAMs, or limits that exist only in free-text remarks. Always confirm with the current Chart Supplement, NOTAMs and the airport.

## Taxiway and ramp layer (OpenStreetMap)

The airport diagram loads taxiways, ramps and buildings live from OpenStreetMap (Overpass API) each time a report runs. It tries overpass-api.de, then two backup servers, and falls back to runways only if none answer. No key or setup is needed. OpenStreetMap data is volunteer-mapped, so coverage varies by airport; the page credits "© OpenStreetMap contributors" as the license requires. Taxiways named in a weight remark are colored brick (limit below your weight) or amber (within it).

## Airport checks

One airport box and twelve checks: Weight Bearing (a larger card with an aircraft dropdown, grouped by family; the choice is remembered on the device), Tower Hours, LED Lighting, Grooved Runway, Customs, Noise & PPR, Approach & EFVS, ARFF & Hours, Obstacles, Low Temp, and Thunderstorms. Each check opens with a status banner, a short table, and a recreated Chart Supplement excerpt with the related items highlighted, plus links to the real Chart Supplement page, the airport diagram and NOTAMs.

The data for the seven non-weight checks is in `checks.js`, which the page loads only when one of those checks runs. `build_data.py` writes both `data.js` and `checks.js`; the GitHub Action commits both. Remark-based items (LED, grooving, noise/PPR, customs, ARFF) come from keyword matches in the FAA airport remarks, so "none noted" doesn't mean none exists.

Faster first load: after the build, the daily job runs `make_shards.py`, which splits `checks.js`, `mins.js` and `msa.js` into `shards/000.json` to `shards/127.json` (about 20 KB each, gzipped). Opening one airport loads only its shard; features that look across many airports (alternates, route) still load the whole files. If the shards are missing or from another data cycle, the page uses the whole files as before.

### Tower Hours

Tower name, hours, approach/departure facility and ATIS come from the FAA's NASR ATC file (`*_ATC_CSV.zip`, downloaded alongside the airport file). Hours are shown in local time; hours the FAA publishes in UTC are converted using the airport's time zone, which `build_data.py` works out from the state and position (split states use approximate boundaries). The main banner shows the hours in local time (AM/PM) when they can be read cleanly (about 85% of towers); others say "Part-time tower" and show the published text.

### Customs: ga-customs.com

The Customs check adds CBP service hours, office hours, schedule type, user-fee status, parking and CBP notices from ga-customs.com, a directory built from CBP fact sheets. `build_data.py` reads the airport list embedded in the site's home page on each run (no key needed) and links each airport to its ga-customs.com page. If the site can't be read, the build carries on without it. Its hours aren't arrival approval; the page says to confirm with CBP.

### Low Temp

Shows the National Weather Service point forecast's overnight lows for the next seven nights at the airport (°F and °C, shaded in six steps of blue that darken as it gets colder), with the coldest night as the banner. It's fetched live from api.weather.gov in the visitor's browser (free, no key), so it works on the website version; where the page can't reach outside sites it shows a link to the NWS forecast instead.

Every report's link row also has "FAA weather cameras", which opens the FAA WeatherCams map around the airport (the site's camera list itself needs a login, so the tool can't say ahead of time whether a camera is on the field).

### Thunderstorms, and Hangar & services

Thunderstorms reads the NWS gridded forecast (thunderstorm coverage, probability of thunder, and the small/large hail and damaging-wind flags) plus the NWS text forecast for any mention of hail, day by day for seven days in the airport's time zone. It's live from api.weather.gov like Low Temp, with links to the NWS forecast and the Storm Prediction Center outlooks.

Low Temp and Thunderstorms also show whether transient hangar space is listed in the FAA data, any remark about hangars, FBOs or parking, and a link to the airport on AirNav for FBO names and contacts.

### Cover page

Checks are grouped into Runway & pavement, Lighting & approach, Airport operations, and Weather. As soon as an airport is typed, each check shows a one-line answer on its tile (the weather ones load live); tapping a tile expands its full report right under that group, and tapping again closes it.

### Approaches & Alternate

Lists every instrument approach at the airport from the FAA's d-TPP metafile, each linked to its current plate, with precision approaches (ILS, GLS, PAR) flagged. Alternate minimums come from the FAA's regional "IFR Alternate Minimums" pages for the cycle: `build_data.py` downloads them and reads each airport's entry word for word with `pdfplumber` (the GitHub Action installs it). Airports not on those pages show standard §91.169(c) minimums (600-2 precision, 800-2 non-precision); airports with no approach are flagged. Approach minimums aren't published as data, so `plate_mins.py` reads each plate's minimums table (with PyMuPDF) during the build and writes `mins.js`, which the page loads only when the Approaches & Alternate check opens. Every value is cross-checked before it is shown: DA/MDA minus HAT must equal a published elevation for the airport (field, runway end, displaced threshold or touchdown zone from NASR), the ceiling must round from the HAT, and the two visibilities must agree. Values that fail, and plates the reader can't follow (CAT II/III, special authorization, military), show "See plate". Results are cached in `mins_cache.json` by plate and amendment, so after the first run (about 10,600 plates, roughly 2 GB downloaded) only new or changed plates are read.

Minimum safe altitudes come from the FAA's Coded Instrument Flight Procedures (CIFP) for the same 28-day cycle: `build_data.py` reads the airport MSA records (center fix, sector bearings, altitudes, radius) into `msa.js` and matches each MSA to the plates whose text shows the same altitudes.

### Airports outside the U.S.

`world.js` lists about 5,900 airports outside the U.S. with a 4-letter ICAO code and a paved runway of 3,000 ft or more, from OurAirports (public domain): position, runways (length, width, surface, lighting, end coordinates) and frequencies. `build_data.py` rebuilds it on each run and the GitHub Action commits it. For these airports, the four weather checks use Open-Meteo.com forecasts (free for non-commercial use, CC BY 4.0, credited on the page), and Weight Bearing shows the runways, frequencies and diagram plus the manual calculator for the PCN/PCR from the AIP. The FAA-based checks show "U.S. airports only."
