// Accuracy self-checks for the app's own math (Steven, 2026-12-31: "self checks/challenges so best/accurate results are produced").
// Loads this repo's index.html (and its main script app.js) in headless Chromium from a local server, with every outside request blocked, and runs
// fixed cases through the app's real functions. Each answer is worked out again here, independently, from the AOM table
// numbers, the ICAO / NOAA / standard-atmosphere formulas, or a plain fact (a closed runway NOTAM must never be filtered).
//   node selfcheck/app_checks.js            (writes selfcheck-out/app.json and prints the result)
// Sections: 3 weight bearing, 4 NOTAM filters, 5 time zones and daylight saving, 6 flow programs and EDCT,
//           7 SID/STAR picks, 8 atmosphere and Tools math, 9 alternate minimums for Category C.
const { chromium } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path");
const ROOT = path.resolve(__dirname, ".."), OUT = process.env.OUT_DIR || path.join(ROOT, "selfcheck-out");

// test hooks: a line before each anchor lets the checks reach functions and constants inside the page's main script (app.js)
const ANCH = { main: "const D = window.G5DATA;", route: "function rpSidOpts(", calc: "async function loadCalc(", flow: "const TMI = { at: 0", perf: "const isaC = ft => Math.max(", kias: "const kiasMach = (kias, ft)" };
const hook = h => { for (const [k, a] of Object.entries(ANCH)) { const i = h.indexOf("\n" + a); if (i < 0) throw new Error(`test hook anchor missing: ${a}`);
  h = h.slice(0, i + 1) + `(window.__S || (window.__S = {}))[${JSON.stringify(k)}] = s => eval(s);\n` + h.slice(i + 1); } return h; };
