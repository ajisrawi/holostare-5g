// HoloStare-D64 front-end tile: 8 RF front ends (one per antenna element), each with its own
// TX input and RX output connector, generated with the openpcb CLI.  There is NO phase shifter
// and NO combiner: every element goes to its own DAC and ADC on the RFSoC back end, so all
// beam forming / staring is done digitally.  Eight identical tiles make the 64-element array.
//   Run:  node build_frontend.mjs
//
// Board 168 x 92 mm, 4 layers (stack: F.Cu | 0.254 RO4350B | In1 | FR-4 core | In2 | prepreg | B.Cu)
//   F.Cu   all parts + 50 ohm microstrip RF (0.47 mm) + GND pour
//   In1.Cu solid GND = RF return plane under the microstrip
//   In2.Cu control + power routing (+5 V, TXEN, SW_EN)
//   B.Cu   solid GND = the antenna reflector (the dipoles stand 16.7 mm in front of it)
//
// Per channel (cell 42 x 46 mm, element feed pin at the cell centre):
//   TX: U.FL TX_IN (from DAC) -> DC block -> GVA-84 PA -> DC block -> HMC849A T/R switch -> antenna
//   RX: antenna -> HMC849A -> DC block -> QPL9547 LNA -> DC block -> QPL9547 gain stage -> DC block
//       -> U.FL RX_OUT (to ADC).  ~36 dB before the ADC keeps the RFSoC ADC's ~25 dB noise figure out
//       of the system noise figure (cascade NF ~2.5 dB instead of ~11 dB with one stage).
//   Global TXEN (TDD gate from the RFSoC) sets the switch throw and turns the LNA off;
//   SW_EN (switch EN, all channels) lets the back end isolate every antenna.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const OPENPCB = process.env.OPENPCB_HOME || join(HERE, '..', '..', '..', 'openpcb');
const CLI = join(OPENPCB, 'packages/cli/dist/cli/src/openpcb.js');
const ROUTER = join(OPENPCB, 'packages/router/dist/cli.js');
const KFP = process.env.KICAD_FOOTPRINTS || 'C:/Program Files/KiCad/10.0/share/kicad/footprints';
const NAME = 'HoloStare-D64-frontend';
const P = join(HERE, `${NAME}.openboard.json`);

function op(...args) {
  const out = execFileSync('node', [CLI, ...args.map(String)], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 });
  return out.trim() ? JSON.parse(out.trim().split('\n').pop()) : {};
}
const f2 = v => Number(v.toFixed(3));

// ---------- board + footprints ----------
const TW = 168, TH = 92, AX = 42, AY = 46;          // tile and lattice (mm): 4 x 2 cells
const W50 = 0.47, NECK = 0.30;                      // 50 ohm on 0.254 mm RO4350B; pad neck-down
const FP = {
  LFCSP16: 'Package_CSP.pretty/LFCSP-16-1EP_4x4mm_P0.65mm_EP2.4x2.4mm',
  DFN8: 'Package_DFN_QFN.pretty/DFN-8-1EP_2x2mm_P0.5mm_EP0.8x1.6mm',
  SOT89: 'Package_TO_SOT_SMD.pretty/SOT-89-3',
  UFL: 'Connector_Coaxial.pretty/U.FL_Hirose_U.FL-R-SMT-1_Vertical',
  PIN: 'Connector_Pin.pretty/Pin_D1.3mm_L11.0mm',
  R0402: 'Resistor_SMD.pretty/R_0402_1005Metric',
  C0402: 'Capacitor_SMD.pretty/C_0402_1005Metric',
  L0402: 'Inductor_SMD.pretty/L_0402_1005Metric',
};
rmSync(P, { force: true });
op('new', P, '--name', NAME, '--layers', 4, '--width', TW, '--height', TH);
for (const f of Object.values(FP)) op('import-footprint', P, `${KFP}/${f}.kicad_mod`);
// KiCad's solder-paste windows inside an exposed pad import as copper pads that reuse pin
// numbers 1..n: drop every pad that lies wholly inside a larger pad of the same footprint.
{
  const prj = JSON.parse(readFileSync(P, 'utf8'));
  for (const fp of Object.values(prj.footprints)) {
    fp.pads = fp.pads.filter(a => !fp.pads.some(b => b !== a && b.w * b.h > a.w * a.h &&
      Math.abs(a.x - b.x) + a.w / 2 <= b.w / 2 + 1e-6 && Math.abs(a.y - b.y) + a.h / 2 <= b.h / 2 + 1e-6));
  }
  writeFileSync(P, JSON.stringify(prj, null, 1));
}
const LIB = JSON.parse(readFileSync(P, 'utf8')).footprints;
const fpName = k => FP[k].split('/')[1];

