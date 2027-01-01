// Realistic sample screenshots for the Import screenshot reader. Each: id, kind, w,h (CSS px), dpr, html body, css, expect (fields), fx (photo effects)
const mono = "font-family:'Courier 10 Pitch','Liberation Mono',monospace;";
const sans = "font-family:Inter,'Liberation Sans',sans-serif;";
const S = [];
const add = o => S.push(o);

// ---------- FLIGHT PLANS ----------
add({ id: "fpl-arinc-header", kind: "fpl", w: 820, h: 1000, dpr: 2, css: `body{${mono}font-size:13px;background:#fff;color:#111;padding:24px;line-height:1.35} pre{margin:0;white-space:pre}`,
  html: `<pre>ARINCDIRECT FLIGHT PLAN                              PAGE  1 OF  7
TRIP 2701-0142         PLAN 4          COMPUTED 0412Z 05JAN27

FLT ID  N450GA       ACFT  GLF4   G450 / BR710C4-11    WX 0000Z
KTEB/TEB TETERBORO   TO   KDJT/DJT PALM BEACH INTL
ALTN    KFLL/FLL FORT LAUDERDALE

ETD 1400Z 05JAN27   ETE 02:31   ETA 1631Z
CRZ  M.80 / FL410       AVG W/C P012    AVG ISA P04

          FUEL    TIME     DIST   ARRIVE    TAKEOFF    LAND
DEST KDJT 006120  02:31    0943   1631Z     058400     052280
RESV      001600  00:45
ALTN KFLL 000980  00:14    0042
HOLD      000000  00:00
TAXI      000300
TOTAL     009000  03:30

ROUTE
KTEB RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2 KDJT

(FPL-N450GA-IG
-GLF4/M-SDE2E3FGHIJ1RWXYZ/LB1D1
-KTEB1400
-N0459F410 RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2
-KDJT0231 KFLL
-PBN/A1B1C1D1L1O1S2 NAV/RNVD1E2A1 DOF/270105 REG/N450GA
EET/KZDC0022 KZJX0109 KZMA0158 SEL/AQBJ CODE/A5A1B2 RMK/TCAS)</pre>`,
  expect: { o: "KTEB", d: "KDJT", t: "1400Z", fl: "410", tail: "N450GA", rt: "RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2", date: "20270105" } });

add({ id: "fpl-icao-only", kind: "fpl", w: 760, h: 300, dpr: 2, css: `body{${mono}font-size:14px;background:#fffef6;color:#000;padding:20px} pre{margin:0}`,
  html: `<pre>(FPL-N650XS-IG
-GLF6/H-SDE2E3FGHIJ2J3J4J5M1RWXYZ/LB1D1G1
-KASE1530
-N0480F450 LINDZ9 DBL J80 MTU J11 BCE J107 DAG SADDE8
-KVNY0142 KBUR
-PBN/A1B1C1D1L1O1S2 DOF/270108 REG/N650XS EET/KZLA0051
SEL/BJCQ CODE/AC1234 RMK/TCAS)</pre>`,
  expect: { o: "KASE", d: "KVNY", t: "1530Z", fl: "450", tail: "N650XS", rt: "LINDZ9 DBL J80 MTU J11 BCE J107 DAG SADDE8", date: "20270108" } });

add({ id: "fpl-foreflight-dark", kind: "fpl", w: 390, h: 844, dpr: 3, css: `body{${sans}background:#000;color:#fff;margin:0;padding:0} .bar{background:#1c1c1e;padding:14px 16px;font-size:17px;font-weight:600;text-align:center} .row{display:flex;justify-content:space-between;padding:12px 16px;border-bottom:1px solid #2c2c2e;font-size:15px} .k{color:#8e8e93} .rt{padding:12px 16px;font-size:15px;line-height:1.5;border-bottom:1px solid #2c2c2e} .blue{color:#0a84ff} .big{font-size:28px;font-weight:700;padding:16px;display:flex;justify-content:space-between}`,
  html: `<div class="bar">Flights</div><div class="big"><span>KTEB</span><span class="k">→</span><span>KDJT</span></div>
<div class="row"><span class="k">Aircraft</span><span>N450GA</span></div>
<div class="row"><span class="k">Departure</span><span>Jan 5, 09:00 EST (14:00Z)</span></div>
<div class="row"><span class="k">Cruise Altitude</span><span>FL410</span></div>
<div class="row"><span class="k">Performance</span><span>M.80</span></div>
<div class="rt"><div class="k">Route</div><div class="blue">RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2</div></div>
<div class="row"><span class="k">Alternate</span><span>KFLL</span></div>
<div class="row"><span class="k">ETE</span><span>2h 31m</span></div>
<div class="row"><span class="k">Fuel Burn</span><span>6,120 lbs</span></div>
<div class="row"><span class="k">Distance</span><span>943 nm</span></div>`,
  expect: { o: "KTEB", d: "KDJT", t: "1400Z", fl: "410", tail: "N450GA", rt: "RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2" } });