const TYPES = { ".js": "text/javascript", ".html": "text/html", ".json": "application/json", ".css": "text/css", ".png": "image/png" };
const srv = http.createServer((q, r) => { let p = decodeURIComponent(q.url.split("?")[0]); if (p.endsWith("/")) p += "index.html";
  const f = path.join(ROOT, path.normalize(p)); if (!f.startsWith(ROOT)) { r.writeHead(403); r.end(); return; }
  // the main script lives in app.js since 2027-01-01 (the page loads the built app.min.js): serve the hooked source in its place
  if (p === "/app.min.js") { r.writeHead(200, { "Content-Type": "text/javascript" }); r.end(hook(fs.readFileSync(path.join(ROOT, "app.js"), "utf8"))); return; }
  fs.readFile(f, (e, b) => { if (e) { r.writeHead(404); r.end(); return; }
    r.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" }); r.end(b); }); });

const res = { pass: 0, fail: [], warn: [], items: {} };
const ok = (item, name, cond, detail) => { const it = res.items[item] || (res.items[item] = { pass: 0, fail: 0 });
  if (cond) { res.pass++; it.pass++; } else { it.fail++; res.fail.push(`FAIL ${item}: ${name}${detail ? ` (${detail})` : ""}`); } };
const near = (a, b, tol) => a != null && b != null && Math.abs(a - b) <= tol;

// ---------- independent formulas ----------
const ISA_T = ft => Math.max(-56.5, 15 - 0.0019812 * ft);
const presRatio = ft => ft <= 36089 ? Math.pow(1 - 6.87559e-6 * ft, 5.25588) : 0.223361 * Math.exp(-(ft - 36089) / 20806);
const exactDA = (pa, oatC) => { const d = presRatio(pa) * 288.15 / (oatC + 273.15); return 145442.16 * (1 - Math.pow(d, 0.234969)); };
// station pressure (inHg) for an altimeter setting at elevation ft (NWS altimeter formula, solved by bisection), then exact pressure altitude
const altFromStn = (pinhg, ft) => { const p = pinhg * 33.8639 - 0.3, k = 0.190284, hm = ft * 0.3048; return p * Math.pow(1 + (Math.pow(1013.25, k) * 0.0065 / 288) * (hm / Math.pow(p, k)), 1 / k) / 33.8639; };
const exactPA = (alt, ft) => { let lo = 15, hi = 35; for (let i = 0; i < 60; i++) { const m = (lo + hi) / 2; if (altFromStn(m, ft) > alt) hi = m; else lo = m; } return 145366.45 * (1 - Math.pow((lo + hi) / 2 / 29.9213, 0.190284)); };
// ICAO Doc 8168 cold temperature correction: dH = H (15 - t0) / (273 + t0 - 0.5 L0 (H + Hss)), t0 = airport temp taken to sea level
const icaoCold = (h, e, t) => { const L0 = 0.0019812, t0 = t + L0 * e; return h * (15 - t0) / (273 + t0 - 0.5 * L0 * (h + e)); };
const machTAS = (m, oatC) => m * 38.967854 * Math.sqrt(oatC + 273.15);
const kiasToMach = (kias, ft) => { const qc = 2116.22 * (Math.pow(1 + 0.2 * (kias / 661.4786) ** 2, 3.5) - 1), p = 2116.22 * presRatio(ft); return Math.sqrt(5 * (Math.pow(qc / p + 1, 2 / 7) - 1)); };
// NOAA solar calculator (sunrise/sunset, 90.833 degrees zenith), minutes after 00:00 UTC of that date
function noaaSun(y, mo, d, lat, lon) { const rad = Math.PI / 180, jd = Date.UTC(y, mo - 1, d) / 864e5 + 2440587.5, out = {};
  for (const [k, sgn] of [["rise", -1], ["set", 1]]) { let m = 720;
    for (let it = 0; it < 3; it++) { const T = (jd + m / 1440 - 2451545) / 36525, L0 = (280.46646 + T * (36000.76983 + T * 0.0003032)) % 360, M = 357.52911 + T * (35999.05029 - 0.0001537 * T),
        e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T), C = Math.sin(M * rad) * (1.914602 - T * (0.004817 + 0.000014 * T)) + Math.sin(2 * M * rad) * (0.019993 - 0.000101 * T) + Math.sin(3 * M * rad) * 0.000289,
        lam = L0 + C - 0.00569 - 0.00478 * Math.sin((125.04 - 1934.136 * T) * rad), eps = 23 + (26 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60) / 60 + 0.00256 * Math.cos((125.04 - 1934.136 * T) * rad),
        dec = Math.asin(Math.sin(eps * rad) * Math.sin(lam * rad)), yv = Math.tan(eps / 2 * rad) ** 2,
        eqt = 4 / rad * (yv * Math.sin(2 * L0 * rad) - 2 * e * Math.sin(M * rad) + 4 * e * yv * Math.sin(M * rad) * Math.cos(2 * L0 * rad) - 0.5 * yv * yv * Math.sin(4 * L0 * rad) - 1.25 * e * e * Math.sin(2 * M * rad)),
        ch = (Math.cos(90.833 * rad) / (Math.cos(lat * rad) * Math.cos(dec)) - Math.tan(lat * rad) * Math.tan(dec));
      if (Math.abs(ch) > 1) { m = null; break; } m = 720 - 4 * lon - eqt + sgn * 4 * Math.acos(ch) / rad; }
    out[k] = m; } return out; }

srv.listen(0, async () => {
  const port = srv.address().port, base = `http://127.0.0.1:${port}/`;
  const browser = await chromium.launch(), ctx = await browser.newContext({ serviceWorkers: "block", timezoneId: "America/Denver" });
  await ctx.addInitScript(() => { try { localStorage.setItem("profSeen", "1"); } catch (e) {} });
  await ctx.route(u => !u.href.startsWith(base), r => r.abort());
  const page = await ctx.newPage(), errs = []; page.on("pageerror", e => errs.push(e.message));
  try {
    await page.clock.install({ time: new Date("2026-12-31T18:00:00Z") });
    await page.goto(base + "index.html", { waitUntil: "load" });
    await page.clock.runFor(2000);
    await page.waitForFunction(() => window.__S && window.__S.main && window.G5DATA, null, { timeout: 30000 });
    const M = s => page.evaluate(([s]) => window.__S.main(s), [s]), FL = s => page.evaluate(([s]) => window.__S.flow(s), [s]), R = s => page.evaluate(([s]) => window.__S.route(s), [s]);

    // ===== 3. Weight bearing =====
    const W = await M(`(() => { const out = {}; for (const k of Object.keys(MODELS)) { setModel(k); const m = MODELS[k];
      const row = (cls, n, p, s, t, S, Dw) => ["T", 9000, 150, "ASPH", cls, n, p, s, t, "T", S ?? null, Dw ?? null, null, null, []];
      const a = r => { const o = analyze(r); return { st: o.status, max: o.max === Infinity ? "ANY" : o.max, code: o.code === Infinity ? "ANY" : o.code, gear: o.gear, cy: o.classY }; };
      const cases = []; for (const p of ["F", "R"]) for (const s of ["A", "B", "C", "D"]) { if (!m.ACN || !m.ACN[p]) continue; const lo = Math.floor(Math.min(...m.ACN[p][s])) - 1, hi = (m.qPCN || 60) + 1;
        for (let n = Math.max(1, lo); n <= hi; n++) cases.push({ cls: "PCN", n, p, s, r: a(row("PCN", n, p, s, "X")) });
        if (m.ACR && m.ACR[p]) { const lo2 = Math.floor(Math.min(...m.ACR[p][s]) / 10) * 10 - 10; for (let n = Math.max(10, lo2); n <= (m.qPCR || 400) + 10; n += 5) cases.push({ cls: "PCR", n, p, s, r: a(row("PCR", n, p, s, "X")) }); } }
      out[k] = { m: { mtow: m.mtow, light: m.light, sf: m.sf, qPCN: m.qPCN, qPCR: m.qPCR, anyS: m.anyS, anyD: m.anyD, ACN: m.ACN, ACNW: m.ACNW, ACR: m.ACR, WTS: m.WTS }, cases,
        z: a(row("PCN", 80, "F", "A", "Z")), yPcn: a(row("PCN", 80, "F", "A", "Y")), inc: a(row("PCN", 40, "", "B", "X")), none: a(["T", 9000, 150, "ASPH", "", null, "", "", "", "", null, null, null, null, []]),
        d60: a(row("", null, "", "", "", null, 60)), s50: a(row("", null, "", "", "", 50, null)), both: a(row("PCN", 80, "F", "A", "W", null, 45)) }; }
      setModel("G500"); return out; })()`);
    for (const [k, w] of Object.entries(W)) { const m = w.m, T = `${k}`;
      const atW = (ws, vs, x) => { for (let i = 0; i < ws.length - 1; i++) if (x <= ws[i + 1]) return vs[i] + (x - ws[i]) / (ws[i + 1] - ws[i]) * (vs[i + 1] - vs[i]); return vs[vs.length - 1]; };
      const inv = (ws, vs, cap) => { if (cap < vs[0]) return null; if (cap >= vs[vs.length - 1]) return "ANY"; for (let i = 0; i < vs.length - 1; i++) if (vs[i] <= cap && cap < vs[i + 1]) return ws[i] + (cap - vs[i]) / (vs[i + 1] - vs[i]) * (ws[i + 1] - ws[i]); return "ANY"; };
      const f5 = x => x === null ? 0 : x === "ANY" ? "ANY" : (x = Math.floor(x / 500) * 500) < m.light ? 0 : x;
      if (m.ACN) { let worst = 0; for (const p of ["F", "R"]) for (const s of ["A", "B", "C", "D"]) if (m.ACN[p]) worst = Math.max(worst, atW(m.ACNW, m.ACN[p][s], m.mtow));
        ok(3, `${T} quick-yes PCN ${m.qPCN} is at or above the highest ACN at MTOW (${worst.toFixed(1)})`, m.qPCN + 1e-9 >= worst, `a PCN between them would say "any weight" when the AOM table limits it`); }
      if (m.ACR && m.qPCR != null) { let worst = 0; for (const p of ["F", "R"]) for (const s of ["A", "B", "C", "D"]) if (m.ACR[p]) worst = Math.max(worst, atW(m.WTS, m.ACR[p][s], m.mtow));
        ok(3, `${T} quick-yes PCR ${m.qPCR} is at or above the highest ACR at MTOW (${worst.toFixed(1)})`, m.qPCR + 1e-9 >= worst); }
      ok(3, `${T} D rating "any weight" threshold ${m.anyD} covers MTOW ${m.mtow}`, m.anyD * 1000 >= m.mtow);
      if (m.sf) ok(3, `${T} S rating "any weight" threshold ${m.anyS} × ${m.sf} covers MTOW`, m.anyS * m.sf * 1000 >= m.mtow - 1);
      let bad = 0, mono = 0, prev = {};
      for (const c of w.cases) { const tw = c.cls === "PCN" ? [m.ACNW, m.ACN] : [m.WTS, m.ACR], row = c.cls === "PCR" && c.n >= 120 ? Math.floor(c.n / 10) * 10 : c.n;
        const quick = c.cls === "PCN" ? c.n >= m.qPCN : c.n >= m.qPCR, exp = quick ? "ANY" : f5(inv(tw[0], tw[1][c.p][c.s], row));
        if (c.r.code !== exp) { if (bad++ < 4) ok(3, `${T} ${c.cls} ${c.n} ${c.p}/${c.s}/X: app allows ${c.r.code}, AOM table gives ${exp}`, false); }
        const key = c.cls + c.p + c.s, v = c.r.code === "ANY" ? Infinity : c.r.code; if (prev[key] != null && v < prev[key]) mono++; prev[key] = v; }
      ok(3, `${T} every PCN/PCR table case (${w.cases.length}) matches the AOM tables`, bad === 0, bad ? `${bad} differ` : "");
      ok(3, `${T} a stronger pavement never allows less weight`, mono === 0, `${mono} cases`);
      ok(3, `${T} tire letter Z is above the rating`, w.z.st === "no");
      ok(3, `${T} Y on a PCN is above the rating`, w.yPcn.st === "no");
      ok(3, `${T} incomplete code is "no data", not a weight`, w.inc.st === "nodata");
      ok(3, `${T} no strength data is "no data"`, w.none.st === "nodata");
      ok(3, `${T} D-60 only: limit 60,000 lb`, w.d60.max === (60000 < m.light ? 0 : 60000 >= m.mtow ? 60000 : 60000) && w.d60.st === (60000 >= m.mtow ? "ok" : 60000 < m.light ? "no" : "lim"), JSON.stringify(w.d60));
      const s50 = Math.floor((m.sf || 1) * 50 * 1000 / 100) * 100;
      ok(3, `${T} S-50 only: limit ${s50} lb (${m.sf || 1} × S)`, w.s50.gear === s50, JSON.stringify(w.s50));
      ok(3, `${T} the lower of gear rating (D-45) and pavement code wins`, w.both.max === (45000 < m.light ? 0 : 45000) || w.both.max === 0, JSON.stringify(w.both)); }

    // ===== 4. NOTAM filters: these must never be filtered out =====
    const N = await M(`(() => { const A = D.apts.DEN, end = "2030-01-01T00:00:00Z", st = "2026-12-30T00:00:00Z";
      const T = [["rwy closed", "!DEN 12/101 DEN RWY 16R/34L CLSD 2612300000-3001010000"],
        ["FICON", "!DEN 12/102 DEN RWY 16R FICON 3/3/3 100 PCT 1/8IN DRY SN OBS AT 2612301200. 2612301200-2612311200"],
        ["ILS glideslope out", "!DEN 12/103 DEN NAV ILS RWY 16R GP U/S 2612300000-3001010000"],
        ["localizer out", "!DEN 12/104 DEN NAV ILS RWY 35L LOC U/S 2612300000-3001010000"],
        ["airport closed", "!DEN 12/105 DEN AD AP CLSD 2612300000-3001010000"],
        ["runway closed to our wingspan", "!DEN 12/106 DEN RWY 07/25 CLSD TO ACFT WINGSPAN MORE THAN 80FT 2612300000-3001010000"],
        ["declared distances cut", "!DEN 12/107 DEN RWY 16L TORA 9000FT TODA 9000FT ASDA 9000FT LDA 9000FT 2612300000-3001010000"],
        ["PAPI out", "!DEN 12/108 DEN RWY 16R PAPI U/S 2612300000-3001010000"],
        ["ARFF not available", "!DEN 12/109 DEN AD AP ARFF NOT AVBL 2612300000-3001010000"],
        ["approach minimums raised", "!FDC 6/1234 DEN IAP DENVER INTL, DENVER, CO. ILS OR LOC RWY 16R, AMDT 3... S-ILS 16R DA 5634/24 ALL CATS. 2612300000-3001010000"],
        ["runway shortened", "!DEN 12/110 DEN RWY 34R THR DISPLACED 2000FT. DECLARED DIST: RWY 34R TORA 14000FT 2612300000-3001010000"]];
      const NL = ntmParse({ items: T.map(([k, t], i) => ({ id: "t" + i, number: "12/" + i, text: t, effectiveStart: st, effectiveEnd: end })) });
      const F = ntmFilt(NL, A, null), sh = new Set(F.show.map(n => n.key));
      const big = ntmParse({ items: [{ id: "big", number: "12/200", text: "!DEN 12/200 DEN TWY K CLSD TO ACFT WINGSPAN MORE THAN 214FT 2612300000-3001010000", effectiveStart: st, effectiveEnd: end }] });
      const Fb = ntmFilt(big, A, null);
      return { got: T.map(([k], i) => [k, sh.has("t" + i), NL.some(n => n.key === "t" + i)]), bigFolded: Fb.fold.length === 1 }; })()`);
    N.got.forEach(([k, shown, parsed]) => ok(4, `NOTAM "${k}" is shown, never filtered`, parsed && shown, parsed ? "it was filtered" : "it wasn't read"));
    if (!N.bigFolded) res.warn.push("warn 4: a taxiway closed only to wingspans over 214 ft wasn't filtered for a G-jet (not dangerous, just clutter)");

    // ===== 5. Time zones and daylight saving =====
    const Z = await M(`(() => { const z = (tz, iso) => tzOff(tz, new Date(iso)); return {
      den: [z("America/Denver", "2026-03-08T08:59:00Z"), z("America/Denver", "2026-03-08T09:00:00Z"), z("America/Denver", "2026-11-01T07:59:00Z"), z("America/Denver", "2026-11-01T08:00:00Z")],
      phx: [z("America/Phoenix", "2026-01-15T12:00:00Z"), z("America/Phoenix", "2026-07-15T12:00:00Z")],
      lon: [z("Europe/London", "2026-03-29T00:59:00Z"), z("Europe/London", "2026-03-29T01:00:00Z")],
      akl: [z("Pacific/Auckland", "2026-04-04T13:59:00Z"), z("Pacific/Auckland", "2026-04-04T14:00:00Z")],
      maz: z("America/Mazatlan", "2026-07-15T12:00:00Z"), hnl: z("Pacific/Honolulu", "2026-07-15T12:00:00Z"),
      hh: [hhmmMin("0730Z"), hhmmMin("2359"), hhmmMin("2400"), hhmmMin("7:05")] }; })()`);
    ok(5, "Denver: daylight time starts 2 AM local 8 Mar 2026", Z.den[0] === -420 && Z.den[1] === -360, Z.den.join());
    ok(5, "Denver: daylight time ends 2 AM local 1 Nov 2026", Z.den[2] === -360 && Z.den[3] === -420, Z.den.join());
    ok(5, "Phoenix stays UTC-7 all year", Z.phx[0] === -420 && Z.phx[1] === -420, Z.phx.join());
    ok(5, "London summer time starts 29 Mar 2026 01:00Z", Z.lon[0] === 0 && Z.lon[1] === 60, Z.lon.join());
    ok(5, "Auckland summer time ends 5 Apr 2026 03:00 local", Z.akl[0] === 780 && Z.akl[1] === 720, Z.akl.join());
    ok(5, "Mazatlan (MMSD side of Mexico) is UTC-7 with no daylight time", Z.maz === -420, Z.maz);
    ok(5, "Honolulu UTC-10", Z.hnl === -600, Z.hnl);
    ok(5, "HHMM reader: 0730Z, 2359, rejects 2400, 7:05", Z.hh[0] === 450 && Z.hh[1] === 1439 && Z.hh[2] === null && Z.hh[3] === 425, Z.hh.join());
    // tower hours, with the clock set to fixed times ("++" in the FAA data is the double dagger: one hour earlier in UTC during daylight time)
    const tower = async (iso, h, tz) => { await page.clock.setFixedTime(new Date(iso)); return M(`(() => { const r = towerNow({ h: ${JSON.stringify(h)} }, ${JSON.stringify(tz)}); return r.st; })()`); };
    const TW = [["2026-07-15T11:30:00Z", "1200-0400Z++", true, "05:30 MDT, inside 0500-2100 local (++ shifts it in summer)"],
      ["2026-01-15T11:30:00Z", "1200-0400Z++", false, "04:30 MST, before 0500 local"],
      ["2026-07-15T03:30:00Z", "1200-0400Z++", false, "21:30 MDT, after 2100 local"],
      ["2026-01-15T03:30:00Z", "1200-0400Z++", true, "20:30 MST, before 2100 local"],
      ["2026-07-15T12:30:00Z", "1300-0100Z", false, "plain Z hours don't move: 1230Z is before 1300Z"],
      ["2026-07-15T13:30:00Z", "1300-0100Z", true, "1330Z is inside 1300-0100Z"],
      ["2026-07-15T13:30:00Z", "0700-2000", true, "07:30 MDT inside local 0700-2000"],
      ["2026-07-16T02:30:00Z", "0700-2000", false, "20:30 MDT after local 2000"],
      ["2026-12-31T18:00:00Z", "24", true, "open 24 hours"]];
    for (const [iso, h, exp, why] of TW) { const st = await tower(iso, h, "America/Denver"); ok(5, `tower "${h}" at ${iso}: ${exp ? "open" : "closed"} (${why})`, st === exp, `app says ${st}`); }
    await page.clock.setFixedTime(new Date("2026-12-31T18:00:00Z"));
    // sunrise and sunset against the NOAA solar calculator
    const SUN = [["DEN", 39.8617, -104.6731, 2026, 6, 21], ["DEN", 39.8617, -104.6731, 2026, 12, 21], ["TEB", 40.85, -74.06, 2026, 3, 20], ["MIA", 25.79, -80.29, 2026, 9, 22], ["ANC", 61.17, -149.99, 2026, 6, 21], ["SJD", 23.15, -109.72, 2026, 1, 10]];
    for (const [id, la, lo, y, mo, d] of SUN) { const n = noaaSun(y, mo, d, la, lo), a = await M(`(() => { const o = sunTimes(new Date(Date.UTC(${y}, ${mo - 1}, ${d}, 12)), ${la}, ${lo}); const z = Date.UTC(${y}, ${mo - 1}, ${d}); return [o.rise ? (o.rise - z) / 6e4 : null, o.set ? (o.set - z) / 6e4 : null]; })()`);
      const norm = (x, ref) => x == null ? null : x + 1440 * Math.round((ref - x) / 1440);
      ok(5, `${id} ${y}-${mo}-${d} sunrise within 3 min of NOAA`, near(norm(a[0], n.rise), n.rise, 3), `app ${a[0] && a[0].toFixed(1)}, NOAA ${n.rise && n.rise.toFixed(1)} min after 0000Z`);
      ok(5, `${id} ${y}-${mo}-${d} sunset within 3 min of NOAA`, near(norm(a[1], n.set), n.set, 3), `app ${a[1] && a[1].toFixed(1)}, NOAA ${n.set && n.set.toFixed(1)}`); }
    const polar = await M(`(() => { const o = sunTimes(new Date(Date.UTC(2026, 11, 21, 12)), 71.285, -156.766); return [o.rise, o.set]; })()`);
    ok(5, "Utqiagvik (PABR) 21 Dec: no sunrise (polar night), not a made-up time", polar[0] === null && polar[1] === null, JSON.stringify(polar));

    // ===== 6. Flow programs and EDCT =====
    const F6 = await FL(`(async () => { const t = s => Date.parse("2026-12-31T" + s + ":00Z"), o = {};
      const g = { t0: "2026-12-31T15:00:00Z", t1: "2026-12-31T23:00:00Z", avg: 45 }, gd = { ...g, das: { t0: "2026-12-31T15:00:00Z", d: [10, 20, 30] } };
      o.delay = [tmiDelay(g, t("16:00")), tmiDelay(g, t("23:30")), tmiDelay(g, t("14:00")), tmiDelay(gd, t("15:20")), tmiDelay(gd, t("15:44"))];
      o.hd = [tmiHdOk(90, "eastbound"), tmiHdOk(270, "eastbound"), tmiHdOk(10, "northbound"), tmiHdOk(180, "northbound"), tmiHdOk(225, "southwest")];
      const R = { dep: { id: "KDEN", c: [39.86, -104.67], A: {} }, dest: { id: "KLAS", c: [36.08, -115.15], A: {} } };   // about 550 NM
      const sc = async x => (await tmiScope(x, R)).in;
      o.scope = [await sc({ sc: 1000 }), await sc({ sc: 300 }), await tmiScope({ inc: ["KDEN"] }, { ...R, dep: { ...R.dep, A: { world: 1 } } }).then(x => x.in), await tmiScope({ inc: ["KJFK"] }, { ...R, dep: { ...R.dep, A: { world: 1 } } }).then(x => x.in)];
      const ev0 = TMI.ev; const eff = async (ev, off, T) => { TMI.ev = { LAS: ev }; try { const x = await tmiEff("LAS", t(off), t(T), R, "DEN", null); return { k: x.k, wait: x.wait, ex: !!x.ex }; } finally { TMI.ev = ev0; } };
      o.gs = await eff({ gs: { t0: "2026-12-31T15:00:00Z", t1: "2026-12-31T17:00:00Z", c: "weather", sc: 1000 } }, "16:00", "17:30");
      o.gsOver = await eff({ gs: { t0: "2026-12-31T13:00:00Z", t1: "2026-12-31T15:00:00Z", c: "weather", sc: 1000 } }, "16:00", "17:30");
      o.gdp = await eff({ gdp: { ...g, c: "volume", sc: 1000 } }, "15:00", "16:30");
      o.gdpOut = await eff({ gdp: { ...g, c: "volume", sc: 300 } }, "15:00", "16:30");
      o.gdpAfter = await eff({ gdp: { ...g, c: "volume", sc: 1000 } }, "22:00", "23:30");
      const P = Array.from({ length: 21 }, (_, i) => ({ p: [40, -105 + i * 0.5], t: t("16:00") + i * 6e5, al: 41000, fl: 410 }));
      o.cross = [tmiCross({ ci: { c: [40, -100], r: 50 }, lo: 100, hi: 600 }, P).x != null, tmiCross({ ci: { c: [40, -100], r: 50 }, lo: 450, hi: 600 }, P).x != null,
        tmiCross({ pg: [[39, -101], [41, -101], [41, -99], [39, -99]], lo: 100, hi: 600 }, P).x != null, tmiCross({ ln: [[38, -100], [42, -100]], lo: 100, hi: 600 }, P).x != null,
        tmiCross({ ln: [[38, -90], [42, -90]], lo: 100, hi: 600 }, P).x != null, tmiCross({ ci: { c: [45, -100], r: 50 }, lo: 100, hi: 600 }, P).x != null];
      return o; })()`);
    ok(6, "GDP delay inside the program = program average (45 min)", F6.delay[0] === 45, F6.delay.join());
    ok(6, "GDP delay after the program ends = 0", F6.delay[1] === 0);
    ok(6, "GDP delay before the program starts = 0", F6.delay[2] === 0);
    ok(6, "GDP 15-minute table: a 1520Z arrival uses the 1515Z slot (20 min)", F6.delay[3] === 20);
    ok(6, "GDP 15-minute table: a 1544Z arrival uses the 1530Z slot (30 min)", F6.delay[4] === 30);
    ok(6, "direction rules: eastbound/northbound/southwest", F6.hd.join() === "true,false,true,false,true", F6.hd.join());
    ok(6, "scope: 550 NM flight is inside a 1,000 NM program", F6.scope[0] === true);
    ok(6, "scope: 550 NM flight is outside a 300 NM program (no EDCT)", F6.scope[1] === false);
    ok(6, "scope: foreign departure listed by name is included", F6.scope[2] === true);
    ok(6, "scope: foreign departure not listed is not included", F6.scope[3] === false);
    ok(6, "ground stop until 1700Z, takeoff 1600Z: wait 60 min", F6.gs.k === "gs" && F6.gs.wait === 60, JSON.stringify(F6.gs));
    ok(6, "ground stop that ended before takeoff: no wait", F6.gsOver.k !== "gs" && F6.gsOver.wait === 0, JSON.stringify(F6.gsOver));
    ok(6, "GDP covering the arrival: EDCT delay 45 min", F6.gdp.k === "gdp" && F6.gdp.wait === 45, JSON.stringify(F6.gdp));
    ok(6, "GDP whose scope leaves you out: no EDCT, says so", F6.gdpOut.wait === 0 && F6.gdpOut.ex, JSON.stringify(F6.gdpOut));
    ok(6, "GDP that ends before you land: no EDCT", F6.gdpAfter.wait === 0, JSON.stringify(F6.gdpAfter));
    ok(6, "airspace program: route through a 50 NM circle at FL410 is caught", F6.cross[0]);
    ok(6, "airspace program: FL410 above a FL450-600 program is not caught", !F6.cross[1]);
    ok(6, "airspace program: route through a box is caught", F6.cross[2]);
    ok(6, "airspace program: route across a line is caught", F6.cross[3]);
    ok(6, "airspace program: a line past the route's end is not caught", !F6.cross[4]);
    ok(6, "airspace program: a circle 300 NM north of the route is not caught", !F6.cross[5]);

    // ===== 7. SID / STAR picks =====
    const RW = await R(`[rpRwT("RW16B", "16L"), rpRwT("RW16B", "16R"), rpRwT("RW08", "08"), rpRwT("RW16L", "16R"), rpRwT("RWALL", "34"), rpRwT("RW01B", "01L"), rpRwT("ALL", "16L")]`);
    ok(7, "runway transitions: RW16B means 16L and 16R, RW16L isn't 16R, RWALL is every runway", RW.join() === "true,true,true,false,true,true,false", RW.join());
    {
      const P7 = await page.evaluate(async () => { try { await window.__S.route("needP()"); } catch (e) {} return window.__S.route(`(() => { if (!window.G5P) return null; const G5P = window.G5P; const out = [];
        const APT = ["DEN", "LAS", "TEB", "HPN", "VNY", "MIA", "ORD", "ATL", "SFO", "SEA", "BOS", "IAD", "DFW", "PHX", "SLC", "MSP"];
        for (const lid of APT) { const A = G5DATA.apts[lid], P = G5P.apts[lid]; if (!A || !P) continue; const e = A.r.flatMap(r => (r[14] || []).filter(x => x[1] != null)), c = [e.reduce((s, x) => s + x[1], 0) / e.length, e.reduce((s, x) => s + x[2], 0) / e.length];
          for (const [nm, to] of [["north", [c[0] + 8, c[1]]], ["east", [c[0], c[1] + 10]], ["south", [c[0] - 8, c[1]]], ["west", [c[0], c[1] - 10]]]) for (const r of A.r) for (const en of (r[14] || []).slice(0, 2)) {
            const L = rpSidOpts(P, lid, en[0], c, to); if (!L.length) continue; const top = L.find(x => !x.no), best = Math.min(...L.filter(x => !x.no && x.off != null).map(x => x.off));
            out.push({ lid, rw: en[0], nm, n: L.length, top: top && { p: top.p, t: top.t, off: top.off, pts: top.pts.length, toks: Object.values(P.D[top.p] || {}).join(' ').split(' ').filter(x => x && x[0] !== '*').length, first: top.pts.length ? rpNm(c, top.pts[0][1]) : 0 }, best }); } }
        return out; })()`); });
      if (!P7) res.warn.push("warn 7: procedures file didn't load, SID picks not checked");
      else { const unres = P7.filter(x => x.top && !x.pts && x.top.pts === 0), wrong = P7.filter(x => x.top && x.top.off != null && isFinite(x.best) && x.top.off > x.best + 0.01), far = P7.filter(x => x.top && x.top.first > 60), nofix = P7.filter(x => x.top && x.top.pts === 0 && x.top.toks > 0);
        ok(7, `top SID pick is the one turning least from the course (${P7.length} runway/direction cases at 16 airports)`, !wrong.length, wrong.slice(0, 3).map(x => `${x.lid} ${x.rw} ${x.nm}: ${x.top.p}`).join("; "));
        ok(7, "every top SID pick with named fixes has fixes the app can place (radar-vector SIDs have none)", !nofix.length, nofix.slice(0, 3).map(x => `${x.lid} ${x.rw} ${x.top.p}`).join("; "));
        ok(7, "the first fix of every top SID pick is within 60 NM of its airport (a wrong-fix match would be far away)", !far.length, far.slice(0, 3).map(x => `${x.lid} ${x.top.p} ${Math.round(x.top.first)} NM`).join("; ")); } }

    // ===== 8. Atmosphere and Tools math =====
    const A8 = { ...(await page.evaluate(() => window.__S.perf("({ snd: sndKt(15), isa0: isaC(0), isa20: isaC(20000), isa45: isaC(45000) })"))), km: await page.evaluate(() => window.__S.kias("[kiasMach(250, 10000), kiasMach(300, 30000), kiasMach(270, 39000)]")) };
    ok(8, "speed of sound at 15°C = 661.5 kt", near(A8.snd, 661.47, 0.3), A8.snd.toFixed(2));
    ok(8, "ISA temperature 15°C at sea level, -24.6°C at 20,000 ft, -56.5°C above the tropopause", near(A8.isa0, 15, 0.01) && near(A8.isa20, -24.6, 0.2) && near(A8.isa45, -56.5, 0.01), [A8.isa0, A8.isa20, A8.isa45].join());
    [[250, 10000], [300, 30000], [270, 39000]].forEach(([k, ft], i) => { const e = kiasToMach(k, ft); ok(8, `${k} KIAS at ${ft} ft = Mach ${e.toFixed(3)}`, near(A8.km[i], e, 0.005), `app ${A8.km[i] && A8.km[i].toFixed(3)}`); });
    ok(8, "Mach 0.85 at FL410 ISA = 488 kt TAS", near(0.85 * A8.snd * Math.sqrt((273.15 - 56.5) / 288.15), machTAS(0.85, -56.5), 0.5) && near(machTAS(0.85, -56.5), 487.6, 0.5));
    // the Tools pop-up calculators, filled in like a pilot would
    const calc = await page.evaluate(async () => { const box = document.createElement("div"); box.id = "calcbox"; document.body.appendChild(box);
      try { await window.__S.calc("loadCalc({ e: 0, r: [] }, null)"); } catch (e) { return { err: String(e) }; }
      const run = (c, v) => { const el = box.querySelector(`[data-c="${c}"]`); if (!el) return null; for (const [k, x] of Object.entries(v)) { const i = el.querySelector(`[data-k="${k}"]`); i.value = x; } el.querySelector("[data-k]").dispatchEvent(new Event("input")); return el.querySelector("[data-o]").innerText.replace(/\s+/g, " "); };
      const o = { wind: [run("wind", { wd: 360, ws: 20, wg: "", rh: 330 }), run("wind", { wd: 90, ws: 10, wg: "", rh: 270 }), run("wind", { wd: 360, ws: 20, wg: 30, rh: 330 })], da: [], cold: [] };
      for (const [e, a, t] of [[5434, 30.12, 30], [0, 29.92, 15], [7820, 29.70, 25], [8000, 28.80, 35], [1000, 30.50, -20], [6500, 30.00, 40]]) o.da.push([e, a, t, run("da", { de: e, da: a, dt: t })]);
      for (const [t, e, a] of [[-20, 5000, 7000], [-30, 0, 1000], [-40, 0, 5000], [-12, 1000, 4000], [-5, 7000, 9000], [5, 0, 3000]]) o.cold.push([t, e, a, run("cold", { kt: t, ke: e, ka: a })]);
      return o; });
    if (calc.err) ok(8, "Tools calculators load", false, calc.err);
    else {
      const num = (s, re) => { const m = re.exec(s || ""); return m ? +m[1].replace(/,/g, "") : null; };
      ok(8, "wind 360/20 on runway heading 330: 17 kt headwind, 10 kt crosswind", num(calc.wind[0], /([\d,]+) kt\s*headwind/) === 17 && num(calc.wind[0], /([\d,]+) kt\s*crosswind/) === 10, calc.wind[0]);
      ok(8, "wind 090/10 on runway heading 270: 10 kt tailwind, 0 crosswind", num(calc.wind[1], /([\d,]+) kt\s*tailwind/) === 10 && num(calc.wind[1], /([\d,]+) kt\s*crosswind/) === 0, calc.wind[1]);
      ok(8, "gust 30 on a 30° angle: 15 kt gust crosswind", num(calc.wind[2], /([\d,]+) kt\s*gust crosswind/) === 15, calc.wind[2]);
      for (const [e, a, t, s] of calc.da) { const pa = num(s, /([\d,-]+) ft\s*pressure altitude/), da = num(s, /([\d,-]+) ft\s*density altitude/), xpa = exactPA(a, e), xda = exactDA(xpa, t);
        ok(8, `pressure altitude, field ${e} ft, ${a} inHg: within 150 ft of the exact value ${Math.round(xpa)}`, near(pa, xpa, 150), `app ${pa}`);
        // the app uses the 120 ft per °C rule of thumb: it may read high (the safe side, worse performance), never more than 100 ft low
        ok(8, `density altitude, field ${e} ft, ${a} inHg, ${t}°C: not below the exact value ${Math.round(xda)} and within 5% (min 400 ft) above it`, da != null && da >= xda - 100 && da <= xda + Math.max(400, Math.abs(xda) * 0.05), `app ${da}`); }
      for (const [t, e, a, s] of calc.cold) { const c = /None/.test(s) ? 0 : num(s, /\+([\d,]+) ft/), x = t >= 0 ? 0 : icaoCold(a - e, e, t);
        ok(8, `cold correction ${t}°C, field ${e} ft, ${a} ft MSL: not less than the ICAO formula (${Math.round(x)} ft) and within 15% above`, c != null && c >= x - 10 && c <= Math.max(x * 1.15, x + 20), `app ${c}`); }
    }
    // altimeter tile's cold correction table
    const ct = await M(`(() => { const out = []; for (const [e, t] of [[0, -30], [5000, -20], [0, -40], [8000, -25]]) { const S = { e, tz: "UTC", hrs: Array.from({ length: 24 }, (_, i) => ({ alt: 30, t, at: Date.parse("2026-12-31T00:00:00Z") + i * 36e5 })) }; const x = altStats(S); out.push([e, t, x.cf]); } return out; })()`);
    for (const [e, t, cf] of ct) for (const h of [1000, 3000]) { const x = icaoCold(h, e, t); ok(8, `Altimeter tile cold table ${t}°C at ${e} ft, ${h} ft above field: within 5% of ICAO (${Math.round(x)} ft)`, near(cf * h, x, Math.max(15, x * 0.05)), `app ${Math.round(cf * h)}`); }
    // 9 alternate minimums: the FAA list's lines read for Category C (audit 2027-01-01). Fixed entries copied from the FAA pages, so a new cycle can't break them.
    const ALT9 = [
      ["JFK", ["ILS or LOC Rwy 4L¹", "ILS or LOC Rwy 22L²", "RNAV (GPS) Z Rwy 13L⁴", "VOR or GPS Rwy 13L/R, 1000-3", "¹ LOC Cat D 800-2¼.", "² NA when local weather not available.", "⁴ Cat A, B, C, D 1300-2."],
        [["ILS OR LOC RWY 04L", "600-2 ILS / 800-2 LOC"], ["ILS OR LOC RWY 22L", "600-2 ILS / 800-2 LOC"], ["RNAV (GPS) Z RWY 13L", "1300-2"], ["VOR OR GPS RWY 13L/R", "1000-3"], ["RNAV (GPS) RWY 31L", "800-2"]]],
      ["TEB", ["ILS Z or LOC Z Rwy 6¹", "RNAV (GPS) Rwy 1²", "¹ LOC Cat C 900-2½, Cat D, 1100-3.", "² Cat A, B, C 800-2½, Cat D 800-3."],
        [["ILS Z OR LOC Z RWY 06", "600-2 ILS / 900-2½ LOC"], ["RNAV (GPS) RWY 01", "800-2½"], ["RNAV (GPS) RWY 19", "800-2"]]],
      ["MIA", ["ILS or LOC Rwy 27", "LOC Cat A, B 1300-2, Cat C, D 1300-3."], [["ILS OR LOC RWY 27", "600-2 ILS / 1300-3 LOC"], ["ILS OR LOC RWY 09", "600-2 ILS / 800-2 LOC"]]],
      ["DAB", ["ILS or LOC Rwy 7L¹", "¹ ILS Cat A, B, C, D 700-2."], [["ILS OR LOC RWY 07L", "700-2 ILS / 800-2 LOC"]]],
      ["BMI", ["N ILS or LOC Rwy 29¹", "o¹ LOC Cat C 800-2¼, Cat D 800-2½."], [["ILS OR LOC RWY 29", "600-2 ILS / 800-2¼ LOC"]]],
      ["ACV", ["RNAV (GPS) Rwy 1¹", "¹ Cat A, B 900-2, Cat C 900-2½, Cat D 900-2¾."], [["RNAV (GPS) RWY 01", "900-2½"], ["RNAV (GPS) RWY 14", "800-2"]]]];
    const a9 = await M(`(() => { const C = ${JSON.stringify(ALT9)}; return C.map(([id, alt, want]) => { const iap = want.map(w => [w[0], ""]); const A = altParse({ alt, iap }); return [id, want.map(([n]) => A.forApp(n).c)]; }); })()`);
    a9.forEach(([id, got], i) => ALT9[i][2].forEach(([n, w], j) => ok(9, `${id} ${n}: Cat C alternate ${w}`, got[j] === w, `app ${got[j]}`)));
  } catch (e) { res.fail.push(`FAIL harness: ${e.message.split("\n")[0]}`); }
  if (errs.length) res.warn.push(`warn: page script errors while checking: ${[...new Set(errs)].slice(0, 3).join(" | ")}`);
  await browser.close(); srv.close();
  fs.mkdirSync(OUT, { recursive: true }); fs.writeFileSync(path.join(OUT, "app.json"), JSON.stringify(res, null, 1));
  console.log(`app checks: ${res.pass} passed, ${res.fail.length} failed, ${res.warn.length} warnings`);
  console.log(Object.entries(res.items).map(([k, v]) => `  item ${k}: ${v.pass} pass, ${v.fail} fail`).join("\n"));
  [...res.fail, ...res.warn].forEach(l => console.log(l));
  process.exit(res.fail.length ? 1 : 0);
});
