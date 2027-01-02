// Daily NOTAM placement audit (Steven 2026-12-30: "critique your own work, challenge placement, and make corrections").
// Runs the app's own NOTAM reader and placer (the twq* / twqSpot code in app.js, loaded as-is) on every live taxiway and ramp NOTAM,
// then tests each placement with rules the placer itself doesn't use, so a wrong placement is caught by a second, independent look.
// In:  audit/work/notams.json {LID: [text, ...]}, audit/work/osm/<LID>.json (OpenStreetMap ways, as the app loads them), data.js, geo/<LID>.json
//      audit/work/gates/<LID>.json (OpenStreetMap gates, [[name, lat, lon]])
// Out: audit/work/result.json [{ lid, raw, id, kind, how, flags: [...], segs: [[[lat, lon], ...]], ring }]
// Rules:
//   name   the closed stretch is on a taxiway whose FAA diagram label of that name is more than 600 ft away (OpenStreetMap name may be wrong)
//   ends   a BTN end is more than 350 ft from the place the NOTAM names for it
//   len    the closed stretch is shorter than 30 ft or longer than 9,000 ft
//   whole  the limits weren't placed, so the whole taxiway is marked
//   none   the taxiway / ramp isn't on the map at all
//   approx a pad or ramp spot is off the mapped pavement (unconfirmed)
//   nopic  a ramp NOTAM got no picture
//   case   one of the solved cases in audit/cases.json no longer places where it was checked right
const fs = require("fs"), vm = require("vm"), path = require("path");
const ROOT = path.resolve(__dirname, ".."), W = path.join(__dirname, "work");
const html = fs.readFileSync(path.join(ROOT, "app.js"), "utf8").split("\n"); // the page's main script (moved out of index.html 2027-01-01)
const a = html.findIndex(l => l.startsWith("function txProj(A)")), b = html.findIndex(l => l.startsWith("function txParse(")) - 1;
if (a < 0 || b < a) { console.error("audit: placer code not found in app.js"); process.exit(1); }
const C = { console, Math, Set, Map, Array, Object, String, Number, JSON, RegExp, FT_DEG: 364567, GEOW: {}, GEOWN: {}, GEOS: {}, TWC_GATES: {}, lidOfA: A => A.__lid };
vm.createContext(C);
vm.runInContext(html.slice(a, b + 1).join("\n") + "\n;this.X = { txProj, twqCtx, twqParse, twqPlace, twqGeo, twqSpot, spTok, twqIn, twqPave, twqGates, txPtSeg, txCum, SP_PAD };", C);
const X = C.X;
const dj = fs.readFileSync(path.join(ROOT, "data.js"), "utf8"), DATA = JSON.parse(dj.slice(dj.indexOf("=") + 1, dj.trimEnd().lastIndexOf(";")));
const SPOTS = process.env.AUDIT_SPOTS ? JSON.parse(fs.readFileSync(process.env.AUDIT_SPOTS, "utf8")) : {}; // local testing only
const N = JSON.parse(fs.readFileSync(path.join(W, "notams.json"), "utf8"));
const NC = { n: 0, e: 0 }, out = [], segD = (s, L) => { let m = 1e9; L.forEach(c => { for (let j = 1; j < c.length; j++) s.forEach(p => { m = Math.min(m, X.txPtSeg(p, c[j - 1], c[j])); }); }); return m; };
for (const [lid, T] of Object.entries(N)) {
  const A0 = DATA.apts[lid]; if (!A0) continue; const A = { ...A0, __lid: lid };
  let osm = null; try { osm = JSON.parse(fs.readFileSync(path.join(W, "osm", lid + ".json"), "utf8")); } catch (e) {}
  if (!osm || !osm.length) continue; // map not fetched (Overpass busy): skip rather than flag everything
  let g = null; try { g = JSON.parse(fs.readFileSync(path.join(ROOT, "geo", lid + ".json"), "utf8")); } catch (e) {}
  if (g && g.d && g.d.t && g.d.t[2] < -5 && g.d.t[6] > 5) delete g.d; // chart fit turned upside down: the app doesn't use it either (geoFit)
  try { C.TWC_GATES[lid] = JSON.parse(fs.readFileSync(path.join(W, "gates", lid + ".json"), "utf8")); } catch (e) {} // gates, as the app loads them
  C.GEOW[lid] = g && g.d && g.d.w ? g.d.w.filter(w => w[0] !== "X") : []; C.GEOWN[lid] = g && g.wn ? new Set(g.wn) : undefined; C.GEOS[lid] = (g && g.d && g.d.s) || (SPOTS[lid] && SPOTS[lid].s) || [];
  const P = X.txProj(A); if (!P) continue; const ctx = X.twqCtx(A, osm, lid, P), LL = s => s.map(q => P.inv(q).map(v => +v.toFixed(6)));
  for (const raw0 of T) { const t = String(raw0).toUpperCase().replace(/\s+/g, " ").trim(); if (!/\b(CLSD|CLOSED|WIP|CONST)\b/.test(t)) continue;
    const rec = (o) => out.push({ lid, raw: t, ...o });
    const m = /\bAPRON\s+(.+?)\s+(?:(NORTH|SOUTH|EAST|WEST|(?:NORTH|SOUTH)(?:EAST|WEST)|[NS][EW]?|[EW])\s+(\d+)\s?FT\s+)?(CLSD|CLOSED|WIP)\b/.exec(t);
    if (m && !/\bTWY\b/.test(m[1]) && !/^(?:TXLS?|TAXILANES?)\b/.test(m[1])) { // ramp NOTAM: same order as the app's close-up (map name, then the FAA label)
      const tok = s => String(s || "").toUpperCase().replace(/\bGA\b/g, "GENERAL AVIATION").replace(/\b(APRON|RAMP|PARKING|AREA|THE)\b/g, " ").replace(/[^A-Z0-9 ]/g, " ").split(/\s+/).filter(Boolean), want = tok(m[1]);
      const gz = X.twqGates(m[1], ctx); if (gz) { rec({ id: m[1], kind: "ramp", how: `between gates ${gz.ids.join(" and ")}`, flags: [], segs: [LL(gz.poly.concat([gz.poly[0]]))] }); continue; }
      const hit = want.length && osm.filter(e => e.tags.aeroway === "apron" && (e.tags.name || e.tags.ref) && e.geometry.length > 3).find(e => { const T2 = tok(e.tags.name || e.tags.ref); return T2.length && (want.every(w => T2.includes(w)) || T2.every(w => want.includes(w))); });
      if (hit) { let R0 = hit.geometry.map(q => P(q.lat, q.lon)); const side = { N: "NORTH", S: "SOUTH", E: "EAST", W: "WEST" }[m[2]] || m[2] || "", ft = +m[3] || 0; // "RAMP E 600FT": only that strip, as the app draws it
        if (/^(NORTH|SOUTH|EAST|WEST)$/.test(side) && ft) { const ax = side === "EAST" || side === "WEST" ? 0 : 1, lo = side === "WEST" || side === "NORTH", v = R0.map(p => p[ax]), L = lo ? Math.min(...v) + ft : Math.max(...v) - ft, inn = p => lo ? p[ax] <= L : p[ax] >= L, o2 = [];
          R0.forEach((a, i) => { const b = R0[(i + 1) % R0.length]; if (inn(a)) o2.push(a); if (inn(a) !== inn(b)) { const k = (L - a[ax]) / (b[ax] - a[ax]); o2.push([a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])]); } }); if (o2.length > 2) R0 = o2.concat([o2[0]]); }
        rec({ id: m[1], kind: "ramp", how: "map name", flags: [], segs: [LL(R0)] }); continue; }
      const sp = X.twqSpot(m[1], ctx);
      if (sp) { rec({ id: m[1], kind: "ramp", how: `FAA label "${sp.nm}"${sp.near ? " (nearest to the place named)" : ""}`, flags: sp.approx ? ["approx"] : [], segs: [], ring: [...P.inv(sp.p).map(v => +v.toFixed(6)), X.SP_PAD.test(X.spTok(m[1]).join(" ")) ? 130 : 220] }); continue; }
      rec({ id: m[1], kind: "ramp", how: "", flags: ["nopic"], segs: [] }); continue; }
    let q = null; try { q = X.twqParse(t); } catch (e) {} if (!q) continue;
    q.parts.forEach(pt => { let r; try { r = X.twqPlace(pt, ctx); } catch (e) { rec({ id: pt.id, kind: "taxiway", how: "error " + e.message, flags: ["none"], segs: [] }); return; }
      const f = [], note = []; if (r.none) f.push("none"); else if (!r.exact) f.push("whole"); if (r.approx) f.push("approx");
      const segs = (r.segs || []).filter(s => s.length > 1);
      if (!r.none && r.exact && !r.whole && !r.pad) { const len = segs.reduce((s, c) => s + X.txCum(c).slice(-1)[0], 0); if (len < 30 || len > 9000) f.push("len");
        const lab = ctx.gw.filter(w => w[0] === pt.id).map(w => w[1]); if (lab.length) { NC.n++; const chains = (ctx.CH[pt.id] || []).filter(c => segs.some(s => segD([s[Math.floor(s.length / 2)]], [c]) < 30)), d = Math.min(...lab.map(p => segD([p], chains.length ? chains : segs))); if (d > 600) { f.push("name"); note.push(`FAA label ${pt.id} is ${Math.round(d)} ft away`); } }
        if (pt.lim && pt.lim.k === "btn" && !pt.lim.sub && r.ends) [pt.lim.x, pt.lim.y].filter(ref => ref && (ref.ty === "TWY" || ref.ty === "RWY")).forEach((ref, i) => { NC.e++; const G = X.twqGeo(ref, ctx), e = r.ends.map(p => Math.min(G.L.length ? segD([p], G.L) : 1e9, ...G.pts.map(o => Math.hypot(o.p[0] - p[0], o.p[1] - p[1])), ...(ref.ty === "TWY" ? ctx.gw.filter(w => w[0] === ref.id).map(w => Math.hypot(w[1][0] - p[0], w[1][1] - p[1])) : []), ...G.poly.map(pl => X.twqIn(p, pl) ? 0 : segD([p], [pl.concat([pl[0]])])))), tol = ref.ty === "RWY" ? ((G.rw && G.rw.w) || 150) / 2 + 300 : 350;
          if (Math.min(...e) > tol) { f.push("ends"); note.push(`${ref.txt} is ${Math.round(Math.min(...e))} ft from the nearest end`); } }); }
      rec({ id: pt.id, lim: pt.lim ? JSON.stringify(pt.lim) : "", kind: "taxiway", how: r.est || r.why || (r.exact ? "placed" : ""), flags: [...new Set(f)], note: note.join("; "), segs: segs.map(LL) }); }); } }