const B = [];               // batch commands
const parts = {};           // ref -> {fp, x, y, rot}
const nets = {};            // net -> [ref-pad]
B.push(['rules', '--width', '0.2', '--clearance', '0.15', '--via', '0.5', '--drill', '0.25']);
function add(fpKey, ref, x, y, rot = 0, value = '') {
  const fp = FP[fpKey] ? fpName(fpKey) : fpKey;
  parts[ref] = { fp, x, y, rot };
  B.push(['add', fp, ref, f2(x), f2(y), '--rot', ((rot % 360) + 360) % 360, ...(value ? ['--value', value] : [])].map(String));
}
function pad(ref, id) {                 // absolute pad centre (openpcb rotation convention)
  const p = parts[ref], fp = LIB[p.fp];
  const d = fp.pads.find(q => q.id === String(id));
  if (!d) throw new Error(`${ref} has no pad ${id}`);
  const t = p.rot * Math.PI / 180, c = Math.round(Math.cos(t) * 1e9) / 1e9, s = Math.round(Math.sin(t) * 1e9) / 1e9;
  return [p.x + d.x * c - d.y * s, p.y + d.x * s + d.y * c];
}
function conn(net, ...pins) { (nets[net] ||= []).push(...pins); }
function trace(net, w, pts) {
  B.push(['trace', net, 'F.Cu', w, ...pts.flat().map(f2)].map(String));
}
// RF line: 50 ohm, necked down to the IC pad width over the last 0.8 mm at the ends flagged
function rf(net, pts, { neckA = false, neckB = false } = {}) {
  const P2 = pts.map(p => [...p]);
  const cut = (a, b) => { const L = Math.hypot(b[0] - a[0], b[1] - a[1]), k = Math.min(0.8, L / 2) / L; return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]; };
  let start = 0, end = P2.length - 1;
  if (neckA) { const m = cut(P2[0], P2[1]); trace(net, NECK, [P2[0], m]); P2[0] = m; }
  if (neckB) { const m = cut(P2[end], P2[end - 1]); trace(net, NECK, [m, P2[end]]); P2[end] = m; }
  trace(net, W50, P2.slice(start, end + 1));
}