add({ id: "fpl-foreflight-navlog", kind: "fpl", w: 820, h: 560, dpr: 2, css: `body{${sans}background:#fff;color:#000;padding:18px;font-size:12px} h1{font-size:18px;margin:0 0 6px} table{border-collapse:collapse;width:100%;margin-top:8px} td,th{border:1px solid #999;padding:3px 5px;text-align:left} th{background:#e8e8e8} .m{font-size:12px;margin:2px 0}`,
  html: `<h1>Navlog · KBED to EGGW</h1><div class="m">N711SW · GLF5 · Jan 9 2027 · ETD 23:30 UTC · FL430 · M.82</div>
<div class="m"><b>Route:</b> KBED BLZZR4 BLZZR DCT ALLEX N176A YAY 53N050W 54N040W 55N030W 55N020W RESNO DCT NETKI DCT BABAN UL18 SLANY EGGW</div>
<table><tr><th>Waypoint</th><th>Airway</th><th>Alt</th><th>MC</th><th>Dist</th><th>ETE</th><th>Fuel</th></tr>
<tr><td>BLZZR</td><td>BLZZR4</td><td>CLB</td><td>062</td><td>41</td><td>0:09</td><td>41.2</td></tr>
<tr><td>ALLEX</td><td>DCT</td><td>430</td><td>055</td><td>388</td><td>0:49</td><td>36.1</td></tr>
<tr><td>YAY</td><td>N176A</td><td>430</td><td>061</td><td>214</td><td>0:27</td><td>33.2</td></tr>
<tr><td>53N050W</td><td>DCT</td><td>430</td><td>073</td><td>301</td><td>0:38</td><td>29.8</td></tr></table>`,
  expect: { o: "KBED", d: "EGGW", t: "2330Z", fl: "430", tail: "N711SW", rt: "BLZZR4 BLZZR DCT ALLEX N176A YAY 53N050W 54N040W 55N030W 55N020W RESNO DCT NETKI DCT BABAN UL18 SLANY", date: "20270109" } });

// Honeywell-style FMS route page, light text on black, photographed (slight blur + tilt)
add({ id: "fpl-fms-photo", kind: "fpl", w: 620, h: 520, dpr: 2, fx: "photo",
  css: `body{margin:0;background:#2a2a2a;padding:30px} .cdu{background:#050805;${mono}font-size:22px;line-height:1.45;color:#eee;padding:18px 22px;border-radius:6px;transform:rotate(-1.6deg);filter:blur(.55px)} .c{color:#2ff0ff} .g{color:#3dff6a} .m{color:#ff60ff} .s{font-size:16px} pre{margin:0}`,
  html: `<div class="cdu"><pre>     <span class="c">ACT</span> FLT PLAN          1/3
<span class="s"> ORIGIN</span>        <span class="s">DIST  DEST</span>
<span class="g">KTEB</span>            943  <span class="g">KDJT</span>
<span class="s"> VIA</span>           <span class="s">TO</span>
<span class="g">RUUDY6.WHITE</span>  <span class="m">WHITE</span>
<span class="s"> VIA</span>           <span class="s">TO</span>
<span class="g">J209</span>          <span class="g">SBY</span>
<span class="s"> VIA</span>           <span class="s">TO</span>
<span class="g">J79</span>           <span class="g">OXANA</span>
<span class="s"> VIA</span>           <span class="s">TO</span>
<span class="g">AR16</span>          <span class="g">HEATT</span>
&lt;SEC FPLN     PERF INIT&gt;</pre></div>`,
  expect: { o: "KTEB", d: "KDJT", rt: "RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT" } });