// solved cases (audit/cases.json) stay solved: each must still be placed, with its ends (or pad / ramp centre) within 250 ft of where it was checked right
let CASES = []; try { CASES = JSON.parse(fs.readFileSync(path.join(__dirname, "cases.json"), "utf8")); } catch (e) {}
const ft = (a, b) => Math.hypot((a[0] - b[0]) * 364567, (a[1] - b[1]) * 364567 * Math.cos(a[0] * Math.PI / 180));
const ptsOf = o => o.ring ? [o.ring.slice(0, 2)] : /ring is drawn/.test(o.how || "") ? o.segs.map(s => [s.reduce((a, p) => a + p[0], 0) / s.length, s.reduce((a, p) => a + p[1], 0) / s.length]) : o.segs.flatMap(s => [s[0], s[s.length - 1]]);
const caseRes = CASES.map(c => { const raw = c.raw.toUpperCase().replace(/\s+/g, " ").trim(), o = out.find(z => z.lid === c.lid && z.raw === raw && z.id === c.id);
  if (!o) return { ...c, ok: null, why: "not run (no map for that airport today)" };
  const P = ptsOf(o), bad = o.flags.some(f => ["whole", "none", "nopic"].includes(f)) || !P.length || c.pts.some(p => Math.min(...P.map(q => ft(p, q))) > 250) || P.some(q => Math.min(...c.pts.map(p => ft(p, q))) > 250);
  if (bad) o.flags.push("case"); return { lid: c.lid, raw: c.raw, id: c.id, ok: !bad, why: bad ? "placement changed from the checked one" : "" }; });
fs.writeFileSync(path.join(W, "cases.json"), JSON.stringify(caseRes));
fs.writeFileSync(path.join(W, "result.json"), JSON.stringify(out));
const n = k => out.filter(o => o.flags.includes(k)).length;
console.log(`audit: ${out.length} placements (${NC.n} label checks, ${NC.e} end checks), flagged name ${n("name")}, ends ${n("ends")}, len ${n("len")}, approx ${n("approx")}, whole ${n("whole")}, none ${n("none")}, nopic ${n("nopic")}; solved cases ${caseRes.filter(c => c.ok).length}/${caseRes.length} kept, ${caseRes.filter(c => c.ok === false).length} broken`);
