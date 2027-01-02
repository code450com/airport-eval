// Daily site check (2026-12-12). Opens the live site in headless Chromium at iPhone and iPad sizes and taps
// through the main screens, looking for the kinds of breaks that have bitten us: script errors, buttons that
// don't respond, tiles that don't open or close in place, tabs that don't switch, and pages wider than the screen.
// Read-only: it never changes any file in the repo. Results go to smoke-out/ (report.md, results.json, screenshots).
//   BASE_URL=https://code450com.github.io/airport-eval/ node smoke/smoke.js
// Outside services (weather, NOTAMs, maps) can be slow or down: those show as warnings, never as failures.
const { chromium, webkit, devices } = require("playwright");
const fs = require("fs"), path = require("path");

const BASE = (process.env.BASE_URL || "https://code450com.github.io/airport-eval/").replace(/#.*$/, "");
const OUT = process.env.OUT_DIR || "smoke-out";
const SLOW_MS = +process.env.SLOW_MS || 1500;   // a tap must show something within this
const DEVICES = [
  ["iPhone", devices["iPhone 13"]],
  ["iPad", devices["iPad Pro 11"]],
  ["iPad landscape", devices["iPad Pro 11 landscape"]],
];
const SCENES = [
  { name: "First visit", hash: "", firstRun: true },
  { name: "KAPA", hash: "KAPA" },
  { name: "KASE", hash: "KASE" },
  { name: "Trip KFNL to KROC", hash: "KFNL-KROC", trip: true },
];
fs.mkdirSync(OUT, { recursive: true });
const fails = [], warns = [], passes = [], shots = [];
const slug = s => s.replace(/[^a-z0-9]+/gi, "-").toLowerCase();

async function scene(browser, [dname, dev], sc) {
  const tag = `${dname} · ${sc.name}`, F = m => fails.push(`${tag}: ${m}`), W = m => warns.push(`${tag}: ${m}`), P = m => passes.push(`${tag}: ${m}`);
  const ctx = await browser.newContext({ ...dev });
  if (!sc.firstRun) await ctx.addInitScript(() => { try { localStorage.setItem("profSeen", "1"); } catch (e) {} });
  const page = await ctx.newPage(), origin = new URL(BASE).origin + new URL(BASE).pathname.replace(/\/?$/, "/"), pageErrs = [], ownBad = [], extBad = new Set(), shards = [];
  page.on("pageerror", e => { const m = e.message, o = m.match(/frame with origin "([^"]+)"/); if (o && !origin.startsWith(o[1])) return; pageErrs.push(m); }); // errors inside outside sites' frames (e.g. the traffic map) are theirs
  page.on("dialog", d => d.dismiss().catch(() => {}));
  page.on("popup", p => p.close().catch(() => {}));
  page.on("requestfailed", r => { const u = r.url(); if (u.startsWith(origin)) ownBad.push(`${u.slice(origin.length - 1)} (${r.failure() && r.failure().errorText})`); else if (/^https?:/.test(u)) extBad.add(new URL(u).host); });
  page.on("response", r => { const u = r.url(); if (u.startsWith(origin)) { if (r.status() >= 400) ownBad.push(`${u.slice(origin.length - 1)} (HTTP ${r.status()})`); if (/\/shards\/\d+\.json/.test(u)) shards.push(r.status()); }
    else if (r.status() >= 500 && /^https?:/.test(u)) extBad.add(new URL(u).host); });
  const shot = async n => { const f = `${slug(dname)}--${slug(sc.name)}--${slug(n)}.png`; try { await page.screenshot({ path: path.join(OUT, f), fullPage: false }); shots.push(f); } catch (e) {} return f; };
  const overflow = async where => { const o = await page.evaluate(() => { const w = document.documentElement.clientWidth, sw = document.documentElement.scrollWidth;
      if (sw <= w + 1) return null; const wide = [...document.querySelectorAll("body *")].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > w + 1 && getComputedStyle(e).position !== "fixed"; })
        .filter(e => !e.closest(".leaflet-container, .rgtabs, [style*='overflow']")).slice(0, 3).map(e => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (e.className && typeof e.className === "string" ? "." + e.className.split(" ")[0] : ""));
      return `page is ${sw}px wide on a ${w}px screen${wide.length ? " (" + wide.join(", ") + ")" : ""}`; });
    if (o) { F(`sideways overflow ${where}: ${o}`); await shot("overflow " + where); } };
  // Taps an element and waits for the page to react (any DOM change, or the given test). Returns ms, or -1 if nothing happened.
  const tapTimed = async (loc, test) => {
    await page.evaluate(() => { window.__chg = 0; window.__mo && window.__mo.disconnect(); window.__mo = new MutationObserver(() => { window.__chg = window.__chg || performance.now(); }); window.__mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); window.__t0 = performance.now(); });
    try { await loc.scrollIntoViewIfNeeded({ timeout: 3000 }); await page.evaluate(() => { window.__t0 = performance.now(); window.__chg = 0; }); await loc.tap({ timeout: 4000 }); } catch (e) { return { ms: -1, err: e.message.split("\n")[0] }; }
    const t = Date.now(); while (Date.now() - t < 5000) { const ok = test ? await page.evaluate(test).catch(() => false) : await page.evaluate(() => !!window.__chg); if (ok) return { ms: Math.round(await page.evaluate(() => (window.__chg || performance.now()) - window.__t0)) }; await page.waitForTimeout(50); }
    return { ms: -1 };
  };

  try {
    const t0 = Date.now();
    await page.goto(BASE + (sc.hash ? "#" + sc.hash : ""), { waitUntil: "load", timeout: 60000 });
    const ready = await page.waitForFunction(() => window.G5DATA && G5DATA.apts && Object.keys(G5DATA.apts).length > 1000, null, { timeout: 30000 }).then(() => true, () => false);
    if (!ready) { F("airport data (data.js) did not load within 30 s"); await shot("no data"); return; }
    if (!(await page.waitForFunction(() => window.__aeApp, null, { timeout: 15000 }).then(() => true, () => false))) { F("main script (app.min.js) didn't run to its end: the page is half-built (plain tiles, no trip board)"); await shot("half-built"); return; }
    P(`loaded in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
    await page.waitForTimeout(2500);
    await overflow("after load");

    if (sc.firstRun) {
      const spin = page.getByText("Take it for a spin", { exact: false }).first();
      if (!(await spin.isVisible().catch(() => false))) F("first-visit card or its 'Take it for a spin' button is missing");
      else { const r = await tapTimed(spin, () => document.querySelectorAll("#tp-tabs button").length > 0 || !!document.getElementById("apt").value);
        if (r.ms < 0) F("'Take it for a spin' did nothing within 5 s"); else { P(`demo trip started in ${r.ms} ms`); await page.waitForTimeout(2500); await overflow("in the demo trip"); } }
      await shot("first visit");
      return;
    }

    if (sc.trip) { // trip tabs: DEP · ROUTE · DEST
      const tabs = page.locator("#tp-tabs button[role=tab]"), n = await tabs.count();
      if (n < 3) F(`trip tabs missing (found ${n}, expected DEP, ROUTE and DEST)`);
      for (let i = n - 1; i >= 0; i--) { const b = tabs.nth(i), lbl = (await b.innerText()).replace(/\s+/g, " ").trim();
        const r = await tapTimed(b, `(() => { const b = document.querySelectorAll("#tp-tabs button[role=tab]")[${i}]; return b && b.getAttribute("aria-selected") === "true"; })()`);
        if (r.ms < 0) F(`trip tab "${lbl}" didn't switch${r.err ? " (" + r.err + ")" : ""}`); else if (r.ms > SLOW_MS) W(`trip tab "${lbl}" took ${r.ms} ms`);
        await page.waitForTimeout(400); await overflow(`on trip tab "${lbl}"`); }
      if (n >= 3) P(`${n} trip tabs switch`);
      // Route strip picks (runway, SID, STAR, approach boxes) on the ROUTE view
      const rt = page.locator("#tp-tabs button[data-v=rt]"); if (await rt.count()) { await rt.first().tap().catch(() => {}); await page.waitForTimeout(1500); }
      const picks = page.locator("#tplk .rqb"), pn = await picks.count();
      if (!pn) W("route strip boxes not showing (may wait on weather/D-ATIS)");
      for (let i = 0; i < Math.min(pn, 6); i++) { const b = picks.nth(i); if (!(await b.isVisible().catch(() => false))) continue; const r = await tapTimed(b);
        if (r.ms < 0) F(`route strip box ${i + 1} didn't respond to a tap`); else if (r.ms > SLOW_MS) F(`route strip box ${i + 1} took ${r.ms} ms to respond (stalled?)`); }
      if (pn) P(`${Math.min(pn, 6)} route strip boxes respond`);
      const dep = page.locator("#tp-tabs button[data-t=dep]"); if (await dep.count()) { await dep.first().tap().catch(() => {}); await page.waitForTimeout(800); }
    }

    // Tiles: each visible tile opens in place, shows something, and its close arrow closes it.
    const keys = await page.evaluate(() => [...document.querySelectorAll(".ckb[data-rg], [data-check]")].filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== "hidden")
      .map(e => e.dataset.rg ? `[data-rg="${e.dataset.rg}"]` : `[data-check="${e.dataset.check}"]`).filter((k, i, a) => a.indexOf(k) === i));
    if (keys.length < 8) F(`only ${keys.length} tiles showing (expected 8 or more)`);
    let opened = 0, gtabs = 0;
    for (const sel of keys) {
      const k = sel.replace(/\W+/g, " ").trim(), b = page.locator(sel).filter({ visible: true }).first(); if (!(await b.count())) continue;
      const name = ((await b.locator(".ckt").first().innerText().catch(() => "")) || k).replace(/\s+/g, " ").trim();
      if (sel === '[data-check="hsp"]') continue; // opens a PDF in a new tab
      const r = await tapTimed(b, `(() => { const b = document.querySelector('${sel}'); return b && b.getAttribute("aria-expanded") === "true"; })()`);
      if (r.ms < 0) { F(`tile "${name}" didn't open${r.err ? " (" + r.err + ")" : ""}`); await shot("tile " + k); continue; }
      if (r.ms > SLOW_MS) F(`tile "${name}" took ${r.ms} ms to open (stalled?)`);
      opened++;
      await page.waitForTimeout(900);
      const st = await page.evaluate(() => { const o = document.getElementById("out"); return { len: o ? o.innerText.trim().length : 0, txt: o ? o.innerText.slice(0, 200) : "" }; });
      if (!st.len) W(`tile "${name}" opened but stayed empty after 1 s`);
      // The opened NOTAMs tile must finish loading (2027-01-01: a script error left it on "LOADING…" while its cover had loaded).
      // Even with the NOTAM feed down it falls back to FAA links, so LOADING after 20 s means the page itself broke.
      if (await page.evaluate(() => !!document.getElementById("ntbox"))) {
        const nt = await page.waitForFunction(() => { const b = document.getElementById("ntbox"); return !b || !/^\s*LOADING/i.test(b.innerText); }, null, { timeout: 20000 }).then(() => true, () => false);
        if (!nt) { F(`opened NOTAMs in "${name}" stayed on LOADING for 20 s`); await shot("ntm loading " + k); } else P(`opened NOTAMs in "${name}" finished loading`);
      }
      await overflow(`with "${name}" open`);
      // group tabs inside the tile (e.g. Weather · Winds · ...)
      // On iPhone the opened tile hides its tab row and the chips in the tile's own header are the tabs (since 04af363); tap whichever set shows.
      const TABQ = `(() => { const v = e => e.getClientRects().length > 0; const r = [...document.querySelectorAll("#checks .ckins > .rgtabs:not([hidden]) button[role=tab]")].filter(v);
        return r.length ? r : [...document.querySelectorAll('#checks .ckb[aria-expanded="true"] .rgch [data-rgt]')].filter(v); })()`;
      const ON = `(e => e && (e.getAttribute("aria-selected") === "true" || (e.matches(".rgch [data-rgt]") && !!document.querySelector('#checks .ckb[aria-expanded="true"] + .ckins .rgtabs [data-rgt="' + e.dataset.rgt + '"][aria-selected="true"]'))))`;
      const gn = Math.min(await page.evaluate(`${TABQ}.length`), 6);
      for (let i = 0; i < gn; i++) { const g = (await page.evaluateHandle(`${TABQ}[${i}]`)).asElement(); if (!g || await page.evaluate(`${ON}(${TABQ}[${i}])`)) continue;
        const gl = (await g.innerText().catch(() => "")).replace(/\s+/g, " ").trim(); let gr = await tapTimed(g, `${ON}(${TABQ}[${i}])`);
        if (gr.ms < 0) { await page.waitForTimeout(1000); const g2 = (await page.evaluateHandle(`${TABQ}[${i}]`)).asElement(); if (g2) gr = await tapTimed(g2, `${ON}(${TABQ}[${i}])`); } // one retry: a slow runner or a re-render can swallow a tap
        if (gr.ms < 0) F(`tab "${gl}" in "${name}" didn't switch`); else { gtabs++; if (gr.ms > SLOW_MS) W(`tab "${gl}" in "${name}" took ${gr.ms} ms`); } }
      // close: the arrow tab under the open tile (tiles close in place, no separate X)
      const x = page.locator("#checks .clbot").filter({ visible: true }).first();
      if (!(await x.count())) { F(`tile "${name}" has no close arrow under it`); await b.tap().catch(() => {}); }
      else { const cr = await tapTimed(x, `(() => { const b = document.querySelector('${sel}'); return b && b.getAttribute("aria-expanded") !== "true"; })()`);
        if (cr.ms < 0) { F(`close button on "${name}" didn't close it`); await shot("close " + k); await b.tap().catch(() => {}); } else if (cr.ms > SLOW_MS) W(`closing "${name}" took ${cr.ms} ms`); }
      await page.waitForTimeout(300);
    }
    P(`${opened} of ${keys.length} tiles opened and closed; ${gtabs} tabs inside tiles switched`);
    await page.evaluate(() => scrollTo(0, 0)); await shot("tiles");
  } catch (e) { F(`check stopped: ${e.message.split("\n")[0]}`); await shot("stopped"); }
  finally {
    pageErrs.filter((m, i, a) => a.indexOf(m) === i).forEach(m => F(`script error: ${m}`));
    ownBad.filter((m, i, a) => a.indexOf(m) === i).forEach(m => (/^\/(shards|routes|reg|wreg)\/|^\/trauma\.js/.test(m) ? W : F)(`site file failed: ${m}`));
    if (sc.hash && !shards.length) W("no per-airport shard file was fetched (page fell back to the whole files)");
    if (extBad.size) W(`outside services not answering: ${[...extBad].join(", ")}`);
    await ctx.close();
  }
}