add({ id: "fpl-legs-page", kind: "fpl", w: 600, h: 480, dpr: 2,
  css: `body{margin:0;background:#000;padding:18px;${mono}font-size:21px;line-height:1.5;color:#fff} .c{color:#35e6ff} .g{color:#4cff72} .s{font-size:15px} pre{margin:0}`,
  html: `<pre>    <span class="c">ACT</span> RTE 1 LEGS        1/4
<span class="s"> 062°      12NM</span>
<span class="g">RUUDY</span>          <span class="c">250/ 3000</span>
<span class="s"> 058°      28NM</span>
<span class="g">WHITE</span>          <span class="c">.80/FL410</span>
<span class="s"> 201°     118NM</span>
<span class="g">SBY</span>            <span class="c">.80/FL410</span>
<span class="s"> 196°     244NM</span>
<span class="g">OXANA</span>          <span class="c">.80/FL410</span>
<span class="s"> 201°      98NM</span>
<span class="g">HEATT</span>          <span class="c">.80/FL410</span>
&lt;RTE 2 LEGS     RTE DATA&gt;</pre>`,
  expect: { rt: "RUUDY WHITE SBY OXANA HEATT" } });

add({ id: "fpl-paper-photo", kind: "fpl", w: 760, h: 620, dpr: 2, fx: "photo",
  css: `body{margin:0;background:#6b6358;padding:40px} .p{background:#f1ede2;${mono}font-size:14px;color:#222;padding:22px;transform:rotate(2.2deg) skewX(-1deg);box-shadow:0 8px 30px #0008;filter:blur(.4px) contrast(.9)} pre{margin:0}`,
  html: `<div class="p"><pre>FLIGHT PLAN   N904EJ   GLF4
KMDW  -  KHOU        ETD 1215Z  08JAN27
ETE 02:22    FL 430    ALTN KIAH

ROUTE:  KMDW ELXSI2 BVT DCT FAM DCT LIT
        J180 SWB DCT HOAGG WOLDE4 KHOU

BURN 5900   RESERVE 1700   TOTAL 8200</pre></div>`,
  expect: { o: "KMDW", d: "KHOU", t: "1215Z", fl: "430", tail: "N904EJ", rt: "ELXSI2 BVT DCT FAM DCT LIT J180 SWB DCT HOAGG WOLDE4", date: "20270108" } });

// ---------- PDC / DCL ----------
add({ id: "pdc-arinc", kind: "pdc", w: 640, h: 420, dpr: 2, css: `body{${mono}font-size:15px;background:#fff;color:#000;padding:20px} pre{margin:0}`,
  html: `<pre>-PDC-   RCVD 1312Z
PDC 0142 N450GA TEB 1312
N450GA GLF4/L P1400 410
KTEB RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2 KDJT
CLEARED RUUDY6 DEPARTURE WHITE TRANSITION
CLIMB VIA SID EXCEPT MAINT 2000FT
EXP FL410 10 MIN AFT DP
DPFRQ 119.2
SQUAWK 4521
CONTACT CLNC 128.55 WITH ATIS CODE
END</pre>`,
  expect: { sid: "RUUDY6", sq: "4521", freq: "119.2", alt: "2000", rt: "AS FILED|RUUDY6 WHITE J209 SBY J79 OXANA AR16 HEATT FLIPR2" } });

add({ id: "pdc-dcl-cpdlc", kind: "pdc", w: 560, h: 480, dpr: 2, css: `body{margin:0;background:#000;padding:16px;${mono}font-size:19px;line-height:1.45;color:#fff} .c{color:#35e6ff} .g{color:#4cff72} pre{margin:0}`,
  html: `<pre>  <span class="c">DCL</span> MSG 1/1       <span class="c">OPEN</span>
<span class="g">CLEARED TO KLAS AIRPORT
HOLTZ8 DEPARTURE
ROUTE AS FILED
CLIMB VIA SID EXCEPT
MAINTAIN 7000FT
EXPECT FL390 10 MIN AFT DP
DEP FREQ 125.2
SQUAWK 2247
EDCT 1545Z
RWY 25R</span>
&lt;REJECT        ACCEPT&gt;</pre>`,
  expect: { rwy: "25R", sid: "HOLTZ8", sq: "2247", edct: "1545Z", freq: "125.2", alt: "7000", rt: "AS FILED" } });

add({ id: "pdc-text-sms", kind: "pdc", w: 390, h: 640, dpr: 3, css: `body{${sans}background:#fff;margin:0;padding:16px} .b{background:#e9e9eb;border-radius:18px;padding:10px 14px;font-size:16px;line-height:1.35;color:#000;margin:8px 0;max-width:85%}`,
  html: `<div class="b">N711SW CLRD TO KSDL VIA SNSTT3 DEPARTURE LRAIN TRANSITION THEN AS FILED. MAINT 17000. EXP FL410 10 MIN AFT DEP. DEP FREQ 124.55. SQK 6613. RWY 35R</div>`,
  expect: { rwy: "35R", sid: "SNSTT3", sq: "6613", freq: "124.55", alt: "17000", rt: "AS FILED" } });

