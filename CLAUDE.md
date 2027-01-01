# Airport Eval: notes for Claude sessions

## Where the code is (since 2027-01-01)
- `app.js` is the page's main script (about 26,500 lines). It used to be the big inline `<script>` in `index.html`; it was moved
  out so browsers keep it compiled between visits and the page shows sooner.
- `index.html` keeps the layout, all the CSS, and the smaller inline scripts. It loads the main script with
  `<script src="app.min.js?v=…">` (and a matching `<link rel="preload">` in the head), at the spot the inline block used to be:
  after `data.js`, before the smaller inline scripts. Same order and same globals as before.
- The style blocks that used to come after the main script now sit just before it, in the same order (cascade unchanged).
  Add new page CSS there or earlier, not after the main script: a style block parsed after the page is built restyles the whole page.

## Start guard (2027-01-01)
- The last line of `app.js` is `window.__aeApp = 1;` (keep it last). The inline `<script id="appok">` right after the main script tag
  checks it: if the script didn't run to its end, the page reloads once fresh (`?nv=`), then shows a "didn't finish loading" notice.
- `sw.js` saves the page only together with its `app.min.js?v=` (a saved page without its script opened half-built offline), and with
  no connection answers an unsaved version with the newest saved one. The site check tests start in Chromium and WebKit, reopen, offline.

## After you edit app.js
1. Run `bash build_app.sh`. It writes `app.min.js` (esbuild, whitespace/syntax only, names kept) and stamps the new
   `app.min.js?v=<12 hex of its SHA-256>` into `index.html`.
2. Commit `app.js`, `app.min.js` and `index.html` together, so the page and its script go live in the same deploy.
- Forgot? The "Build app" GitHub Action builds and commits it after the push (a minute or two later, as a separate commit).
- Never hand-edit `app.min.js` or the `v=` value.
- The `v=` pairs the page with its script: browsers, the GitHub Pages CDN and `sw.js` keep each version separately, and `sw.js`
  only saves a copy whose digest matches its `v=`. The "New version available" bar watches commits to `index.html`, which the
  stamp always touches.

## Tests that read the source
- `selfcheck/app_checks.js` serves the hooked `app.js` in place of `app.min.js` (anchors are lines in `app.js`).
- `audit/notam_audit.js` slices the NOTAM placer out of `app.js`.
- `selfcheck/screenshots/run.js` routes `app.min.js` to `app.js`, so it tests the source even before a build.

## Data files
Never commit data files the daily GitHub Actions own (data.js, checks.js, mins.js, msa.js, world.js, mins_cache.json, shards/, geo/ …).