// Start checks (2027-01-01, after a half-built page on an iPad): the page must finish starting in Safari's engine (WebKit) as well as
// Chromium, on a reopen answered by the saved copy (sw.js), and with no connection once it has been opened. The saved page must always
// have its main script saved with it.
async function startChecks() {
  for (const [bn, bt, dn] of [["Chromium", chromium, "iPad Pro 11"], ["Safari engine", webkit, "iPad Pro 11"], ["Safari engine", webkit, "iPhone 13"]]) {
    const tag = `${bn} ${dn.replace(/ Pro 11| 13/, "")} · start`; let b;
    try { b = await bt.launch(); } catch (e) { warns.push(`${tag}: couldn't start ${bn} (${e.message.split("\n")[0]})`); continue; }
    const ctx = await b.newContext({ ...devices[dn] }), page = await ctx.newPage(), errs = [];
    page.on("pageerror", e => errs.push(e.message)); page.on("dialog", d => d.dismiss().catch(() => {})); page.on("popup", p => p.close().catch(() => {}));
    const ran = async () => page.waitForFunction(() => window.__aeApp, null, { timeout: 20000 }).then(() => true, () => false);
    const bad = async (m, n) => { fails.push(`${tag}: ${m}${errs.length ? " (" + errs[0].slice(0, 160) + ")" : ""}`); try { const f = `start--${slug(tag)}--${n}.png`; await page.screenshot({ path: path.join(OUT, f) }); shots.push(f); } catch (e) {} };
    try {
      await page.goto(BASE, { waitUntil: "domcontentloaded", timeout: 90000 });
      if (!(await ran())) { await bad("main script didn't run on first open (half-built page)", "first"); continue; }
      // wait for sw.js to save the page and its script (registers 3 s after load)
      let saved = null; for (let i = 0; i < 60 && !saved; i++) { await page.waitForTimeout(1000); saved = await page.evaluate(async () => { if (!window.caches) return null; const k = (await (await caches.open("ae-site-v1")).keys()).map(q => q.url); const pg = k.find(u => /\/airport-eval\/$|:\d+\/$/.test(u)); return pg && k.some(u => /app\.min\.js\?v=/.test(u)) ? k.length : null; }).catch(() => null); }
      if (!saved) { warns.push(`${tag}: the saved copy (sw.js) didn't save the page and its script within 60 s`); }
      await page.reload({ waitUntil: "domcontentloaded", timeout: 90000 });
      if (!(await ran())) { await bad("main script didn't run when reopened from the saved copy", "reopen"); continue; }
      if (saved && bn === "Chromium") { await ctx.setOffline(true); await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 }).catch(() => {});
        const ok = await ran(); await ctx.setOffline(false); if (!ok) { await bad("main script didn't run when reopened with no connection", "offline"); continue; } passes.push(`${tag}: opens with no connection`); }
      // saved settings change the start path: Mach speed with no burn entered crashed the start (bpmAll, 2027-01-01)
      await page.evaluate(() => { const v = JSON.parse(localStorage.getItem("prefs") || "{}"); Object.assign(v, { spdM: "m", mach: 0.85, burn: "" }); localStorage.setItem("prefs", JSON.stringify(v)); });
      await page.reload({ waitUntil: "domcontentloaded", timeout: 90000 });
      if (!(await ran())) { await bad("main script didn't run with Mach speed saved in settings", "mach"); continue; }
      passes.push(`${tag}: page finished starting (first open, reopen, Mach settings)`);
    } catch (e) { await bad(`start check stopped: ${e.message.split("\n")[0]}`, "stopped"); }
    finally { await b.close().catch(() => {}); }
  }
}

