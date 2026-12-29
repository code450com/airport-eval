// Position checks (Airport Eval, 2026-12-16, Steven picked P2 P3 C2 C1 C3 L1 O1 O2).
// The oceanic "10 minutes after each waypoint" plot: the iPad's GPS fix against the cleared route, distance off track, a log.
// Shared by the Position checks tab in Airport Eval and the offline page etp/ (same origin, so both read the same localStorage):
//   pcRoute = { k, dep, dest, P: [[id, lat, lon, oceanic 0|1]], tas, at,   last route the app sent (the offline page uses it)
//               E: [{ la, lo, a, b, t, cr, k, n, pl }] ETPs (a/b = the two airports, t = min one engine out, cr = critical, pl = from the pasted plan),
//               A: [[id, lat, lon, "etp"|"alt"|"div"]] airports to divert to (2026-12-29: ETPs and diverts on the plotting chart) }
//   pcShow  = { etp: bool, div: bool }  what the plotting chart shows
//   pcLog   = { k: [{ wp, t, la, lo, x, a, kind: "A"|"M"|"L", acc }] }       checks per trip (dep-dest), last 12 trips
//   pcSt    = { k, on, leg, due: { i, wp, at, fix }, every, amb, chime }     running state, so a reload picks up where it was
//   pcSt.src = "gps" (this device's location) | "fms" (pilot taps Passed at the waypoint, then types the FMS present position: Wi-Fi-only iPads)
// The iPad fix is an independent cross-check, not an approved LRNS. Not for navigation.
(function () {
if (window.PCW) return;
const R_NM = 3440.065, D2R = Math.PI / 180, TEN = 600000, AUTO = 180000;
const ls = { get(k, d) { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} } };
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// ---- geometry (great circle, nautical miles) ----
function dist(a, b) { const p1 = a[0] * D2R, p2 = b[0] * D2R, dp = p2 - p1, dl = (b[1] - a[1]) * D2R; return 2 * Math.asin(Math.min(1, Math.sqrt(Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2))) * R_NM; }
function brg(a, b) { const p1 = a[0] * D2R, p2 = b[0] * D2R, dl = (b[1] - a[1]) * D2R; return Math.atan2(Math.sin(dl) * Math.cos(p2), Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl)); }
function gcAt(a, b, f) { const d = dist(a, b) / R_NM; if (d < 1e-9) return a.slice(); const A = Math.sin((1 - f) * d) / Math.sin(d), B = Math.sin(f * d) / Math.sin(d), p1 = a[0] * D2R, l1 = a[1] * D2R, p2 = b[0] * D2R, l2 = b[1] * D2R;
  const x = A * Math.cos(p1) * Math.cos(l1) + B * Math.cos(p2) * Math.cos(l2), y = A * Math.cos(p1) * Math.sin(l1) + B * Math.cos(p2) * Math.sin(l2), z = A * Math.sin(p1) + B * Math.sin(p2); return [Math.atan2(z, Math.hypot(x, y)) / D2R, Math.atan2(y, x) / D2R]; }
// cross-track (+ right of course) and along-track on leg a->b
function xa(a, b, p) { const d13 = dist(a, p) / R_NM, t13 = brg(a, p), t12 = brg(a, b), x = Math.asin(Math.sin(d13) * Math.sin(t13 - t12)), at = Math.acos(Math.max(-1, Math.min(1, Math.cos(d13) / Math.cos(x)))) * R_NM;
  return { x: x * R_NM, at: Math.cos(t13 - t12) < 0 ? -at : at, d: dist(a, b) }; }
