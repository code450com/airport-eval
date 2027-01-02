// node run.js [filter]  -> renders samples, runs each through the live reader code in index.html (served locally), prints pass/fail per field
const { chromium } = require('playwright'); const fs = require('fs'); const S = require('./samples.js').concat(fs.existsSync(__dirname + '/samples.local.js') ? require('./samples.local.js') : []); // samples.local.js: real pictures ({id, kind, src, expect}), kept out of git
const flt = process.argv[2] || '', PORT = process.env.PORT || 8765;
(async () => {
  const b = await chromium.launch(); const todo = S.filter(s => !flt || s.id.includes(flt) || s.kind === flt);
  // 1. render
  for (const s of todo) { if (s.src) { s.file = s.src; continue; } const p = await b.newPage({ viewport: { width: s.w, height: s.h }, deviceScaleFactor: s.dpr || 2 });
    await p.setContent(`<!doctype html><html><head><style>html,body{margin:0}${s.css}</style></head><body>${s.html}</body></html>`); await p.waitForTimeout(150);
    s.file = `${__dirname}/img/${s.id}.${s.fx === 'photo' ? 'jpg' : 'png'}`; await p.screenshot({ path: s.file, type: s.fx === 'photo' ? 'jpeg' : 'png', quality: s.fx === 'photo' ? 62 : undefined }); await p.close(); }
  // 2. read
  const pg = await b.newPage({ viewport: { width: 1200, height: 900 } }); pg.on('pageerror', e => {});
  await pg.route('**/app.min.js*', r => r.fulfill({ path: require('path').join(__dirname, '../../app.js'), contentType: 'text/javascript' })); // test the app.js source, built or not
  await pg.goto(`http://127.0.0.1:${PORT}/index.html`, { waitUntil: 'domcontentloaded' }); await pg.waitForFunction(() => window.siFpl && window.SIK, null, { timeout: 60000 }); await pg.waitForTimeout(2500); await pg.addScriptTag({ url: 'etp/etpw.js' });
  await pg.evaluate(g => { if (g === 'off') window.SI_NOENH = 1; else if (g) window.SI_G = +g; }, process.env.SIG || ''); if (process.env.SIFIX) await pg.evaluate(() => localStorage.removeItem('siFix'));
  let tot = 0, ok = 0; const rep = [];
  for (const s of todo) { const b64 = fs.readFileSync(s.file).toString('base64');
    const r = await pg.evaluate(async ([b64, kind, name]) => { const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0)), f = new File([bin], name, { type: name.endsWith('jpg') ? 'image/jpeg' : 'image/png' });
      const rd = await siRead(f, () => {}); let out;
      if (kind === 'fpl') { const P = window.siFplBest ? await siFplBest(rd) : await siFpl(rd.text, rd.data); out = { o: P.o, d: P.d, t: P.t, fl: P.fl, tail: P.tail, rt: P.rt, date: P.date, notes: P.notes, un: P.un, al: P.al }; Object.entries(P.pf || {}).forEach(([k, v]) => { out['pf.' + k] = typeof v === 'number' ? Math.round(v * 100) / 100 : v; }); if (P.pf) out['pf.sums'] = (c => c.good + '/' + c.n)(siPfCheck(P.pf)); }
      else if (kind === 'etp') { const T = await (window.siEtpPrep ? siEtpPrep(rd.text) : rd.text); out = { etp: ETPW.parsePackage(T).map(w => (w.ll || '?') + ' ' + [w.ret, w.cont].filter(Boolean).join(' ')) }; }
      else { let V = await SIK[kind].dev(siN(rd.text).replace(/[|•]/g, ' '), rd.data); const sm = await window.siSmartKind(kind, V); out = { ...sm.V, notes: sm.notes, un: sm.un }; }
      return { out, text: rd.text }; }, [b64, s.kind, s.file]);
    const res = []; for (const [k, v] of Object.entries(s.expect)) { tot++; let got = r.out[k]; const norm = x => String(Array.isArray(x) ? x.join(' | ') : x || '').toUpperCase().replace(/\s+/g, ' ').trim(); const alts = Array.isArray(v) ? [v.join(' | ')] : String(v).split('|');
      const pass = alts.some(a => a.endsWith('*') ? norm(got).startsWith(norm(a.slice(0, -1))) : norm(a) === norm(got)); if (pass) ok++; res.push({ k, pass, want: Array.isArray(v) ? v.join(' | ') : v, got: norm(got) }); }
    rep.push({ id: s.id, res, text: r.text, out: r.out });
    console.log(`\n### ${s.id} (${s.kind})  ${res.filter(x => x.pass).length}/${res.length}`); res.filter(x => !x.pass).forEach(x => console.log(`  ✗ ${x.k}: want "${x.want}"  got "${x.got}"`)); if (r.out.notes && r.out.notes.length) console.log('  notes: ' + r.out.notes.join('; ')); }
  console.log(`\nTOTAL ${ok}/${tot}`); fs.writeFileSync(__dirname + '/report.json', JSON.stringify(rep, null, 1)); await b.close(); })();