(async () => {
  if (!process.env.ONLY) { console.log("▶ start checks"); await startChecks(); }
  const browser = await chromium.launch();
  const only = process.env.ONLY ? new RegExp(process.env.ONLY, "i") : null;
  for (const d of DEVICES) for (const s of SCENES) { if (only && !only.test(`${d[0]} ${s.name}`)) continue; console.log(`▶ ${d[0]} · ${s.name}`); await scene(browser, d, s); }
  await browser.close();
  const when = new Date().toISOString().replace("T", " ").slice(0, 16) + "Z";
  const md = [`## Site check ${fails.length ? "found problems" : "passed"} (${when})`, "", `Site: ${BASE}`, "",
    fails.length ? `### Problems (${fails.length})\n` + fails.map(x => `- ${x}`).join("\n") : "No problems found.", "",
    warns.length ? `### Warnings (${warns.length}), outside services or slow but working\n` + warns.map(x => `- ${x}`).join("\n") : "", "",
    `<details><summary>What passed (${passes.length})</summary>\n\n` + passes.map(x => `- ${x}`).join("\n") + "\n</details>", "",
    "Screenshots are in this run's **smoke-screenshots** download on the Actions page."].join("\n");
  fs.writeFileSync(path.join(OUT, "report.md"), md);
  fs.writeFileSync(path.join(OUT, "results.json"), JSON.stringify({ when, base: BASE, fails, warns, passes, shots }, null, 1));
  console.log("\n" + md);
  process.exit(fails.length ? 1 : 0);
})();
