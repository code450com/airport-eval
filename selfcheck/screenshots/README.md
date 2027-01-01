# Screenshot reader test pictures

29 made-up but realistic pictures (ARINCDirect plan page 1 with fuel, weights, step climb and speeds, ARINCDirect plan and ICAO block, ForeFlight, FMS route and LEGS pages, paper and thermal-printer photos,
PDC/DCL, APG single and multi-runway, trip sheets, oceanic clearances, FBO confirmations, ARINCDirect Critical Fuel (ETP), an address).
Each is drawn from HTML, read by the app's own on-device reader (index.html, same code as the Import window) and checked field by field.

    python3 -m http.server 8765 &      # from the repo root
    node selfcheck/screenshots/run.js [kind or id]

Pictures go to selfcheck/screenshots/img/ (not committed), results to report.json. 2027-01-01: 122 of 124 fields right; the two misses are
OCR limits (N711SW read as N71MSW; light gray labels on a phone card skipped, which the AI reader does read).