// ---- formats ----
const z2 = n => String(n).padStart(2, "0");
const hz = t => { const d = new Date(t); return z2(d.getUTCHours()) + z2(d.getUTCMinutes()) + "Z"; };
const ddm = (v, h, w) => { const a = Math.abs(v); let d = Math.floor(a), m = Math.round((a - d) * 600) / 10; if (m >= 60) { d++; m = 0; } return h[v < 0 ? 1 : 0] + String(d).padStart(w, "0") + "°" + m.toFixed(1).padStart(4, "0") + "'"; };
const pos = (la, lo) => ddm(la, "NS", 2) + " " + ddm(lo, "EW", 3);
const offTxt = x => Math.abs(x) < 0.05 ? "On track" : `${Math.abs(x).toFixed(Math.abs(x) < 10 ? 1 : 0)} NM ${x > 0 ? "R" : "L"}`;
// LRNS position typed or pasted: N5104.2 W03804.9 · 5104.2N03804.9W · N51°04.2' W038°04.9' · 51 04.2N 038 04.9W · 51.07 -38.08 · 5250N (ARINC) · 52N050W
function parsePos(s) { s = String(s || "").toUpperCase().replace(/[°º'′"″,]/g, " ").replace(/\s+/g, " ").trim(); let m;
  const dm = (d, m2) => +d + (parseFloat(m2) || 0) / 60;
  if ((m = /^([NS])\s?(\d{1,2})\s?(\d{2}(?:\.\d+)?)?\s?\/?\s?([EW])\s?(\d{1,3})\s?(\d{2}(?:\.\d+)?)?$/.exec(s))) return [dm(m[2], m[3]) * (m[1] === "S" ? -1 : 1), dm(m[5], m[6]) * (m[4] === "W" ? -1 : 1)];
  if ((m = /^(\d{1,2})\s?(\d{2}(?:\.\d+)?)?\s?([NS])\s?\/?\s?(\d{1,3})\s?(\d{2}(?:\.\d+)?)?\s?([EW])$/.exec(s))) return [dm(m[1], m[2]) * (m[3] === "S" ? -1 : 1), dm(m[4], m[5]) * (m[6] === "W" ? -1 : 1)];
  if ((m = /^(-?\d{1,2}(?:\.\d+)?)\s(-?\d{1,3}(?:\.\d+)?)$/.exec(s))) return [+m[1], +m[2]];
  return null; }
// ARINC 424 5-character: letter last = longitude under 100 (5250N = 52N 050W), letter in the middle = 100 or more (52N50 = 52N 150W).
// N = north/west, E = north/east, S = south/east, W = south/west.
function arinc(s) { let m = /^(\d{2})(\d{2})([NESW])$/.exec(s), la, lo, q; if (m) { la = +m[1]; lo = +m[2]; q = m[3]; } else if ((m = /^(\d{2})([NESW])(\d{2})$/.exec(s))) { la = +m[1]; lo = 100 + +m[3]; q = m[2]; } else return null;
  return q === "N" ? [la, -lo] : q === "E" ? [la, lo] : q === "S" ? [-la, lo] : [-la, -lo]; }
function readPos(s) { const t = String(s || "").toUpperCase().trim(); return arinc(t.replace(/\s/g, "")) || parsePos(t); }
// ---- state ----
const S = { route: ls.get("pcRoute", null), st: ls.get("pcSt", {}), fix: null, wid: null, err: "", tick: null, wake: null, views: new Set(), land: null, landUrl: "land.json", trail: [] };
const saveSt = () => ls.set("pcSt", S.st);
const fms = () => S.st.src === "fms", isOn = () => S.wid != null || (fms() && !!S.st.on);
const key = () => S.route ? S.route.k : "";
const logOf = () => (ls.get("pcLog", {})[key()] || []);
function logAdd(e) { const L = ls.get("pcLog", {}), k = key(); (L[k] = L[k] || []).push(e); const ks = Object.keys(L); if (ks.length > 12) ks.slice(0, ks.length - 12).forEach(x => delete L[x]); ls.set("pcLog", L); paint(); }
function logClear() { const L = ls.get("pcLog", {}); delete L[key()]; ls.set("pcLog", L); paint(); }
const amb = () => +(S.st.amb || 1);
const show = () => ({ etp: true, div: true, ...ls.get("pcShow", {}) });
const cls = x => { const a = Math.abs(x); return a >= 10 ? "r" : (a < amb() || (x > 0 && x <= 2.05)) ? "g" : "a"; };
const pts = () => S.route ? S.route.P.map(p => [p[1], p[2]]) : [];
// distance off the cleared route: nearest leg the point is beside
function offRoute(p) { const P = pts(); let best = null; for (let i = 0; i < P.length - 1; i++) { const r = xa(P[i], P[i + 1], p), inside = r.at >= -2 && r.at <= r.d + 2;
    const c = { ...r, i, inside, m: inside ? Math.abs(r.x) : Math.min(dist(P[i], p), dist(P[i + 1], p)) }; if (!best || c.m < best.m) best = c; } return best; }
const checkAt = i => { const P = S.route.P; if (i <= 0 || i >= P.length - 1) return false; return S.st.every ? true : !!(P[i][3] || P[i - 1][3] && P[i + 1][3]); };
// ---- engine ----
function onFix(f) { S.fix = f; S.err = ""; if (!S.route) return paint(); const P = pts(); if (P.length < 2) return paint();
  const p = [f.la, f.lo]; S.trail.push(p); if (S.trail.length > 600) S.trail.shift();
  const o = offRoute(p); if (!o || o.m > 150) return paint(); // not near the route yet (still on the ground somewhere else)
  if (S.st.k !== key() || S.st.leg == null) { S.st = { ...S.st, k: key(), leg: o.i, due: null }; saveSt(); }
  // move along: passing the end of the leg we're on = waypoint passage
  let i = S.st.leg; for (let n = 0; n < 4 && i < P.length - 1; n++) { const r = xa(P[i], P[i + 1], p); if (r.at < r.d - 0.3 || Math.abs(r.x) > 100) break;
    const w = i + 1; if (w >= P.length - 1) { i = w; break; } i = w; if (checkAt(w) && !f.typed) S.st.due = { i: w, wp: S.route.P[w][0], at: f.t + TEN, past: f.t }; }
  if (i !== S.st.leg) { S.st.leg = Math.min(i, P.length - 2); saveSt(); }
  paint(); }
function tick() { const d = S.st.due; if (!d) return paintClock(); const now = Date.now();
  if (fms()) { if (now >= d.at && !d.ask) { d.ask = 1; saveSt(); chime(); paint(); } return paintClock(); }
  if (now >= d.at && !d.fix && S.fix) { d.fix = { la: S.fix.la, lo: S.fix.lo, t: now, acc: S.fix.acc }; saveSt(); chime(); paint(); }
  if (d.fix && now >= d.at + AUTO) { plot("A", d.fix); return; }
  paintClock(); }
function plot(kind, f) { f = f || S.fix; if (!f) return false; const o = offRoute([f.la, f.lo]), d = S.st.due;
  const early = kind === "F" ? 180000 : 60000, wp = d && (kind !== "M" && kind !== "F" || Date.now() >= d.at - early) ? d.wp : lastWp();
  logAdd({ wp, t: f.t || Date.now(), la: f.la, lo: f.lo, x: o ? +o.x.toFixed(2) : null, a: o ? Math.round(o.at) : null, kind, acc: f.acc ? Math.round(f.acc) : null });
  if (kind !== "L" && d && Date.now() >= d.at - early) { S.st.due = null; saveSt(); } paint(); return true; }
// FMS mode: the pilot taps Passed at the waypoint (or types the time); the check is due 10 min later
function nextChk() { if (!S.route) return -1; const P = S.route.P, from = S.st.k === key() && S.st.leg != null ? S.st.leg : 0; for (let i = from + 1; i < P.length - 1; i++) if (checkAt(i)) return i; return -1; }
function passed(i, t) { if (!S.route || i < 1) return; t = t || Date.now(); S.st = { ...S.st, k: key(), leg: Math.min(i, S.route.P.length - 2), due: { i, wp: S.route.P[i][0], at: t + TEN, past: t } }; if (!S.st.on) { S.st.on = 1; if (!S.tick) S.tick = setInterval(tick, 1000); wake(); } saveSt(); tick(); paint(); }
function typed(la, lo) { const f = { la, lo, t: Date.now(), typed: 1 }; S.st.ff = f; onFix(f); plot("F", f); }
function setSrc(v) { if (v === S.st.src || (v === "gps" && !S.st.src)) return; const on = isOn(); if (S.wid != null) { navigator.geolocation.clearWatch(S.wid); S.wid = null; }
  S.st.src = v; S.err = ""; S.fix = v === "fms" && S.st.ff && S.st.k === key() ? S.st.ff : null; S.trail = []; saveSt(); if (on) start(true); else paint(); }
function lastWp() { if (!S.route || S.st.leg == null) return "Manual"; return S.route.P[Math.max(0, Math.min(S.st.leg, S.route.P.length - 1))][0]; }
let AC = null; function chime() { if (S.st.chime === false) return; try { AC = AC || new (window.AudioContext || window.webkitAudioContext)(); const o = AC.createOscillator(), g = AC.createGain(); o.frequency.value = 880; g.gain.setValueAtTime(0.0001, AC.currentTime); g.gain.exponentialRampToValueAtTime(0.18, AC.currentTime + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, AC.currentTime + 0.6); o.connect(g); g.connect(AC.destination); o.start(); o.stop(AC.currentTime + 0.65); } catch (e) {} }
async function wake() { if (!isOn() || !("wakeLock" in navigator) || document.visibilityState !== "visible" || S.wake) return; try { S.wake = await navigator.wakeLock.request("screen"); S.wake.addEventListener("release", () => { S.wake = null; }); } catch (e) {} }
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") wake(); });
function start(user) { if (fms()) { S.st.on = 1; if (S.st.k !== key() || S.st.leg == null) S.st = { ...S.st, k: key(), leg: 0, due: null }; saveSt(); if (!S.tick) S.tick = setInterval(tick, 1000); if (user) { try { AC = AC || new (window.AudioContext || window.webkitAudioContext)(); AC.resume(); } catch (e) {} } wake(); return paint(); }
  if (!navigator.geolocation) { S.err = "This device has no location."; return paint(); }
  if (user) { try { AC = AC || new (window.AudioContext || window.webkitAudioContext)(); AC.resume(); } catch (e) {} }
  if (S.wid == null) S.wid = navigator.geolocation.watchPosition(p => { const c = p.coords; onFix({ la: c.latitude, lo: c.longitude, acc: c.accuracy, kt: c.speed != null && c.speed >= 0 ? c.speed * 1.943844 : null, t: p.timestamp || Date.now() }); },
    e => { S.err = e && e.code === 1 ? "Location is turned off for this site. Allow it in Settings > Privacy > Location Services > Safari Websites." : "No GPS fix"; if (e && e.code === 1) stop(); paint(); }, { enableHighAccuracy: true, maximumAge: 2000, timeout: 30000 });
  S.st.on = 1; saveSt(); if (!S.tick) S.tick = setInterval(tick, 1000); wake(); paint(); }
function stop() { if (S.wid != null) navigator.geolocation.clearWatch(S.wid); S.wid = null; S.st.on = 0; saveSt(); clearInterval(S.tick); S.tick = null; if (S.wake) { S.wake.release().catch(() => {}); S.wake = null; } paint(); }
// resume after a reload when the page already has location permission
function resume() { if (fms()) { if (S.st.ff && S.st.k === key() && !S.fix) S.fix = S.st.ff; if (S.st.on && !S.tick) start(false); return; } if (!S.st.on || S.wid != null) return; try { if (navigator.permissions && navigator.permissions.query) navigator.permissions.query({ name: "geolocation" }).then(r => { if (r.state === "granted") start(false); }).catch(() => {}); } catch (e) {} if (!S.tick && S.st.due) S.tick = setInterval(tick, 1000); }
function setRoute(r) { if (!r || !r.P || r.P.length < 2) return; const same = S.route && S.route.k === r.k && JSON.stringify(S.route.P) === JSON.stringify(r.P); S.route = r; ls.set("pcRoute", r); if (!same && S.st.k !== r.k) { S.st = { ...S.st, k: r.k, leg: null, due: null }; saveSt(); S.trail = []; } paint(); }
// ---- chart (drawn here, no map tiles, so it works with no internet) ----
function needLand() { if (S.land || S.landP) return; S.landP = fetch(S.landUrl).then(r => r.ok ? r.json() : null).then(j => { S.land = j || []; paint(); }).catch(() => { S.land = []; }); }
function chart(v) { const P = S.route.P, f = S.fix, LOG = logOf(), near = v.zoom === "me" && f;
  // longitudes kept continuous across 180
  const lon0 = P[0][2], un = lo => { let d = lo - lon0; while (d > 180) d -= 360; while (d < -180) d += 360; return lon0 + d; };
  const sel = P.filter((p, i) => p[3] || (P[i - 1] && P[i - 1][3]) || (P[i + 1] && P[i + 1][3])), use = near ? [[f.la, f.lo]] : (sel.length >= 2 ? sel : P).map(p => [p[1], p[2]]);
  // ETPs and divert airports (2026-12-29): the chart widens to hold each ETP and its two airports
  const EP = S.route.E || [], AP = S.route.A || [], AM = {}, sh = show(); AP.forEach(a => { AM[a[0]] = a; });
  if (!near && sh.etp) EP.forEach(e => { use.push([e.la, e.lo]); [e.a, e.b].forEach(id => { if (AM[id]) use.push([AM[id][1], AM[id][2]]); }); });
  let la1 = Math.min(...use.map(p => p[0])), la2 = Math.max(...use.map(p => p[0])), lo1 = Math.min(...use.map(p => un(p[1]))), lo2 = Math.max(...use.map(p => un(p[1])));
  if (near) { la1 -= 2; la2 += 2; lo1 -= 4; lo2 += 4; } const W = 760, H = v.h || 400, mid = (la1 + la2) / 2, cs = Math.cos(mid * D2R);
  const padLa = Math.max(1, (la2 - la1) * 0.12), padLo = Math.max(1.5, (lo2 - lo1) * 0.06); la1 -= padLa; la2 += padLa; lo1 -= padLo; lo2 += padLo;
  const k = Math.min(W / ((lo2 - lo1) * cs), H / (la2 - la1)), cx = (lo1 + lo2) / 2, cy = (la1 + la2) / 2;
  const X = (la, lo) => [W / 2 + (un(lo) - cx) * cs * k, H / 2 - (la - cy) * k], xy = (la, lo) => X(la, lo).map(n => n.toFixed(1)).join(",");
  let s = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Plotting chart of the cleared route and your checks"><rect width="${W}" height="${H}" fill="#fff"/>`;
  if (S.land) { s += `<g fill="#d9dcdf" stroke="#9aa1a8" stroke-width=".7">`; for (const p of S.land) { let d = "", inb = false, lp = null, sh = 0, s0 = null;
    for (let i = 0; i < p.length; i += 2) { let lo = p[i]; if (lp != null) { while (lo - lp > 180) lo -= 360; while (lo - lp < -180) lo += 360; } else { lo = un(lo); } lp = lo; if (s0 == null) s0 = lo; }
    if (Math.abs(lp - s0) > 180) continue; /* rings around the pole (Antarctica) don't close on this flat chart */ lp = null;
    for (let i = 0; i < p.length; i += 2) { let lo = p[i]; if (lp != null) { while (lo - lp > 180) lo -= 360; while (lo - lp < -180) lo += 360; } else lo = un(lo); lp = lo; const q = [W / 2 + (lo - cx) * cs * k, H / 2 - (p[i + 1] - cy) * k]; if (q[0] > -200 && q[0] < W + 200 && q[1] > -200 && q[1] < H + 200) inb = true; d += (i ? "L" : "M") + q[0].toFixed(1) + "," + q[1].toFixed(1); } if (inb) s += `<path d="${d}Z"/>`; } s += "</g>"; } else needLand();
  const span = Math.max(lo2 - lo1, (la2 - la1) / cs), st = span > 40 ? 10 : span > 14 ? 5 : span > 5 ? 1 : 0.5, mn = st <= 1 ? st : 1;
  // Classic NAT plotting chart look (Steven picked C, 2026-12-29): white, grey land, main lines (every other one bold), thin lines between,
  // minute ticks along the main lines both ways (Steven 2026-12-29 "more detailed for telling lat/long"); tap or hover reads out the position
  v._g = { W, H, cx, cy, cs, k };
  const bold = v2 => Math.abs(v2 / (st * 2) - Math.round(v2 / (st * 2))) < 1e-6, rng = (a, b2, d) => { const o = []; for (let i = Math.ceil(a / d - 1e-9); i * d <= b2 + 1e-9; i++) o.push(+(i * d).toFixed(6)); return o; };
  const sub = st >= 5 ? 1 : st >= 1 ? 1 / 6 : 1 / 12, ppd = k; // pixels per degree of latitude
  if (ppd * sub >= 6) { s += `<g stroke="#4a525a" stroke-width=".4" opacity=".45">`; rng(lo1, lo2, sub).forEach(lo => { const x = X(cy, lo)[0]; s += `<line x1="${x.toFixed(1)}" y1="0" x2="${x.toFixed(1)}" y2="${H}"/>`; }); rng(la1, la2, sub).forEach(la => { const y = X(la, cx)[1]; s += `<line x1="0" y1="${y.toFixed(1)}" x2="${W}" y2="${y.toFixed(1)}"/>`; }); s += "</g>"; }
  s += `<g stroke="#4a525a">`; rng(lo1, lo2, st).forEach(lo => { const x = X(cy, lo)[0]; s += `<line x1="${x.toFixed(1)}" y1="0" x2="${x.toFixed(1)}" y2="${H}" stroke-width="${bold(lo) ? 1.5 : .8}"/>`; });
  rng(la1, la2, st).forEach(la => { const y = X(la, cx)[1]; s += `<line x1="0" y1="${y.toFixed(1)}" x2="${W}" y2="${y.toFixed(1)}" stroke-width="${bold(la) ? 1.5 : .8}"/>`; }); s += "</g>";
  const tk = ppd / 60 >= 3 ? 1 / 60 : ppd / 30 >= 3 ? 1 / 30 : ppd / 12 >= 2.5 ? 1 / 12 : ppd / 6 >= 2.5 ? 1 / 6 : 0;
  if (tk) { const big = tk < 1 / 6 ? (tk <= 1 / 60 ? 1 / 6 : 1 / 6) : 1, isBig = v2 => Math.abs(v2 / big - Math.round(v2 / big)) < 1e-6; s += `<g stroke="#4a525a" stroke-width=".6" opacity=".8">`;
    rng(la1, la2, st).forEach(la => { const y = X(la, cx)[1]; rng(lo1, lo2, tk).forEach(lo => { const x = X(la, lo)[0], h = isBig(lo) ? 4.5 : 2.2; s += `<line x1="${x.toFixed(1)}" y1="${(y - h).toFixed(1)}" x2="${x.toFixed(1)}" y2="${(y + h).toFixed(1)}"/>`; }); });
    rng(lo1, lo2, st).forEach(lo => { const x = X(cy, lo)[0]; rng(la1, la2, tk).forEach(la => { const y = X(la, lo)[1], h = isBig(la) ? 4.5 : 2.2; s += `<line x1="${(x - h).toFixed(1)}" y1="${y.toFixed(1)}" x2="${(x + h).toFixed(1)}" y2="${y.toFixed(1)}"/>`; }); }); s += "</g>"; }
  const dm = a => { const d = Math.floor(a + 1e-9), m = Math.round((a - d) * 60); return d + "°" + (m ? String(m).padStart(2, "0") + "'" : ""); }, nl = lo => { let l = ((lo + 540) % 360) - 180; return dm(Math.abs(l)) + (l < 0 ? "W" : l > 0 ? "E" : ""); };
  s += `<g font-size="11" font-weight="600" fill="#1d2733" stroke="#fff" stroke-width="3" paint-order="stroke" font-family="-apple-system,Segoe UI,Roboto,sans-serif">`; for (let lo = Math.ceil(lo1 / st) * st; lo <= lo2; lo += st) { const x = X(cy, lo)[0]; if (x > 34) s += `<text x="${(x + 3).toFixed(1)}" y="${H - 6}">${nl(lo)}</text>`; }
  for (let la = Math.ceil(la1 / st) * st; la <= la2; la += st) { const y = X(la, cx)[1]; if (y > 14 && y < H - 20) s += `<text x="4" y="${(y - 3).toFixed(1)}">${dm(Math.abs(la))}${la < 0 ? "S" : "N"}</text>`; } s += "</g>";
  let d = ""; for (let i = 0; i < P.length - 1; i++) for (let j = 0; j <= 24; j++) { const q = gcAt([P[i][1], P[i][2]], [P[i + 1][1], P[i + 1][2]], j / 24); d += (d ? "L" : "M") + xy(q[0], q[1]); }
  s += `<path d="${d}" fill="none" stroke="#c2185b" stroke-width="2" stroke-linejoin="round"/>`;
  const inb = (x, y) => x > -30 && x < W + 30 && y > -30 && y < H + 30, lab = (x, y, t, c, dx) => { const w = String(t).length * 6.6 + 9, x0 = x + (dx || 8); return `<rect x="${x0.toFixed(1)}" y="${(y - 6).toFixed(1)}" width="${w.toFixed(1)}" height="15" rx="2" fill="#fff" stroke="${c}" stroke-width="1"/><text x="${(x0 + 4).toFixed(1)}" y="${(y + 5).toFixed(1)}" font-size="10.5" font-weight="700" fill="${c}" font-family="-apple-system,Segoe UI,Roboto,sans-serif">${esc(t)}</text>`; };
  if (sh.etp) EP.forEach(e => { const col = e.pl ? "#6b3fa0" : e.cr ? "#c62828" : "#1d2733"; [e.a, e.b].forEach(id => { const a = AM[id]; if (!a) return; let dd = ""; for (let j = 0; j <= 16; j++) { const q = gcAt([e.la, e.lo], [a[1], a[2]], j / 16); dd += (dd ? "L" : "M") + xy(q[0], q[1]); } s += `<path d="${dd}" fill="none" stroke="${col}" stroke-width="1.2" stroke-dasharray="4 4" opacity=".8"/>`; }); });
  if (sh.div) AP.forEach(a => { const [x, y] = X(a[1], a[2]); if (!inb(x, y)) return; const col = a[3] === "div" ? "#5b6b7a" : "#1d2733";
    s += `<rect x="${(x - 4.5).toFixed(1)}" y="${(y - 4.5).toFixed(1)}" width="9" height="9" rx="1.5" fill="${col}" stroke="#fff" stroke-width="1.5"/>` + lab(x, y, a[0], col); });
  // ETPs between the same two airports sit close together (all engines, one engine out, depressurized): one label for the group
  if (sh.etp) { const done = {}; EP.forEach(e => { const [x, y] = X(e.la, e.lo); if (!inb(x, y)) return; const col = e.pl ? "#6b3fa0" : e.cr ? "#c62828" : "#1d2733";
    s += `<path d="M${x.toFixed(1)},${(y - 7).toFixed(1)}l7,7l-7,7l-7,-7z" fill="#fff" stroke="${col}" stroke-width="2.2"/>`;
    const g = (e.pl ? "p" : "a") + e.a + "|" + e.b; if (done[g]) return; done[g] = 1; const same = EP.filter(o => (o.pl ? "p" : "a") + o.a + "|" + o.b === g);
    const t = same.length > 1 ? `ETP ${e.a || ""}/${e.b || ""}: ${same.map(o => o.n || o.k || "ETP").join(", ")}` : e.n || `${e.k || "ETP"} ${e.a || ""}/${e.b || ""}${e.t ? " · " + e.t + " min" : ""}`;
    s += lab(x, y + 12, t, col, -10); }); }
  // where each 10 minute check falls (about 2° of longitude past on east-west legs)
  const gs = f && f.kt > 150 ? f.kt : (S.route.tas || 470);
  for (let i = 1; i < P.length - 1; i++) { if (!checkAt(i)) continue; const a = [P[i][1], P[i][2]], b = [P[i + 1][1], P[i + 1][2]], L = dist(a, b), q = gcAt(a, b, Math.min(1, gs / 6 / (L || 1))), [x, y] = X(q[0], q[1]);
    s += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="7" fill="none" stroke="#0a7aff" stroke-width="1.2" stroke-dasharray="2 2"/>`; }
  P.forEach((p, i) => { const [x, y] = X(p[1], p[2]), oc = p[3] || checkAt(i); if (x < -20 || x > W + 20 || y < -20 || y > H + 20) return;
    s += oc ? `<path d="M${x.toFixed(1)},${(y - 7).toFixed(1)}l6,11h-12z" fill="#fff" stroke="#c2185b" stroke-width="1.8"/>` : `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.5" fill="#fff" stroke="#c2185b" stroke-width="1.6"/>`;
    s += `<text x="${(x + 8).toFixed(1)}" y="${(y - 8).toFixed(1)}" font-size="11" font-weight="700" fill="#14324f" stroke="#fff" stroke-width="3" paint-order="stroke" font-family="-apple-system,Segoe UI,Roboto,sans-serif">${esc(p[0])}</text>`; });
  if (S.trail.length > 1) s += `<polyline points="${S.trail.filter((_, i) => i % 3 === 0 || i === S.trail.length - 1).map(q => xy(q[0], q[1])).join(" ")}" fill="none" stroke="#0a7aff" stroke-width="1.5" stroke-dasharray="2 3" opacity=".75"/>`;
  LOG.forEach(l => { const [x, y] = X(l.la, l.lo), c = l.x == null ? "g" : cls(l.x), col = c === "r" ? "#c62828" : c === "a" ? "#b26a00" : l.kind === "L" ? "#6b3fa0" : "#0a7aff";
    s += l.kind === "L" ? `<rect x="${(x - 4.5).toFixed(1)}" y="${(y - 4.5).toFixed(1)}" width="9" height="9" fill="#fff" stroke="${col}" stroke-width="2"/>` : `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5" fill="#fff" stroke="${col}" stroke-width="2.4"/><text x="${(x + 7).toFixed(1)}" y="${(y + 16).toFixed(1)}" font-size="10.5" font-weight="700" fill="${col}" stroke="#fff" stroke-width="3" paint-order="stroke" font-family="-apple-system,Segoe UI,Roboto,sans-serif">${hz(l.t)}</text>`; });
  if (f) { const [x, y] = X(f.la, f.lo), q = S.trail.length > 3 ? S.trail[S.trail.length - 4] : null, a = q ? Math.atan2(y - X(q[0], q[1])[1], x - X(q[0], q[1])[0]) / D2R : -90;
    s += `<g transform="translate(${x.toFixed(1)},${y.toFixed(1)}) rotate(${a.toFixed(0)})"><path d="M-10,-9 L13,0 L-10,9 L-5,0 Z" fill="#fff" stroke="#0a7aff" stroke-width="2.2" stroke-linejoin="round"/></g>`; }
  return s + "</svg>"; }
// ---- view ----
const CSS = `.pcw{--pn:#14324f;--pm:#5d6b7a;--pl:#dfe5eb;font-size:.875rem;color:#1d2733}
.pcw .pcs{display:flex;gap:7px;align-items:center;flex-wrap:wrap;background:#fff;border:1px solid var(--pl);border-radius:10px;padding:6px 10px;font-weight:700;margin-bottom:8px;min-height:36px}
.pcw .pcs i{width:10px;height:10px;border-radius:50%;background:#9aa6b2;flex:none}.pcw .pcs i.g{background:#2f9e64}.pcw .pcs i.a{background:#d48a00}.pcw .pcs i.r{background:#c62828}
.pcw .pcs small{font-weight:500;color:var(--pm);font-size:.8rem}
.pcw .pcg{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:12px;align-items:start}@media(max-width:700px){.pcw .pcg{grid-template-columns:minmax(0,1fr)}}
.pcw .pcc{position:relative;border:1px solid var(--pl);border-radius:12px;overflow:hidden;background:#fff}.pcw .pcc svg{display:block;width:100%;height:auto}
.pcw .pcz{position:absolute;right:8px;top:8px;display:flex;background:rgba(255,255,255,.94);border:1px solid var(--pl);border-radius:999px;padding:2px}
.pcw .pcz button{all:unset;cursor:pointer;font-size:.75rem;font-weight:700;color:var(--pm);padding:5px 10px;border-radius:999px}.pcw .pcz button[aria-pressed=true]{background:var(--pn);color:#fff}
.pcw .pcly{position:absolute;left:8px;top:8px;display:flex;gap:4px;flex-wrap:wrap;max-width:calc(100% - 170px)}.pcw .pcly button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:5px;font-size:.72rem;font-weight:700;color:#5d6b7a;background:rgba(255,255,255,.94);border:1px solid var(--pl);border-radius:999px;padding:5px 10px}
.pcw .pcly button[aria-pressed=true]{color:var(--pn);border-color:#9fb0c2}.pcw .pcly button[aria-pressed=false]{text-decoration:line-through;opacity:.7}.pcw .pcly i{width:9px;height:9px;flex:none}.pcw .pcly i.e{border:2px solid #1d2733;transform:rotate(45deg);width:6px;height:6px;background:#fff}.pcw .pcly i.d{background:#1d2733;border-radius:2px}
.pcw .pcn .pcxy{display:block;font-weight:600}.pcw .pcn .pcxy.on{font:700 13px/18px ui-monospace,Menlo,monospace;color:#1d2733}.pcw .pcxh{position:absolute;width:22px;height:22px;margin:-11px 0 0 -11px;pointer-events:none;background:linear-gradient(#c2185b,#c2185b) center/1.5px 100% no-repeat,linear-gradient(#c2185b,#c2185b) center/100% 1.5px no-repeat}.pcw .pcc{touch-action:pan-y}.pcw .pcn{position:absolute;left:8px;bottom:22px;font-size:.66rem;color:var(--pm);background:rgba(255,255,255,.85);border-radius:5px;padding:1px 6px}
.pcw .pcd{display:flex;justify-content:space-between;align-items:center;gap:8px;background:#f3f7fb;border-radius:12px;padding:10px 12px;margin-bottom:8px}
.pcw .pcd b.ct{font-size:1.5rem;font-variant-numeric:tabular-nums;color:var(--pn)}.pcw .pcd.now{background:#fff4e0}.pcw .pcd.now b.ct{color:#9a5a00}
.pcw .pcd .l1{font-size:.75rem;color:var(--pm)}.pcw .pcd .l2{font-weight:700}
.pcw .pcb{all:unset;box-sizing:border-box;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;min-height:38px;padding:0 14px;border:1px solid var(--pl);background:#fff;border-radius:999px;font-size:.84rem;font-weight:700;color:var(--pn)}
.pcw .pcb.p{background:var(--pn);border-color:var(--pn);color:#fff}.pcw .pcb:focus-visible{outline:2px solid #0a7aff;outline-offset:2px}.pcw .pcb[disabled]{opacity:.45;cursor:default}
.pcw .pcr{display:flex;gap:7px;flex-wrap:wrap;align-items:center;margin:0 0 8px}
.pcw .pcl{border:1px solid var(--pl);border-radius:10px;background:#f7f9fb;padding:8px;margin:0 0 8px}
.pcw .pcsrc{display:flex;align-items:center;gap:2px;background:#eef2f6;border-radius:999px;padding:3px;margin:0 0 8px;width:fit-content;max-width:100%}.pcw .pcsrc span{font-size:.72rem;color:var(--pm);font-weight:600;padding:0 8px 0 6px}
.pcw .pcsrc button{all:unset;cursor:pointer;font-size:.78rem;font-weight:700;color:var(--pm);padding:6px 12px;border-radius:999px;transition:background .2s,color .2s}.pcw .pcsrc button[aria-pressed=true]{background:#fff;color:var(--pn);box-shadow:0 1px 3px rgba(20,50,79,.16)}
.pcw .pcfr{display:flex;align-items:center;gap:5px;margin:0 0 6px}.pcw .pcfr i{font-style:normal;color:var(--pm);font-weight:700;margin-right:6px}
.pcw .pcfr input{box-sizing:border-box;width:56px!important;flex:none;font:600 18px/1.2 ui-monospace,Menlo,monospace!important;text-align:center;border:1px solid var(--pl);border-radius:8px;padding:8px 4px;min-height:44px;background:#fff;color:#1d2733}.pcw .pcfr input.w3{width:66px!important}.pcw .pcfr input[data-f$=m]{width:72px!important}
.pcw .pcfr .pcb{margin-left:auto}.pcw .pch{all:unset;cursor:pointer;box-sizing:border-box;width:44px;min-height:44px;display:inline-flex;align-items:center;justify-content:center;border-radius:8px;background:var(--pn);color:#fff;font:700 18px/1 ui-monospace,Menlo,monospace}
.pcw .pcl input{box-sizing:border-box;width:100%;font:600 16px/1.3 ui-monospace,Menlo,monospace;border:1px solid var(--pl);border-radius:8px;padding:8px;min-height:40px;text-transform:uppercase;background:#fff;color:#1d2733}
.pcw table{border-collapse:collapse;width:100%;font-size:.78rem;font-variant-numeric:tabular-nums}.pcw th{text-align:left;color:var(--pm);font-weight:700;border-bottom:1px solid var(--pl);padding:4px 4px;background:none}.pcw td{border-bottom:1px solid #eef2f6;padding:5px 4px;vertical-align:top}
.pcw td.g{color:#1d7a4a;font-weight:700}.pcw td.a{color:#9a5a00;font-weight:700}.pcw td.r{color:#c62828;font-weight:700}.pcw td small{color:var(--pm);font-weight:500}
.pcw .pcm{font-size:.76rem;color:var(--pm);margin:6px 0 0}.pcw .pcm b{color:#1d2733}
.pcw .pco{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:.78rem;color:var(--pm);margin-top:8px}.pcw .pco select{font:inherit;font-size:16px;border:1px solid var(--pl);border-radius:8px;padding:3px 6px;background:#fff;color:#1d2733}
.pcw .pco label{display:inline-flex;gap:6px;align-items:center;margin:0;font-weight:600;color:var(--pm);font-size:.78rem}.pcw .pco input[type=checkbox]{width:18px!important;height:18px!important;min-height:0!important;margin:0;accent-color:#14324f}
#pcban{position:fixed;left:10px;right:10px;margin:0 auto;width:fit-content;top:calc(env(safe-area-inset-top,0px) + 10px);transform:translateY(-160%);z-index:9998;display:flex;gap:10px;align-items:center;background:#fff4e0;border:1px solid #f1d29b;border-radius:14px;padding:8px 10px 8px 14px;box-shadow:0 6px 24px rgba(20,50,79,.22);font:600 .9rem/1.3 -apple-system,Segoe UI,Roboto,sans-serif;color:#1d2733;transition:transform .35s cubic-bezier(.2,.8,.2,1);max-width:560px}
#pcban.on{transform:none}#pcban>span{flex:1;min-width:0}#pcban button{all:unset;cursor:pointer;background:#14324f;color:#fff;border-radius:999px;padding:8px 14px;font-weight:700;font-size:.84rem}#pcban button.x{background:none;color:#5d6b7a;padding:8px 6px}
@media print{body.pcprint>*:not(#pcprint){display:none!important}#pcprint{display:block!important;font:12px -apple-system,Segoe UI,Roboto,sans-serif}#pcprint table{border-collapse:collapse;width:100%}#pcprint td,#pcprint th{border:1px solid #bbb;padding:4px;text-align:left}}
@media(prefers-reduced-motion:reduce){#pcban{transition:none}}`;
function css() { if (document.getElementById("pccss")) return; const s = document.createElement("style"); s.id = "pccss"; s.textContent = CSS; document.head.appendChild(s); }
function banner() { let b = document.getElementById("pcban"); const d = S.st.due, show = !!(d && (d.fix || (fms() && d.ask)));
  if (!b) { if (!show) return; b = document.createElement("div"); b.id = "pcban"; b.setAttribute("role", "alert"); document.body.appendChild(b);
    b.addEventListener("click", e => { const t = e.target.closest("button"); if (!t) return; if (t.dataset.a === "plot") plot("M"); else if (t.dataset.a === "fms") focusFms(); else { b.classList.remove("on"); b._hid = S.st.due && S.st.due.at; } }); }
  if (show && b._hid !== d.at && fms()) { b.innerHTML = `<span>10-min check due · after ${esc(d.wp)}<br><small style="font-weight:500;color:#5d6b7a">Type the FMS present position</small></span><button type="button" data-a="fms">Enter</button><button type="button" class="x" aria-label="Hide">✕</button>`; requestAnimationFrame(() => b.classList.add("on")); }
  else if (show && b._hid !== d.at) { b.innerHTML = `<span>10-min check due · after ${esc(d.wp)}<br><small style="font-weight:500;color:#5d6b7a">Logs itself at ${hz(d.at + AUTO)} if you don't tap</small></span><button type="button" data-a="plot">Plot</button><button type="button" class="x" aria-label="Hide">✕</button>`; requestAnimationFrame(() => b.classList.add("on")); }
  else if (!show) b.classList.remove("on"); }
function statusHtml() { const f = S.fix;
  if (!S.route) return `<i></i>No route yet<small>Open Position checks in Airport Eval with your trip entered once, on the ground.</small>`;
  if (fms() && !f) return `<i></i>No FMS position yet<small>Tap Passed at each ocean waypoint, then type the FMS position when the check is due.</small>`;
  if (!fms() && S.wid == null) return `<i></i>Checks are off<small>Tap Start checks. Uses this device's GPS.</small>`;
  if (!fms() && !f) return `<i class="${S.err ? "a" : ""}"></i>${esc(S.err || "Waiting for GPS…")}<small>Wi-Fi-only iPad?</small><button type="button" class="pcb" data-a="tofms" style="min-height:30px;padding:0 10px;font-size:.78rem">Type FMS position instead</button>`;
  const o = offRoute([f.la, f.lo]), age = (Date.now() - f.t) / 1000, old = f.typed ? `<small>· FMS ${hz(f.t)}${age > 60 ? `, ${Math.round(age / 60)} min ago` : ""}</small>` : age > 60 ? `<small>last fix ${Math.round(age / 60)} min ago</small>` : "";
  if (!o || o.m > 150) return `<i></i>Not on the route yet<small>${o ? Math.round(o.m).toLocaleString("en-US") + " NM away" : ""}</small>${old}`;
  const c = cls(o.x), P = S.route.P, nx = S.st.leg != null ? P[Math.min(P.length - 1, S.st.leg + 1)] : null, gs = f.kt > 100 ? f.kt : null, nd = nx ? dist([f.la, f.lo], [nx[1], nx[2]]) : 0;
  return `<i class="${c}"></i>${offTxt(o.x)} of cleared track${c === "g" && o.x > amb() ? " · SLOP?" : ""}${c === "r" ? " · 10 NM+ (GNE)" : ""}${nx ? `<small>· next ${esc(nx[0])} ${Math.round(nd)} NM${gs ? ` · ${hz(f.t + nd / gs * 3600000)}` : ""}</small>` : ""}${f.acc > 100 ? `<small>· GPS ±${Math.round(f.acc)} m</small>` : ""}${old}`; }
function dueHtml() { const d = S.st.due, now = Date.now();
  if (d) { const r = Math.max(0, Math.round((d.at - now) / 1000)); return d.fix || r === 0 ? `<div class="pcd now"><div><div class="l1">Check due now</div><div class="l2">10 min after ${esc(d.wp)}</div></div>${fms() ? `<b class="ct" style="font-size:1.05rem">Type FMS</b>` : `<b class="ct">Plot</b>`}</div>` : `<div class="pcd"><div><div class="l1">Next check · ${hz(d.at)}</div><div class="l2">10 min after ${esc(d.wp)}</div></div><b class="ct" data-pcct>${Math.floor(r / 60)}:${z2(r % 60)}</b></div>`; }
  if (fms() && S.route) { const i = nextChk(); if (i > 0) return `<div class="pcd"><div><div class="l1">Next check</div><div class="l2">10 min after ${esc(S.route.P[i][0])}</div></div><b class="ct" style="font-size:.9rem">Tap Passed<br>at ${esc(S.route.P[i][0])}</b></div>`; }
  if (S.route && S.fix && S.st.leg != null && !fms()) { const P = S.route.P; for (let i = S.st.leg + 1; i < P.length - 1; i++) if (checkAt(i)) { const gs = S.fix.kt > 100 ? S.fix.kt : S.route.tas || 470, r = Math.round(dist([S.fix.la, S.fix.lo], [P[i][1], P[i][2]]) / gs * 3600 + 600);
      return `<div class="pcd"><div><div class="l1">Next check · about ${hz(now + r * 1000)}</div><div class="l2">10 min after ${esc(P[i][0])}</div></div><b class="ct">${r > 5940 ? Math.round(r / 3600 * 10) / 10 + " h" : Math.floor(r / 60) + ":" + z2(r % 60)}</b></div>`; } }
  const n = S.route ? S.route.P.filter((p, i) => checkAt(i)).length : 0;
  return `<div class="pcd"><div><div class="l1">Checks</div><div class="l2">${n ? `${n} waypoint${n === 1 ? "" : "s"} get a 10 min check` : S.st.every ? "No waypoints between the airports" : "No ocean waypoints on this route"}</div></div><b class="ct">${n || "–"}</b></div>`; }
function logHtml() { const L = logOf(); if (!L.length) return `<p class="pcm">No checks yet. Each one is saved on this device with the trip.</p>`;
  return `<table><thead><tr><th>After</th><th>Time</th><th>Position</th><th>Off track</th></tr></thead><tbody>${L.map((l, i) => { const c = l.x == null ? "" : cls(l.x);
    return `<tr><td>${esc(l.wp)}${l.kind === "L" ? " <small>LRNS 2</small>" : l.kind === "F" ? " <small>FMS</small>" : l.kind === "A" ? " <small>auto</small>" : ""}</td><td>${hz(l.t)}</td><td>${pos(l.la, l.lo)}</td><td class="${c}">${l.x == null ? "–" : offTxt(l.x)}${c === "r" ? " · GNE" : ""}</td></tr>`; }).join("")}</tbody></table>`; }
function logText() { const r = S.route, L = logOf(); return `Position checks ${r ? r.dep + "-" + r.dest : ""} (${L.some(l => l.kind !== "F" && l.kind !== "L") ? "iPad GPS cross-check, not an approved LRNS" : "typed from the FMS"})\n` + L.map(l => `${hz(l.t)}  after ${l.wp}${l.kind === "L" ? " (LRNS 2)" : l.kind === "F" ? " (FMS)" : l.kind === "A" ? " (auto)" : ""}  ${pos(l.la, l.lo)}  ${l.x == null ? "" : offTxt(l.x) + (Math.abs(l.x) >= 10 ? " GNE" : "")}`).join("\n"); }
function render(el) { const v = el._pcv; if (!el.isConnected) { S.views.delete(el); return; }
  if (!S.route) { el.innerHTML = `<div class="pcs">${statusHtml()}</div>`; return; }
  const on = isOn(), f = S.fix, F = fms(), nc = F ? (S.st.due && !S.st.due.ask && Date.now() < S.st.due.at ? -1 : nextChk()) : -1;
  el.innerHTML = `<div class="pcs" data-pcs>${statusHtml()}</div><div class="pcg"><div><div class="pcc">${chart(v)}<div class="pcz" role="group" aria-label="Chart view"><button type="button" data-z="route" aria-pressed="${v.zoom !== "me"}">Route</button><button type="button" data-z="me" aria-pressed="${v.zoom === "me"}"${f ? "" : " disabled"}>Near me</button></div>${(S.route.E || []).length || (S.route.A || []).length ? `<div class="pcly" role="group" aria-label="Show on the chart">${(S.route.E || []).length ? `<button type="button" data-ly="etp" aria-pressed="${show().etp}"><i class="e"></i>ETPs</button>` : ""}${(S.route.A || []).length ? `<button type="button" data-ly="div" aria-pressed="${show().div}"><i class="d"></i>Divert airports</button>` : ""}</div>` : ""}<i class="pcxh" hidden></i><div class="pcn"><span class="pcxy" aria-live="off">Tap the chart for lat/long</span><span>Not for navigation · cross-check only</span></div></div></div>
<div><div class="pcsrc" role="group" aria-label="Position from"><span>Position from</span><button type="button" data-src="gps" aria-pressed="${!F}">iPad GPS</button><button type="button" data-src="fms" aria-pressed="${F}">FMS (type in)</button></div><div data-pcdue>${dueHtml()}</div>
${F ? `<div class="pcr">${nc > 0 ? `<button type="button" class="pcb p" data-a="pass" data-i="${nc}">Passed ${esc(S.route.P[nc][0])}</button><button type="button" class="pcb" data-a="pase">Passed earlier…</button>` : ""}<button type="button" class="pcb" data-a="go">${on ? "Stop checks" : "Start checks"}</button><button type="button" class="pcb" data-a="lr">Add LRNS 2 position</button></div>
<div class="pcl" data-pebox${v.pe && nc > 0 ? "" : " hidden"}><div class="pcm" style="margin:0 0 4px">Time you passed ${nc > 0 ? esc(S.route.P[nc][0]) : ""} (UTC)</div><div class="pcr" style="margin:0"><input data-pein inputmode="numeric" maxlength="4" placeholder="HHMM" autocomplete="off" style="width:96px;flex:none">Z<button type="button" class="pcb p" data-a="peok">Set</button></div><div class="pcm" data-pemsg></div></div>
<div class="pcl pcf" data-fbox><div class="pcm" style="margin:0 0 6px"><b>FMS present position</b>${S.st.due && S.st.due.ask ? ` · check due after ${esc(S.st.due.wp)}` : ""}</div>
<div class="pcfr"><button type="button" class="pch" data-h="ns">${v.ns || hemi().ns}</button><input data-f="lad" inputmode="numeric" maxlength="2" placeholder="51" aria-label="Latitude degrees" autocomplete="off"><i>°</i><input data-f="lam" inputmode="decimal" maxlength="4" placeholder="04.2" aria-label="Latitude minutes" autocomplete="off"><i>'</i></div>
<div class="pcfr"><button type="button" class="pch" data-h="ew">${v.ew || hemi().ew}</button><input data-f="lod" inputmode="numeric" maxlength="3" placeholder="038" aria-label="Longitude degrees" autocomplete="off" class="w3"><i>°</i><input data-f="lom" inputmode="decimal" maxlength="4" placeholder="04.9" aria-label="Longitude minutes" autocomplete="off"><i>'</i><button type="button" class="pcb p" data-a="fok">Plot</button></div>
<div class="pcm" data-fmsg>Tap N/S or E/W to switch. You can also paste N5104.2 W03804.9 into the first box.</div></div>` : `<div class="pcr"><button type="button" class="pcb${on ? "" : " p"}" data-a="go">${on ? "Stop checks" : "Start checks"}</button><button type="button" class="pcb${on ? " p" : ""}" data-a="plot"${f ? "" : " disabled"}>Plot now</button><button type="button" class="pcb" data-a="lr">Add LRNS 2 position</button></div>`}
<div class="pcl" data-lrbox${v.lr ? "" : " hidden"}><div style="font-size:.75rem;color:#5d6b7a;margin-bottom:4px">Non-steering LRNS position (type or paste)</div><div class="pcr" style="margin:0"><input data-lrin placeholder="N5104.2 W03804.9" autocomplete="off" spellcheck="false" style="flex:1;min-width:0" value="${esc(v.lrv || "")}"><button type="button" class="pcb p" data-a="lrok">Plot it</button></div><div class="pcm" data-lrmsg>Reads N5104.2 W03804.9, 5104.2N03804.9W, 51 04.2N 038 04.9W, 51.07 -38.08 and ARINC 5150N.</div></div>
<div data-pclog>${logHtml()}</div><div class="pcr" style="margin-top:8px"><button type="button" class="pcb" data-a="copy"${logOf().length ? "" : " disabled"}>Copy log</button><button type="button" class="pcb" data-a="print"${logOf().length ? "" : " disabled"}>Print / PDF</button>${logOf().length ? `<button type="button" class="pcb" data-a="clr">Clear</button>` : ""}</div>
<div class="pco"><label>Amber from <select data-o="amb">${[0.5, 1, 2, 5].map(n => `<option value="${n}"${amb() === n ? " selected" : ""}>${n} NM</option>`).join("")}</select></label><label><input type="checkbox" data-o="every"${S.st.every ? " checked" : ""}> Check after every waypoint</label><label><input type="checkbox" data-o="chime"${S.st.chime === false ? "" : " checked"}> Chime</label></div>
<p class="pcm">Green under ${amb()} NM, or up to 2 NM right (could be SLOP) · amber to 10 NM · red 10 NM or more (NAT gross navigation error). ${F ? `Positions you type are measured against the cleared route; the timer runs from when you tap Passed. Works on a Wi-Fi-only iPad, with no internet.` : `<b>The iPad fix is a cross-check, not an approved LRNS.</b> Safari stops location when the screen locks or you switch apps, so the screen stays on while checks run. Wi-Fi-only iPads have no GPS: switch to FMS (type in).`}</p></div></div>`;
  wire(el); }
function wire(el) { const v = el._pcv;
  el.querySelectorAll("[data-z]").forEach(b => b.addEventListener("click", () => { v.zoom = b.dataset.z; render(el); }));
  { const c = el.querySelector(".pcc"), xy = c && c.querySelector(".pcxy"), xh = c && c.querySelector(".pcxh"), g = () => el._pcv && el._pcv._g;
    const dd = (a, h, n) => { const A = Math.abs(a), d = Math.floor(A), m = (A - d) * 60, mm = Math.round(m * 10) / 10 >= 60 ? [d + 1, 0] : [d, m]; return h[a < 0 ? 1 : 0] + String(mm[0]).padStart(n, "0") + "°" + mm[1].toFixed(1).padStart(4, "0") + "'"; };
    const at = e => { const G = g(), sv = c.querySelector("svg"); if (!G || !sv || e.target.closest("button")) return; const r = sv.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * G.W, py = (e.clientY - r.top) / r.height * G.H; if (px < 0 || py < 0 || px > G.W || py > G.H) return;
      const la = G.cy - (py - G.H / 2) / G.k, lo = ((G.cx + (px - G.W / 2) / (G.cs * G.k)) + 540) % 360 - 180; xy.textContent = dd(la, "NS", 2) + " " + dd(lo, "EW", 3); xy.classList.add("on"); xh.hidden = false; xh.style.left = (e.clientX - r.left) + "px"; xh.style.top = (e.clientY - r.top) + "px"; };
    if (c && xy) { c.addEventListener("pointerdown", at); c.addEventListener("pointermove", e => { if (e.pointerType === "mouse" || e.buttons) at(e); }); } }
  el.querySelectorAll("[data-ly]").forEach(b => b.addEventListener("click", () => { const o = show(); o[b.dataset.ly] = !o[b.dataset.ly]; ls.set("pcShow", o); paint(); }));
  el.querySelectorAll("[data-a]").forEach(b => b.addEventListener("click", () => { const a = b.dataset.a;
    if (a === "go") { S.wid != null ? stop() : start(true); }
    else if (a === "plot") plot("M");
    else if (a === "tofms") setSrc("fms");
    else if (a === "pass") passed(+b.dataset.i);
    else if (a === "pase") { v.pe = !v.pe; render(el); if (v.pe) { const i = el.querySelector("[data-pein]"); if (i) i.focus(); } }
    else if (a === "peok") { const i = el.querySelector("[data-pein]"), m = /^(\d{2})(\d{2})$/.exec((i && i.value || "").trim()), n = nextChk(); if (!m || +m[1] > 23 || +m[2] > 59 || n < 1) { const g = el.querySelector("[data-pemsg]"); if (g) g.innerHTML = `<b style="color:#c62828">Type the time as HHMM, like 1432.</b>`; return; }
      const d = new Date(), t0 = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), +m[1], +m[2]), t = t0 > Date.now() + 120000 ? t0 - 86400000 : t0; v.pe = false; if (document.activeElement) document.activeElement.blur(); passed(n, t); }
    else if (a === "fok") fmsOk(el);
    else if (a === "lr") { v.lr = !v.lr; render(el); if (v.lr) { const i = el.querySelector("[data-lrin]"); if (i) i.focus(); } }
    else if (a === "lrok") { const i = el.querySelector("[data-lrin]"), p = readPos(i && i.value); if (!p || Math.abs(p[0]) > 90 || Math.abs(p[1]) > 180) { const m = el.querySelector("[data-lrmsg]"); if (m) m.innerHTML = `<b style="color:#c62828">Couldn't read that position.</b> Try N5104.2 W03804.9.`; return; } v.lr = false; v.lrv = ""; if (document.activeElement) document.activeElement.blur(); plot("L", { la: p[0], lo: p[1], t: Date.now() }); render(el); }
    else if (a === "copy") { const t = logText(); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => { b.textContent = "Copied"; setTimeout(() => { b.textContent = "Copy log"; }, 1500); }).catch(() => { b.textContent = "Couldn't copy"; }); }
    else if (a === "print") printLog();
    else if (a === "clr") { if (b.dataset.sure) logClear(); else { b.dataset.sure = 1; b.textContent = "Tap again to clear"; } } }));
  el.querySelectorAll("[data-src]").forEach(b => b.addEventListener("click", () => setSrc(b.dataset.src)));
  el.querySelectorAll("[data-h]").forEach(b => b.addEventListener("click", () => { const h = b.dataset.h, c = b.textContent; v[h] = h === "ns" ? (c === "N" ? "S" : "N") : (c === "E" ? "W" : "E"); b.textContent = v[h]; }));
  const fi = [...el.querySelectorAll("[data-f]")], full = { lad: /^\d{2}$/, lam: /^\d{2}\.\d$/, lod: /^\d{3}$/, lom: /^\d{2}\.\d$/ };
  fi.forEach((i, n) => { i.value = (v.fv || {})[i.dataset.f] || "";
    i.addEventListener("input", () => { i.value = i.value.replace(i.dataset.f.endsWith("m") ? /[^\d.]/g : /\D/g, ""); (v.fv = v.fv || {})[i.dataset.f] = i.value; if (full[i.dataset.f].test(i.value)) { const nx = fi[n + 1] || el.querySelector('[data-a="fok"]'); if (nx) nx.focus(); } });
    i.addEventListener("keydown", e => { if (e.key === "Enter") fmsOk(el); else if (e.key === "Backspace" && !i.value && n) { e.preventDefault(); fi[n - 1].focus(); } });
    if (!n) i.addEventListener("paste", e => { const t = (e.clipboardData || window.clipboardData).getData("text"), p = readPos(t); if (!p) return; e.preventDefault(); fillFms(el, p); }); });
  const lin = el.querySelector("[data-lrin]"); if (lin) { lin.addEventListener("input", () => { v.lrv = lin.value; }); lin.addEventListener("keydown", e => { if (e.key === "Enter") { const k = el.querySelector('[data-a="lrok"]'); if (k) k.click(); } }); }
  el.querySelectorAll("[data-o]").forEach(i => i.addEventListener("change", () => { const o = i.dataset.o; if (o === "amb") S.st.amb = +i.value; else if (o === "every") S.st.every = i.checked; else S.st.chime = i.checked; saveSt(); paint(); })); }