// ---------- APG ----------
add({ id: "apg-takeoff", kind: "apg", w: 820, h: 640, dpr: 2, css: `body{${sans}font-size:12px;background:#fff;color:#111;padding:18px} h2{font-size:15px;margin:0} table{border-collapse:collapse;margin-top:8px} td,th{border:1px solid #888;padding:3px 7px;text-align:right} th{background:#dfe7f2} .l{text-align:left} .m{margin:3px 0}`,
  html: `<h2>APG Runway Analysis · Takeoff</h2><div class="m">KASE · ASPEN-PITKIN CO/SARDY FIELD · Elev 7820 ft</div><div class="m">G450 · RR TAY 611-8C · Flaps 10 · Anti-Ice OFF · Runway 15 · TORA 8006 ft · Slope -2.0%</div>
<div class="m"><b>Max Takeoff Weight: 61,400 lb</b> (Limit: Obstacle) · OAT 15°C · Wind 0 · QNH 30.02</div>
<div class="m">Takeoff Distance Required: 7,210 ft · V1 121 · VR 126 · V2 136</div>
<table><tr><th class="l">OAT °C</th><th>-10 T</th><th>0</th><th>+10 H</th></tr>
<tr><td class="l">0</td><td>60900</td><td>63800</td><td>66100</td></tr>
<tr><td class="l">10</td><td>59200</td><td>62300</td><td>64700</td></tr>
<tr><td class="l">15</td><td>58100</td><td>61400</td><td>63900</td></tr>
<tr><td class="l">20</td><td>56700</td><td>60100</td><td>62600</td></tr></table>
<div class="m">Limit codes: O obstacle, F field length, C climb. Engine-out procedure: Fly RWY HDG to 8400, then LT direct DBL VOR.</div>`,
  expect: { apt: "KASE", rwy: "15", mtow: "61400", tod: "7210" } });

add({ id: "apg-landing", kind: "apg", w: 700, h: 420, dpr: 2, css: `body{${mono}font-size:14px;background:#fff;color:#000;padding:18px} pre{margin:0}`,
  html: `<pre>LANDING ANALYSIS          G650ER   BR725
AIRPORT  KTEX  TELLURIDE REGIONAL   ELEV 9070
RUNWAY 09      LDA 7111 FT   SLOPE +1.1%
FLAPS 39    WET RUNWAY    ANTI-ICE ON

MAX LANDING WT       68,900 LB  (CLIMB LIMIT)
LANDING DIST REQ      5,980 FT  (FACTORED 135)
VREF 118  TEMP 10C  WIND 0</pre>`,
  expect: { apt: "KTEX", rwy: "09|9", mlw: "68900", ldd: "5980" } });

// ---------- TRIP SHEET ----------
add({ id: "trip-table", kind: "trip", w: 900, h: 360, dpr: 2, css: `body{${sans}font-size:13px;background:#fff;color:#111;padding:18px} table{border-collapse:collapse;width:100%} td,th{border-bottom:1px solid #ccc;padding:6px;text-align:left} th{font-size:11px;color:#555}`,
  html: `<b>Trip 2701-0142 · N450GA · Crew: Smith / Jones</b><table><tr><th>LEG</th><th>DATE</th><th>FROM</th><th>TO</th><th>ETD (Z)</th><th>ETE</th><th>ETA (Z)</th><th>PAX</th></tr>
<tr><td>1</td><td>05JAN27</td><td>KTEB</td><td>KDJT</td><td>1400Z</td><td>2:31</td><td>1631Z</td><td>6</td></tr>
<tr><td>2</td><td>07JAN27</td><td>KDJT</td><td>MYNN</td><td>1530Z</td><td>0:55</td><td>1625Z</td><td>6</td></tr>
<tr><td>3</td><td>09JAN27</td><td>MYNN</td><td>KTEB</td><td>1800Z</td><td>2:48</td><td>2048Z</td><td>4</td></tr></table>`,
  expect: { legs: "KTEB KDJT 2027-01-05 1400Z\nKDJT MYNN 2027-01-07 1530Z\nMYNN KTEB 2027-01-09 1800Z|KTEB KDJT 2027-01-05 1400Z N450GA\nKDJT MYNN 2027-01-07 1530Z N450GA\nMYNN KTEB 2027-01-09 1800Z N450GA" } });