// ---------- the 8 channels ----------
// cell-local frame (u right, v down) of a top-row cell; bottom-row cells are the same layout
// turned 180 deg about the cell centre (their dipoles are fed in anti-phase: the DSP calibration
// absorbs it together with every other per-channel phase).
const P5 = [], GND = [], TXEN = [], SWEN = [];
for (let k = 0; k < 8; k++) {
  const col = k % 4, row = Math.floor(k / 4);
  const ox = col * AX, oy = row * AY;
  const X = (u, v) => row === 0 ? [ox + u, oy + v] : [ox + AX - u, oy + AY - v];
  const RO = rot => row === 0 ? rot : rot + 180;
  const put = (fpKey, ref, u, v, rot, val) => { const [x, y] = X(u, v); add(fpKey, ref, x, y, RO(rot), val); };
  const n = s => `${s}${k}`;
  const id = s => s.replace(/\d+$/, d => String((k + 1) * 100 + Number(d)));   // C3 of channel 2 -> C203
  const SB = id('U3'), LNA = id('U4'), PA = id('U5'), LNA2 = id('U6'), JT = id('J1'), JR = id('J2');
  // ----- placement (positions in mm, cell-local) -----
  put('UFL', JT, 2.2, 29.6, 180, 'U.FL-R-SMT-1 TX_IN');
  put('UFL', JR, 6.64, 18.0, 270, 'U.FL-R-SMT-1 RX_OUT');
  put('DFN8', LNA2, 6.39, 25.0, 270, 'QPL9547');
  put('C0402', id('C11'), 6.64, 21.0, 90, '10p');   // RX DC block after the 2nd stage
  put('L0402', id('L3'), 7.9, 22.2, 0, '22n');      // 2nd stage drain choke
  put('C0402', id('C12'), 8.6, 20.6, 0, '100n');   // its decoupling
  put('R0402', id('R2'), 8.0, 27.6, 0, '0R');       // 2nd stage Vb -> +5 V
  put('LFCSP16', SB, 16.5, 22.67, 180, 'HMC849ALP4CE');
  put('DFN8', LNA, 10.25, 25.5, 90, 'QPL9547');
  put('SOT89', PA, 9.0, 36.0, 90, 'GVA-84+');
  put('C0402', id('C1'), 4.70, 31.0, 90, '10p');    // TX DC blocks
  put('C0402', id('C2'), 13.0, 29.0, 90, '10p');
  put('C0402', id('C3'), 10.0, 23.0, 90, '10p');    // RX DC blocks
  put('C0402', id('C4'), 10.0, 29.2, 90, '10p');
  put('L0402', id('L1'), 14.5, 31.0, 0, '22n');     // PA collector choke
  put('L0402', id('L2'), 11.6, 28.61, 90, '22n');   // LNA drain choke
  put('C0402', id('C5'), 16.6, 31.0, 0, '100n');    // PA supply decoupling
  put('C0402', id('C6'), 12.0, 30.9, 90, '100n');   // LNA supply decoupling
  put('C0402', id('C10'), 19.6, 20.6, 0, '100n');   // switch Vdd
  put('R0402', id('R1'), 8.3, 23.2, 0, '0R');       // LNA Vb (bias enable) -> +5 V
  put('PIN', id('P1'), 21.0, 23.0, 0, 'feed: balun card RF');
  put('PIN', id('P2'), 21.0, 17.5, 0, 'feed: balun card GND');
  put('PIN', id('P3'), 21.0, 28.5, 0, 'feed: balun card GND');
  // ----- RF copper -----
  rf(n('TXA'), [pad(JT, 1), X(4.7, 29.6), pad(id('C1'), 1)]);
  rf(n('TXB'), [pad(id('C1'), 2), X(4.70, 32.5), X(7.5, 32.5), pad(PA, 1)]);
  rf(n('TXC'), [pad(PA, 3), X(10.5, 32.5), X(13, 32.5), pad(id('C2'), 2)]);
  rf(n('TXC'), [X(13, 31.0), pad(id('L1'), 1)]);
  rf(n('TXD'), [pad(id('C2'), 1), X(13, 23.64), pad(SB, 9)], { neckB: true });
  rf(n('RXA'), [pad(SB, 12), X(10, 21.70), pad(id('C3'), 1)], { neckA: true });
  rf(n('RXB'), [pad(id('C3'), 2), pad(LNA, 2)], { neckB: true });
  rf(n('RXC'), [pad(LNA, 7), pad(id('C4'), 1)], { neckA: true });
  rf(n('RXC'), [X(10, 28.1), pad(id('L2'), 1)]);
  rf(n('RXD'), [pad(id('C4'), 2), X(10, 30.6), X(6.64, 30.6), pad(LNA2, 2)], { neckB: true });
  rf(n('RXE'), [pad(LNA2, 7), pad(id('C11'), 2)], { neckA: true });
  rf(n('RXE'), [X(6.64, 22.2), pad(id('L3'), 1)]);
  rf(n('RXF'), [pad(id('C11'), 1), pad(JR, 1)]);
  // escape the two T/R control pins that sit inside the RF copper: short stub + via to In2
  const esc = (pts, via) => { B.push(['trace', 'TXEN', 'F.Cu', 0.2, ...pts.flat().map(f2)].map(String)); B.push(['via', 'TXEN', ...via.map(f2)].map(String)); };
  esc([pad(LNA, 6), X(10.5, 27.2), X(11.1, 27.45)], X(11.1, 27.45));
  esc([pad(SB, 2), X(19.35, 22.34)], X(19.35, 22.34));
  esc([pad(LNA2, 6), X(6.14, 23.3), X(5.6, 23.0)], X(5.6, 23.0));
  rf(n('ANT'), [pad(SB, 3), pad(id('P1'), 1)], { neckA: true });
  conn(n('TXA'), `${JT}-1`, `${id('C1')}-1`);
  conn(n('TXB'), `${id('C1')}-2`, `${PA}-1`);
  conn(n('TXC'), `${PA}-3`, `${id('C2')}-2`, `${id('L1')}-1`);
  conn(n('TXD'), `${id('C2')}-1`, `${SB}-9`);
  conn(n('RXA'), `${SB}-12`, `${id('C3')}-1`);
  conn(n('RXB'), `${id('C3')}-2`, `${LNA}-2`);
  conn(n('RXC'), `${LNA}-7`, `${id('C4')}-1`, `${id('L2')}-1`);
  conn(n('RXD'), `${id('C4')}-2`, `${LNA2}-2`);
  conn(n('RXE'), `${LNA2}-7`, `${id('C11')}-2`, `${id('L3')}-1`);
  conn(n('RXF'), `${id('C11')}-1`, `${JR}-1`);
  conn(n('LNA2VB'), `${LNA2}-1`, `${id('R2')}-1`);
  GND.push(`${LNA2}-3`, `${LNA2}-4`, `${LNA2}-5`, `${LNA2}-8`, `${LNA2}-9`, `${id('C12')}-2`);
  P5.push(`${id('L3')}-2`, `${id('R2')}-2`, `${id('C12')}-1`);
  conn(n('ANT'), `${SB}-3`, `${id('P1')}-1`);
  // ----- DC / control -----
  GND.push(...[4, 6, 7, 8, 10, 11, 13, 14, 15, 16, 17].map(q => `${SB}-${q}`));
  GND.push(`${JT}-2`, `${JR}-2`, `${LNA}-3`, `${LNA}-4`, `${LNA}-5`, `${LNA}-8`, `${LNA}-9`, `${PA}-2`,
    `${id('P2')}-1`, `${id('P3')}-1`, ...['C5', 'C6', 'C10'].map(c => `${id(c)}-2`));
  P5.push(`${SB}-1`, `${id('L1')}-2`, `${id('L2')}-2`, `${id('R1')}-2`, ...['C5', 'C6', 'C10'].map(c => `${id(c)}-1`));
  conn(n('LNAVB'), `${LNA}-1`, `${id('R1')}-1`);
  TXEN.push(`${SB}-2`, `${LNA}-6`, `${LNA2}-6`);  // switch VCTL, LNA ~EN (off while transmitting)
  SWEN.push(`${SB}-5`);
}