// hemisphere default: where the next check point is (N/W on the North Atlantic)
function hemi() { const P = S.route ? S.route.P : [], i = Math.max(0, nextChk()), p = P[i] || P[0] || [0, 1, -1]; return { ns: p[1] < 0 ? "S" : "N", ew: p[2] > 0 ? "E" : "W" }; }
function fillFms(el, p) { const v = el._pcv, a = Math.abs(p[0]), o = Math.abs(p[1]), dm = x => { let d = Math.floor(x), m = Math.round((x - d) * 600) / 10; if (m >= 60) { d++; m = 0; } return [d, m.toFixed(1).padStart(4, "0")]; }, A = dm(a), O = dm(o);
  v.ns = p[0] < 0 ? "S" : "N"; v.ew = p[1] < 0 ? "W" : "E"; v.fv = { lad: String(A[0]).padStart(2, "0"), lam: A[1], lod: String(O[0]).padStart(3, "0"), lom: O[1] }; render(el); const k = el.querySelector('[data-a="fok"]'); if (k) k.focus(); }
function fmsOk(el) { const v = el._pcv, g = k => ((v.fv || {})[k] || "").trim(), m = el.querySelector("[data-fmsg]"), bad = t => { if (m) m.innerHTML = `<b style="color:#c62828">${t}</b>`; };
  const lad = g("lad"), lam = g("lam") || "0", lod = g("lod"), lom = g("lom") || "0";
  if (!/^\d{1,2}$/.test(lad) || !/^\d{1,3}$/.test(lod)) return bad("Type the degrees for both latitude and longitude.");
  if (!/^\d{1,2}(\.\d+)?$/.test(lam) || !/^\d{1,2}(\.\d+)?$/.test(lom) || +lam >= 60 || +lom >= 60) return bad("Minutes go from 00.0 to 59.9.");
  const la = (+lad + +lam / 60) * ((v.ns || hemi().ns) === "S" ? -1 : 1), lo = (+lod + +lom / 60) * ((v.ew || hemi().ew) === "W" ? -1 : 1);
  if (Math.abs(la) > 90 || Math.abs(lo) > 180) return bad("That position is off the globe. Check the degrees.");
  v.fv = {}; if (document.activeElement) document.activeElement.blur(); typed(la, lo); }