add({ id: "trip-list-phone", kind: "trip", w: 390, h: 700, dpr: 3, css: `body{${sans}background:#f2f2f7;margin:0;padding:12px} .c{background:#fff;border-radius:12px;padding:12px;margin:10px 0;font-size:15px} .a{font-size:22px;font-weight:700} .k{color:#8e8e93;font-size:13px}`,
  html: `<div class="c"><div class="k">Leg 1 · Mon Jan 12 2027 · N650XS</div><div class="a">KVNY → KASE</div><div>Dep 16:00Z · Arr 17:42Z</div></div>
<div class="c"><div class="k">Leg 2 · Thu Jan 15 2027 · N650XS</div><div class="a">KASE → KVNY</div><div>Dep 21:15Z · Arr 22:50Z</div></div>`,
  expect: { legs: "KVNY KASE 2027-01-12 1600Z N650XS\nKASE KVNY 2027-01-15 2115Z N650XS" } });

// ---------- OCEANIC ----------
add({ id: "oc-cpdlc-gander", kind: "oc", w: 560, h: 480, dpr: 2, css: `body{margin:0;background:#000;padding:16px;${mono}font-size:19px;line-height:1.45;color:#fff} .c{color:#35e6ff} .g{color:#4cff72} pre{margin:0}`,
  html: `<pre> <span class="c">ATC UPLINK</span>  CZQX  1842Z
<span class="g">CLEARED TO EGGW VIA
CYMON 51N050W 52N040W
53N030W 54N020W DOGAL
BEXET
FROM CYMON MAINTAIN F410
MAINTAIN MACH 0.82
CROSS CYMON AT OR AFTER 1921</span>
&lt;REJECT     ACCEPT&gt;</pre>`,
  expect: { fl: "FL410", mach: "M.82", entry: "CYMON", time: "1921Z", rt: "CYMON 51N050W 52N040W 53N030W 54N020W DOGAL BEXET" } });

add({ id: "oc-track-voice", kind: "oc", w: 640, h: 300, dpr: 2, css: `body{${sans}font-size:16px;background:#fff;color:#000;padding:20px;line-height:1.5}`,
  html: `<b>Oceanic clearance (copied from Shanwick)</b><br>N904EJ cleared to KTEB via NAT Track W from PIKIL, Flight Level 380, Mach decimal eight zero. Entry PIKIL at 0233Z. Route PIKIL 56N020W 57N030W 57N040W 56N050W JANJO.`,
  expect: { trk: "W", fl: "FL380", mach: "M.80", entry: "PIKIL", time: "0233Z", rt: "PIKIL 56N020W 57N030W 57N040W 56N050W JANJO" } });

// ---------- FBO ----------
add({ id: "fbo-email", kind: "fbo", w: 600, h: 560, dpr: 2, css: `body{${sans}font-size:14px;background:#fff;color:#222;padding:20px;line-height:1.45} .h{color:#666;font-size:12px}`,
  html: `<div class="h">From: reservations@fbo-example.com · To: ops</div><h3 style="margin:6px 0">Reservation Confirmed – Atlantic Aviation KASE</h3>
Tail: N650XS (GLF6)<br>Arrival: Jan 12, 2027 · ETA 1742Z<br>Departure: Jan 15, 2027 · 2115Z<br>Confirmation #: ASE-448217<br>Services: Fuel on arrival, lav, GPU, hangar overnight (subject to availability)<br>
Phone: (970) 920-2016<br>Ramp fee $650 waived with 300 gal purchase. Slot/PPR reservation required Dec 15–Apr 15; PPR # ASE27-0112.`,
  expect: { apt: "KASE", fbo: "ATLANTIC AVIATION|ATLANTIC AVIATION ASE", ppr: "ASE27-0112", phone: "(970) 920-2016", eta: "1742Z" } });

add({ id: "fbo-handler-intl", kind: "fbo", w: 600, h: 460, dpr: 2, css: `body{${mono}font-size:13px;background:#fff;color:#000;padding:18px} pre{margin:0}`,
  html: `<pre>GROUND HANDLING CONFIRMATION
HANDLER: JETEX LISBON          LPPT
ACFT: N711SW  GLF5   PAX 8
ARR  10JAN27  ETA 0735Z  FM KBED
DEP  13JAN27  ETD 1400Z  TO KBED
SLOT REF: LPPT-A0734N711
PPR NR:   2701-PPT-0093
OPS 24H: +351 21 840 2030
CUSTOMS ON ARRIVAL AT GAT. CREW ID REQUIRED.</pre>`,
  expect: { apt: "LPPT", fbo: "JETEX LISBON", ppr: "2701-PPT-0093", phone: "+351 21 840 2030", eta: "0735Z" } });

