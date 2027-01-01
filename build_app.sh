#!/usr/bin/env bash
# Builds app.min.js (the copy of the main script the page loads) from app.js, then stamps its version into index.html
# (every "app.min.js?v=..." gets the first 12 hex digits of its SHA-256). Run after every change to app.js, and commit all three.
# The version in the address is what keeps the page and its script in step: browsers, the GitHub Pages CDN and sw.js keep each
# version separately, and sw.js checks the digest before saving a copy.
set -euo pipefail
cd "$(dirname "$0")"
npx --yes esbuild@0.28.2 app.js --minify-whitespace --minify-syntax --target=esnext --charset=utf8 --legal-comments=none --log-level=warning --outfile=app.min.js
v=$(sha256sum app.min.js | cut -c1-12)
sed -i -E "s/app\.min\.js\?v=[0-9a-f]+/app.min.js?v=$v/g" index.html
echo "app.min.js v=$v ($(wc -c < app.min.js) bytes, $(gzip -9c app.min.js | wc -c) gzipped)"