function focusFms() { const el = [...S.views].find(e => e.isConnected); if (!el) return; if (!fms()) setSrc("fms"); requestAnimationFrame(() => { const b = el.querySelector("[data-fbox]"), i = el.querySelector('[data-f="lad"]'); if (b) b.scrollIntoView({ behavior: "smooth", block: "center" }); if (i) setTimeout(() => i.focus(), 300); }); }
function printLog() { const r = S.route, w = document.createElement("div"); w.id = "pcprint"; w.style.display = "none";
  w.innerHTML = `<h2>Position checks ${r ? esc(r.dep + " – " + r.dest) : ""}</h2><p>10 minutes after each oceanic waypoint. ${logOf().some(l => l.kind !== "F" && l.kind !== "L") ? "iPad GPS cross-check, not an approved LRNS." : "Positions typed from the FMS."} Not for navigation.</p><table><tr><th>After</th><th>Time</th><th>Position</th><th>Off cleared track</th></tr>${logOf().map(l => `<tr><td>${esc(l.wp)}${l.kind === "L" ? " (LRNS 2)" : l.kind === "F" ? " (FMS)" : l.kind === "A" ? " (auto)" : ""}</td><td>${hz(l.t)}</td><td>${pos(l.la, l.lo)}</td><td>${l.x == null ? "" : offTxt(l.x) + (Math.abs(l.x) >= 10 ? " · GNE" : "")}</td></tr>`).join("")}</table><div style="margin-top:12px">${S.route ? chart({ zoom: "route", h: 420 }) : ""}</div>`;
  document.body.appendChild(w); document.body.classList.add("pcprint"); const done = () => { document.body.classList.remove("pcprint"); w.remove(); window.removeEventListener("afterprint", done); }; window.addEventListener("afterprint", done); setTimeout(() => { try { window.print(); } catch (e) {} setTimeout(done, 1500); }, 50); }
let raf = 0; function paint() { if (raf) return; raf = requestAnimationFrame(() => { raf = 0; S.views.forEach(el => { const a = document.activeElement; if (el.contains(a) && a.matches("input,select")) { const s = el.querySelector("[data-pcs]"), d = el.querySelector("[data-pcdue]"), g = el.querySelector("[data-pclog]"); if (s) s.innerHTML = statusHtml(); if (d) d.innerHTML = dueHtml(); if (g) g.innerHTML = logHtml(); } else render(el); }); banner(); }); }
function paintClock() { S.views.forEach(el => { const d = el.querySelector("[data-pcdue]"); if (d) d.innerHTML = dueHtml(); }); banner(); }
function mount(el, o) { if (!el) return; css(); o = o || {}; if (o.landUrl) S.landUrl = o.landUrl; el.classList.add("pcw"); el._pcv = el._pcv || { zoom: "route" }; S.views.add(el); render(el); resume(); }
window.PCW = { mount, setRoute, start, stop, plot, parse: readPos, xa, route: () => S.route, state: () => ({ ...S.st, fix: S.fix, on: isOn() }), setSrc, passed, typed, _fix: onFix, _tick: tick };
css(); resume(); if (S.st.due) banner();
})();