// ARINCDirect plan page 1 (iPad app, layout of a real page, made-up numbers that add up): fuel, weights, step climb, speeds, climb/descent, winds
add({ id: "fpl-arinc-perf", kind: "fpl", w: 900, h: 1000, dpr: 2, css: `body{${mono}font-size:15px;background:#fff;color:#111;padding:22px;line-height:1.55} pre{margin:0;white-space:pre}`,
  html: `<pre>ACFT: N450GA      DATE: 14Jan27      FPL:  1290[]   CMPT:  13/2210Z
DEPT: KTEB/TEB    ETD:  0900L/1400Z  GC:   1401     WX:    13/1800Z
DEST: TJSJ/SJU    ETA:  1412L/1812Z  NAM:  1355     FMT:   EK
ALTN: TJBQ/BQN    ETE:  04:12[]      ALTN: 0061     UNITS: LBS/FT/NM
___________________________________________________________________
        FUEL   TIME        ENROUTE DATA              WEIGHTS
DEST:  11820  04:12   AVG WND:  285/042       BOW:        45200
TAXI:  00300          W/C:      P018          PAYLD:      01600
HOLD:  00000  00:00   ISA:      +03           RAMP:       63300
ALTN:  01450  00:28   MAX SH:   04/OMALA      T.O.GWT:    63000
RESV:  01700  00:45   MAX MSA:  06500         TRIM:       _____
REQD:  15270  05:25   MIN TMP:  M061/ OMALA   %MAC:       _____
XTRA:  01230  00:26   CLIMB:   19MIN,118NM,1710LBS  LDG GWT:   51180
TOTL:  16500  05:51   DESCENT: 26MIN,112NM,1120LBS  LDG FUEL:   4380
___________________________________________________________________
                          FLIGHT  PLAN

RTE: KTEB RUUDY6 WAVEY SKARP Y492 SQUAD DARUX L456 KEEKA OMALA SAALR TJSJ

ALT: FL 410 OMALA 450

SPD: CLB 300M80,  CRZ M85 /490,  DSC 300M80</pre>`,
  expect: { o: "KTEB", d: "TJSJ", al: "TJBQ", t: "1400Z", fl: "410", tail: "N450GA", "pf.trip": "11820", "pf.tripT": "4.2", "pf.taxi": "300", "pf.altn": "1450", "pf.resv": "1700", "pf.reqd": "15270", "pf.xtra": "1230", "pf.totl": "16500", "pf.ldf": "4380",
    "pf.bow": "45200", "pf.pay": "1600", "pf.ramp": "63300", "pf.tow": "63000", "pf.ldw": "51180", "pf.steps": "FL410 OMALA FL450", "pf.mach": "M.85", "pf.tas": "490", "pf.sClb": "300/M.80", "pf.sDsc": "300/M.80",
    "pf.clbT": "19", "pf.clbD": "118", "pf.clbF": "1710", "pf.dscT": "26", "pf.dscD": "112", "pf.dscF": "1120", "pf.wind": "285/042", "pf.wc": "18", "pf.isa": "3", "pf.sums": "9/9" } });

// ---------- ETP (layout from Steven's Coord Converter sample, ARINCDirect Critical Fuel Summaries) ----------
add({ id: "etp-arinc", kind: "etp", w: 760, h: 640, dpr: 2, css: `body{${mono}font-size:13px;background:#fff;color:#000;padding:18px} pre{margin:0}`,
  html: `<pre>CRITICAL FUEL SUMMARIES

PNR
LAT/LONG     N25 07.9/W154 36.5        KOAK
TIME TO ETP DIVRSN PT       05.52
DIST TO ETP DIVRSN PT       02676

1E INOP
LAT/LONG     N32 17.4/W141 15.1        KOAK              PHNL
TIME TO ETP DIVRSN PT       04.04
DIST TO ETP DIVRSN PT       01852

DEPRESS - FL PROFILE: RAPID DECOMPRESSION TO FL120
LAT/LONG     N31 41.5/W142 33.4        KOAK              PHNL
TIME TO ETP DIVRSN PT       04.13
DIST TO ETP DIVRSN PT       01928

MEDICAL
LAT/LONG     N31 55.1/W142 04.2        KOAK              PHNL
TIME TO ETP DIVRSN PT       04.10
DIST TO ETP DIVRSN PT       01899</pre>`,
  expect: { etp: ["N25 07.9/W154 36.5 KOAK", "N32 17.4/W141 15.1 KOAK PHNL", "N31 41.5/W142 33.4 KOAK PHNL", "N31 55.1/W142 04.2 KOAK PHNL"] } });
