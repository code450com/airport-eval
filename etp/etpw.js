// ETP waypoint reader shared by Airport Eval (ETP tab, Tools) and the offline page etp/index.html.
// Reads the ARINCDirect "Critical Fuel Summaries" (PNR, 1E INOP, DEPRESS, MEDICAL) into positions + return/continue airports,
// and names them for the FMS. Parser is Steven's Coord Converter (2026-12-16). Settings live in localStorage "cc_*" (same keys as his page).
(function () {
const pad = (n, w) => String(n).padStart(w, '0');
function fmtMin(m) { const [i, d] = m.split('.'); return pad(parseInt(i, 10), 2) + (d !== undefined ? '.' + d : ''); }
const TYPES = [
  { re: /\bPNR\b/, code: 'PNR', label: 'PNR', color: '#f2a516' },
  { re: /\b(1E|1\s*ENG|ONE\s*ENG|ENG\s*INOP|ENGINE)/, code: '1E', label: '1E INOP', color: '#ff8a5c' },
  { re: /(DEPRESS|DECOMP)/, code: 'DP', label: 'DEPRESS', color: '#6cc4ff' },
  { re: /MEDICAL/, code: 'MED', label: 'MEDICAL', color: '#5fd38d' },
];
// characters Live Text may confuse with digits
const DIGIT_FIX = { O:'0', o:'0', Q:'0', D:'0', I:'1', l:'1', '|':'1', i:'1', S:'5', s:'5', B:'8', Z:'2' };
const D = '[0-9OoQDIl|iSsBZ]';
const LL_RE = new RegExp('([NS])\\s*(' + D + '{1,2})\\s+(' + D + '{1,2}\\s*[.,]\\s*' + D + ')\\s*[\\/|Il1]?\\s*([EW])\\s*(' + D + '{1,3})\\s+(' + D + '{1,2}\\s*[.,]\\s*' + D + ')');

function fixDigits(s, notes) {
  let out = '';
  for (const ch of s.replace(/\s+/g, '').replace(',', '.')) {
    if (DIGIT_FIX[ch]) { notes.add('"' + ch + '" read as "' + DIGIT_FIX[ch] + '"'); out += DIGIT_FIX[ch]; } else out += ch;
  }
  return out;
}

function typeOf(header) {
  const h = header.toUpperCase();
  for (const t of TYPES) if (t.re.test(h)) return t;
  const w = (h.match(/[A-Z0-9]+/) || ['ETP'])[0].slice(0, 4);
  return { code: w, label: h.trim().slice(0, 24) || 'ETP', color: '#b9a3ff' };
}

function parsePackage(text) {
  const lines = text.replace(/\r/g, '').split('\n');
  const out = [];
  let header = '';
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const L = raw.toUpperCase().trim();
    if (!L) continue;
    const isField = /^(LAT|TIME|DIST|FUEL|FL\/|FL |TAS|MAG|ISA|HOLD|TOTAL|CRITICAL)/.test(L);
    if (!isField && !LL_RE.test(raw)) { header = L; continue; }
    if (!/LAT/.test(L) && !LL_RE.test(raw)) continue;
    const m = raw.match(LL_RE);
    if (!m) { if (/^LAT/.test(L)) out.push({ header, src: raw.trim(), errors: ['Could not read a position on this line.'], warns: [] }); continue; }
    const notes = new Set();
    const lh = m[1].toUpperCase(), oh = m[4].toUpperCase();
    const ld = fixDigits(m[2], notes), lm = fixDigits(m[3], notes), od = fixDigits(m[5], notes), om = fixDigits(m[6], notes);
    const errors = [], warns = [];
    const LD = +ld, LM = parseFloat(lm), OD = +od, OM = parseFloat(om);
    if (isNaN(LD) || isNaN(LM) || isNaN(OD) || isNaN(OM)) errors.push('Position has unreadable characters.');
    if (LM >= 60 || OM >= 60) errors.push('Minutes of 60 or more: check the source line.');
    if (LD > 90 || (LD === 90 && LM > 0)) errors.push('Latitude over 90°.');
    if (OD > 180 || (OD === 180 && OM > 0)) errors.push('Longitude over 180°.');
    if (notes.size) warns.push('Possible misread fixed: ' + [...notes].join(', ') + '. Check against the package.');
    // airports after the coordinates: first = return, second = continue
    const tail = raw.slice(raw.indexOf(m[0]) + m[0].length).toUpperCase();
    const grab = (s) => (s.match(/\b[A-Z][A-Z0-9]{3}\b/g) || []).filter((a) => /^[A-Z]{4}$/.test(a.replace(/0/g, 'O'))).map((a) => a.replace(/0/g, 'O'));
    let apts = grab(tail);
    // Live Text sometimes puts the airport columns on the next line
    if (!apts.length && lines[i + 1] && /^\s*[A-Z0-9]{4}(\s+[A-Z0-9]{4})?\s*$/i.test(lines[i + 1])) {
      apts = grab(lines[i + 1].toUpperCase());
      if (apts.length) warns.push('Airports were on the next line. Confirm which is continue and which is return.');
    }
    const ret = apts[0] || '', cont = apts[1] || '';
    const type = typeOf(header);
    if (!ret) errors.push('No airport found on the LAT/LONG line.');
    if (!cont && type.code !== 'PNR') warns.push('Only one airport found. Expected a continue and a return airport.');
    // time and distance within this section
    let tte = '', dist = '';
    for (let j = i + 1; j < Math.min(lines.length, i + 8); j++) {
      const U = lines[j].toUpperCase();
      if (LL_RE.test(lines[j])) break;
      let t = U.match(/TIME\s+TO\s+ETP\s+DIVRSN\s+PT\s+([0-9OIlS.]+)/); if (t) tte = t[1];
      let d = U.match(/DIST\s+TO\s+ETP\s+DIVRSN\s+PT\s+([0-9OIlS]+)(\S*)/); if (d) dist = d[2] ? d[1] + d[2] : String(parseInt(d[1].replace(/[OI lS]/g, (c) => DIGIT_FIX[c] || c), 10));
    }
    // screenshots: OCR can add a digit or a stray mark (086.15, 020°715). Keep only well-formed values and say so.
    if (tte && !/^\d{2}\.[0-5]\d$/.test(tte)) { warns.push('Time to the ETP read as "' + tte + '". Check it against the package.'); tte = ''; }
    if (dist && (!/^\d{3,5}$/.test(dist) || +dist < 50)) { warns.push('Distance to the ETP read as "' + dist + '". Check it against the package.'); dist = ''; }
    out.push({
      header, type, ret, cont, src: raw.trim(), errors, warns, tte, dist,
      ll: lh + ld + ' ' + lm + '/' + oh + od + ' ' + om,
      loc: pad(LD, 2) + fmtMin(lm) + lh + '/' + pad(OD, 3) + fmtMin(om) + oh,
      lat: (LD + LM / 60) * (lh === 'S' ? -1 : 1), lon: (OD + OM / 60) * (oh === 'W' ? -1 : 1),
    });
  }
  checkTimes(out);
  return out;
}

// Time against distance (2027-01-01): every point in one package is the same airplane on the same route, so distance / time
// (average ground speed) should agree between points and look like a jet. A misread that still looks well-formed
// (06.15 read as 08.15) shows up here. A doubtful value is left blank, with the likely right one named for the pilot to check.
const hrsOf = (t) => { const m = /^(\d{2})\.(\d{2})$/.exec(t || ''); return m ? +m[1] + m[2] / 60 : 0; };
const LOOKS = { 0: '869', 1: '74', 2: '73', 3: '859', 4: '91', 5: '638', 6: '850', 7: '12', 8: '63095', 9: '840' };
const swaps = (s) => { const o = []; [...s].forEach((c, i) => (LOOKS[c] || '').split('').forEach((d) => o.push(s.slice(0, i) + d + s.slice(i + 1)))); return o; };
const med = (a) => { const b = [...a].sort((x, y) => x - y), n = b.length; return n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2; };
const nm = (n) => Number(n).toLocaleString('en-US');
function checkTimes(out) {
  const P = out.filter((w) => !w.errors.length && w.tte && w.dist && hrsOf(w.tte) > 0);
  P.forEach((w) => { w.gs = +w.dist / hrsOf(w.tte); });
  // yardstick: the points that agree with the middle one (at least two, and at least half of them)
  const m = P.length ? med(P.map((w) => w.gs)) : 0, agree = P.filter((w) => Math.abs(w.gs / m - 1) < 0.1);
  const useRef = agree.length >= 2 && agree.length * 2 >= P.length;
  P.forEach((w) => {
    const oth = useRef ? agree.filter((o) => o !== w).map((o) => o.gs) : [], ref = oth.length ? med(oth) : null;
    if (!(w.gs < 280 || w.gs > 620 || (ref && Math.abs(w.gs / ref - 1) > 0.15))) return;
    const want = ref || 450, fits = (d, t) => { const h = hrsOf(t); return h > 0 && Math.abs(d / h / want - 1) < (ref ? 0.07 : 0.2); };
    w.chk = { tte: w.tte, dist: w.dist, gs: w.gs, ref,
      T: swaps(w.tte.replace('.', '')).map((x) => x.slice(0, 2) + '.' + x.slice(2)).filter((t) => /^\d{2}\.[0-5]\d$/.test(t) && fits(+w.dist, t)),
      Dd: swaps(w.dist).filter((d) => d[0] !== '0' && fits(+d, w.tte)) };
    timeWarn(w, null);
  });
  P.forEach((w) => { delete w.gs; });
}
// distOk: true = the distance matches where the point sits on the route (so the time is the misread), false = it doesn't, null = unknown.
// Rewrites this point's time/distance warning and blanks whichever value is doubtful.
function timeWarn(w, distOk) {
  const c = w.chk; if (!c) return;
  w.warns = w.warns.filter((x) => x !== c.msg);
  const why = c.ref ? ' (the other points average ' + Math.round(c.ref) + ' kt; this would be ' + Math.round(c.gs) + ')' : ' (' + Math.round(c.gs) + ' kt average, not a jet speed)';
  const T = distOk === false ? [] : c.T, Dd = distOk ? [] : c.Dd;
  w.tte = c.tte; w.dist = c.dist; w.tteGuess = ''; w.distGuess = '';
  if (T.length === 1 && !Dd.length) { c.msg = 'Time ' + c.tte + " doesn't fit " + nm(c.dist) + ' NM' + why + '. Probably ' + T[0] + ': check the package.'; w.tte = ''; w.tteGuess = T[0]; }
  else if (Dd.length === 1 && !T.length) { c.msg = nm(c.dist) + " NM doesn't fit time " + c.tte + why + '. Probably ' + nm(Dd[0]) + ' NM: check the package.'; w.dist = ''; w.distGuess = Dd[0]; }
  else if (distOk) { c.msg = 'Time ' + c.tte + " doesn't fit " + nm(c.dist) + ' NM' + why + '. Check the time against the package.'; w.tte = ''; }
  else if (T.length === 1 && Dd.length === 1) { c.msg = 'Time ' + c.tte + ' and ' + nm(c.dist) + " NM don't fit together" + why + '. Probably ' + T[0] + ' (or ' + nm(Dd[0]) + ' NM): check the package.'; w.tte = ''; w.dist = ''; w.tteGuess = T[0]; }
  else { c.msg = 'Time ' + c.tte + ' and ' + nm(c.dist) + " NM don't fit together" + why + '. Check both against the package.'; w.tte = ''; w.dist = ''; }
  w.warns.push(c.msg);
}

const store = { get(k, d) { try { const v = localStorage.getItem('cc_' + k); return v === null ? d : v; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem('cc_' + k, v); } catch (e) {} } };
const TPL_DEFAULT = '{TYPE}_{APTS}_{FLT4}', CODE_DEFAULT = { PNR: 'PNR', '1E': '1E', DP: 'DP', MED: 'MED' };
const clean = s => String(s || '').toUpperCase().replace(/[^A-Z0-9_-]/g, '');
function settings() { let scheme = store.get('scheme', 'T'); if (!['T', 'A', 'D', 'N', 'C', 'X'].includes(scheme)) scheme = 'T';
  const codes = {}; Object.keys(CODE_DEFAULT).forEach(k => codes[k] = store.get('code_' + k, CODE_DEFAULT[k]));
  return { scheme, tpl: store.get('tpl', TPL_DEFAULT), ap: +store.get('ap', '3') === 4 ? 4 : 3, dir: store.get('dir', 'W') === 'E' ? 'E' : 'W', auto: store.get('dirauto', '1') === '1', flt: store.get('flt', ''), dt: store.get('dt', ''), codes }; }
// o: settings() plus overrides (flt, dir)
function nameFor(w, o) { const ap = x => !x ? '' : o.ap === 3 ? x.slice(1) : x, flt = o.flt || '';
  const pair = !w.cont ? ap(w.ret) : o.dir === 'E' ? ap(w.ret) + '-' + ap(w.cont) : ap(w.cont) + '-' + ap(w.ret);
  const digits = flt.replace(/\D/g, '').slice(-4) || flt, tc = (clean(o.codes && o.codes[w.type.code]).replace(/[-_]/g, '')) || w.type.code, dt = clean(o.dt).replace(/[-_]/g, '');
  if (o.scheme === 'A') return clean((flt ? flt + '_' : '') + tc + '_' + pair);
  if (o.scheme === 'D') return clean(tc + '_' + pair + (dt ? '_' + dt : ''));
  if (o.scheme === 'N') return clean(tc + '_' + pair);
  if (o.scheme === 'C') return clean(tc + digits);
  if (o.scheme === 'X') { const map = { TYPE: tc, APTS: pair, CONT: ap(w.cont), RET: ap(w.ret), FLT: flt, FLT4: digits, DATE: dt };
    return clean(String(o.tpl || TPL_DEFAULT).replace(/\{(\w+)\}/g, (m, k) => map[k.toUpperCase()] !== undefined ? map[k.toUpperCase()] : '')).replace(/([-_])[-_]+/g, '$1').replace(/^[-_]+|[-_]+$/g, ''); }
  return clean(tc + '_' + pair + (digits ? '_' + digits : '')); }
// FMS position, e.g. 2507.9N/15436.5W (tenths of a minute)
function fmsLoc(la, lo) { const f = (v, w, p, n) => { const a = Math.abs(v); let d = Math.floor(a), m = Math.round((a - d) * 600) / 10; if (m >= 60) { d++; m = 0; } return pad(d, w) + pad(m.toFixed(1), 4) + (v < 0 ? n : p); }; return f(la, 2, 'N', 'S') + '/' + f(lo, 3, 'E', 'W'); }
window.ETPW = { checkTimes, timeWarn, hrsOf, TYPES, DIGIT_FIX, D, LL_RE, fixDigits, typeOf, parsePackage, settings, nameFor, fmsLoc, store, clean, TPL_DEFAULT, CODE_DEFAULT, pad, fmtMin };
})();