// ---------- tile services (band between the two rows) ----------
add('Header_2x5', 'J3', 118, TH / 2, 90, 'CTRL: 5V GND TXEN GND SW_EN GND');
add('Header_1x4', 'J4', 142, TH / 2, 90, 'PWR: +5V +5V GND GND (4 A)');
add('C_1206', 'C93', 150, TH / 2 + 4, 0, '22u');      // bulk
add('C_1206', 'C94', 150, TH / 2 - 4, 0, '22u');
['H1', 'H2', 'H3', 'H4'].forEach((h, i) => add('Hole_3.2mm', h, ...[[4, 4], [TW - 4, 4], [4, TH - 4], [TW - 4, TH - 4]][i]));
P5.push('J3-1', 'J4-1', 'J4-2', 'C93-1', 'C94-1');
GND.push('J3-2', 'J3-4', 'J3-6', 'J3-8', 'J3-10', 'J4-3', 'J4-4', 'C93-2', 'C94-2');
TXEN.push('J3-3'); SWEN.push('J3-5');
Object.entries({ GND, '+5V': P5, TXEN, SW_EN: SWEN }).forEach(([k, v]) => conn(k, ...v));
for (const [net, pins] of Object.entries(nets)) B.push(['net', net, ...new Set(pins)]);
// planes: In1 = RF return, B.Cu = reflector; GND pour on F.Cu between the parts
B.push(['zone', 'GND', 'In1.Cu', 0.3, 0.3, TW - 0.3, TH - 0.3].map(String));
B.push(['zone', 'GND', 'B.Cu', 0.3, 0.3, TW - 0.3, TH - 0.3].map(String));
B.push(['zone', 'GND', 'F.Cu', 0.3, 0.3, TW - 0.3, TH - 0.3].map(String));
const batchFile = join(HERE, `${NAME}.batch.json`);
writeFileSync(batchFile, JSON.stringify(B, null, 1));
op('batch', P, batchFile);

const prj = JSON.parse(readFileSync(P, 'utf8'));
for (const L of ['In1.Cu', 'B.Cu']) prj.layers.find(l => l.name === L).type = 'power';
for (const t of prj.traces) t.locked = true;          // hand-drawn RF copper is fixed for the router
writeFileSync(P, JSON.stringify(prj, null, 1));

// ---------- route DC + control (RF is already drawn) ----------
const dsn = join(HERE, `${NAME}.dsn`), ses = join(HERE, `${NAME}.ses`);
op('export-dsn', P, dsn);
const all = prj.nets.map(x => x.name);
const rfNets = all.filter(x => /^(TX[A-D]|RX[A-F]|ANT)\d/.test(x));
const dcNets = all.filter(x => !rfNets.includes(x));
const q = x => (/^[A-Za-z_][\w.]*$/.test(x) ? x : `"${x}"`);
const classes =
  `    (class RF ${rfNets.map(q).join(' ')}\n      (circuit (use_layer F.Cu))\n    )\n` +
  `    (class DC ${dcNets.map(q).join(' ')}\n      (circuit (use_layer F.Cu In2.Cu))\n    )\n`;
writeFileSync(dsn, readFileSync(dsn, 'utf8').replace(/\(network\s*\n/, m => m + classes));
let log;
try { log = execFileSync('node', [ROUTER, dsn, '-ses', ses, '-passes', process.env.ROUTE_PASSES || '30'], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 }); }
catch (e) { log = e.stdout || String(e); }
writeFileSync(join(HERE, 'route.log'), log.replaceAll(HERE.replaceAll('\\', '/'), '.').replaceAll(HERE, '.'));
op('import-ses', P, ses);
console.log(JSON.stringify(op('info', P)).slice(0, 400));
console.log(log.split('\n').filter(l => /Completion|Conflicts|unrouted/i.test(l)).join('\n'));