add({ id: "etp-phone-photo", kind: "etp", w: 700, h: 560, dpr: 2, fx: "photo", css: `body{margin:0;background:#555;padding:30px} .p{background:#eeeae0;${mono}font-size:14px;color:#222;padding:20px;transform:rotate(-1.8deg);filter:blur(.5px)} pre{margin:0}`,
  html: `<div class="p"><pre>1E INOP
LAT/LONG     N54 02.7/W033 48.9        CYQX              EINN
TIME TO ETP DIVRSN PT       03.01
DIST TO ETP DIVRSN PT       01502

DEPRESS - FL PROFILE: RAPID DECOMPRESSION TO FL100
LAT/LONG     N53 48.0/W036 11.5        CYQX              EINN
TIME TO ETP DIVRSN PT       02.49
DIST TO ETP DIVRSN PT       01405</pre></div>`,
  expect: { etp: ["N54 02.7/W033 48.9 CYQX EINN", "N53 48.0/W036 11.5 CYQX EINN"] } });

// ---------- ADDRESS ----------
add({ id: "addr-hotel", kind: "addr", w: 390, h: 420, dpr: 3, css: `body{${sans}background:#fff;padding:16px;font-size:15px;line-height:1.4}`,
  html: `<b>The Little Nell</b><br>Confirmation 88231904<br>Check-in Mon, Jan 12<br><br>675 E Durant Ave<br>Aspen, CO 81611<br>(970) 920-4600`,
  expect: { addr: "675 E DURANT AVE, ASPEN, CO 81611" } });


// ---------- HARDER (round 2) ----------
add({ id: "fpl-ff-lowres", kind: "fpl", w: 390, h: 520, dpr: 1, css: `body{${sans}background:#fff;color:#000;margin:0} .row{display:flex;justify-content:space-between;padding:9px 12px;border-bottom:1px solid #ddd;font-size:14px} .k{color:#6d6d72} .rt{padding:9px 12px;font-size:14px;line-height:1.4}`,
  html: `<div class="row" style="font-size:20px;font-weight:700"><span>KMDW</span><span>KHOU</span></div><div class="row"><span class="k">Aircraft</span><span>N900LY</span></div><div class="row"><span class="k">Departure</span><span>Jan 8, 06:15 CST</span></div><div class="row"><span class="k">Altitude</span><span>FL430</span></div><div class="rt"><span class="k">Route</span><br>ELXSI2 BVT DCT FAM DCT LIT J180 SWB DCT HOAGG WOLDE4</div>`,
  expect: { o: "KMDW", d: "KHOU", t: "", fl: "430", tail: "N900LY", rt: "ELXSI2 BVT DCT FAM DCT LIT J180 SWB DCT HOAGG WOLDE4" } });

add({ id: "fpl-ipad-chrome", kind: "fpl", w: 1024, h: 700, dpr: 2, css: `body{${sans}background:#f2f2f7;margin:0;font-size:14px} .nav{background:#0b2a4a;color:#fff;padding:12px 18px;display:flex;gap:26px;font-size:15px} .btn{background:#fff;border:1px solid #bbb;border-radius:8px;padding:6px 12px;display:inline-block;margin:10px 6px 0 18px} .card{background:#fff;margin:14px 18px;border-radius:10px;padding:16px;${mono}font-size:14px} pre{margin:0}`,
  html: `<div class="nav"><b>ARINCDirect</b><span>Trips</span><span>Flight Plans</span><span>Weather</span><span>Crew</span><span>Settings</span><span style="margin-left:auto">9:41 AM</span></div><span class="btn">File</span><span class="btn">Recalc</span><span class="btn">Email</span><span class="btn">Print Package</span>
<div class="card"><pre>TRIP 2701-0199   LEG 2 OF 3   PLAN 2
FLT ID VPCGA       GLF6   DATE 11JAN27
MYNN / NASSAU  -  KTEB / TETERBORO
ETD 11/1830Z   ETE 02:41   ETA 11/2111Z   FL450  M.85
ROUTE: MYNN DCT ZQA DCT HANKK Y494 BEXRR Y493 SKARP BRIGS1 KTEB
ALTN KHPN   TAXI 300   BURN 7400   RESV 1800</pre></div>`,
  expect: { o: "MYNN", d: "KTEB", t: "1830Z", fl: "450", tail: "VPCGA", rt: "ZQA DCT HANKK Y494 BEXRR Y493 SKARP BRIGS1", date: "20270111" } });

add({ id: "pdc-acars-thermal", kind: "pdc", w: 360, h: 520, dpr: 2, fx: "photo", css: `body{margin:0;background:#888;padding:20px} .p{background:#f4f4ee;font-family:'FreeMono',monospace;font-size:14px;color:#333;padding:14px;transform:rotate(1.2deg);filter:blur(.5px)} pre{margin:0}`,
  html: `<div class="p"><pre>**** PRE-DEPARTURE CLX ****
KVNY 1522Z 12JAN27
N650XS GLF6/L P1600 450
-CLEARED VNY8 DEPARTURE
 GMN TRANSITION
-THEN AS FILED
-MAINT 5000FT EXP FL450
 5 MIN AFT DP
-DPFRQ 124.6 SQUAWK 0341
-EDCT 1620
********** END **********</pre></div>`,
  expect: { sid: "VNY8", sq: "0341", edct: "1620Z", freq: "124.6", alt: "5000", rt: "AS FILED" } });

add({ id: "oc-old-format", kind: "oc", w: 620, h: 320, dpr: 2, css: `body{${mono}font-size:15px;background:#fff;color:#000;padding:18px} pre{margin:0}`,
  html: `<pre>CLX 0211 270110 EGGX CLRNCE 117
N711SW CLRD TO CYQX VIA SUNOT
NAT E
SUNOT/0247 F400 M082
RANDOM ROUTE NOT AUTHORIZED
FM ALLRY DCT CYQX
ATC/LEVEL CHANGE</pre></div>`,
  expect: { trk: "E", fl: "FL400", mach: "M.82", entry: "SUNOT", time: "0247Z" } });

add({ id: "trip-local-z", kind: "trip", w: 980, h: 300, dpr: 2, css: `body{${sans}font-size:13px;background:#fff;color:#111;padding:18px} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:5px;text-align:left} th{background:#f0f0f0;font-size:11px}`,
  html: `<table><tr><th>Date</th><th>Tail</th><th>Dep</th><th>Dep (L)</th><th>Dep (Z)</th><th>Arr</th><th>Arr (L)</th><th>Arr (Z)</th></tr>
<tr><td>01/12/2027</td><td>N650XS</td><td>KVNY</td><td>08:00</td><td>16:00</td><td>KASE</td><td>10:42</td><td>17:42</td></tr>
<tr><td>01/15/2027</td><td>N650XS</td><td>KASE</td><td>14:15</td><td>21:15</td><td>KVNY</td><td>14:50</td><td>22:50</td></tr></table>`,
  expect: { legs: "KVNY KASE 2027-01-12 1600Z N650XS\nKASE KVNY 2027-01-15 2115Z N650XS" } });

add({ id: "fbo-signature-sms", kind: "fbo", w: 390, h: 520, dpr: 3, css: `body{${sans}background:#fff;margin:0;padding:14px} .b{background:#e9e9eb;border-radius:18px;padding:10px 14px;font-size:16px;line-height:1.35;margin:8px 0;max-width:88%}`,
  html: `<div class="b">Signature TEB: Hi Capt, N450GA confirmed for arrival Sat 1/9 at 2048Z, hangar space held. Ramp is 201-288-1775 if you need anything. Ref SIG-TEB-55190</div>`,
  expect: { apt: "KTEB", fbo: "SIGNATURE*", ppr: "SIG-TEB-55190", phone: "201-288-1775", eta: "2048Z" } });

add({ id: "apg-summary-multi", kind: "apg", w: 860, h: 420, dpr: 2, css: `body{${mono}font-size:13px;background:#fff;color:#000;padding:16px} pre{margin:0}`,
  html: `<pre>APG AIRPORT ANALYSIS SUMMARY      KTEB TETERBORO      GLF4
TEMP 20C  QNH 29.92  WIND CALM   DRY RWY   FLAPS 20

RWY  TORA   MAX TOW   LIMIT   TODR    V1/VR/V2
24   7000   73200     F       6820    138/140/147
06   7000   71900     O       6940    136/139/146
19   6013   64100     F       5990    129/132/140
01   6013   66800     F       5870    131/134/142</pre>`,
  expect: { apt: "KTEB", rwy: "24", mtow: "73200", tod: "6820" } });

module.exports = S;
