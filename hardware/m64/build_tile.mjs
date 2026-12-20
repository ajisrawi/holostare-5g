// HoloStare-M64 tile: 8 complete radio channels (one per antenna element) + 1:8 Wilkinson
// beam-forming network, generated with the openpcb CLI.  Eight identical tiles make the
// 64-element (8 x 8) n78 active phased array.   Run:  node build_tile.mjs
//
// Board 168 x 92 mm, 4 layers (stack: F.Cu | 0.254 RO4350B | In1 | FR-4 core | In2 | prepreg | B.Cu)
//   F.Cu   all parts + 50 ohm microstrip RF (0.47 mm) + GND pour
//   In1.Cu solid GND = RF return plane under the microstrip
//   In2.Cu control + power routing (+5 V, -5 V, shift-register bus, TXEN)
//   B.Cu   solid GND = the antenna reflector (the dipoles stand 16.7 mm in front of it)
//
// Per channel (cell 42 x 46 mm, element feed pin at the cell centre):
//   common RF -> HMC648A 6-bit phase shifter -> HMC849A T/R switch A
//       TX: -> DC block -> GVA-84 PA -> DC block -> HMC849A switch B -> antenna
//       RX: antenna -> switch B -> DC block -> QPL9547 LNA -> DC block -> switch A
//   74HCT595 per channel (TTL-level inputs: driven from a 3.3 V Pico while powered from 5 V): 6 phase bits + channel mute;  all 8 registers daisy-chained.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const OPENPCB = process.env.OPENPCB_HOME || join(HERE, '..', '..', '..', 'openpcb');
const CLI = join(OPENPCB, 'packages/cli/dist/cli/src/openpcb.js');
const ROUTER = join(OPENPCB, 'packages/router/dist/cli.js');
const KFP = process.env.KICAD_FOOTPRINTS || 'C:/Program Files/KiCad/10.0/share/kicad/footprints';
const NAME = 'HoloStare-M64-tile';
const P = join(HERE, `${NAME}.openboard.json`);

function op(...args) {
  const out = execFileSync('node', [CLI, ...args.map(String)], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 });
  return out.trim() ? JSON.parse(out.trim().split('\n').pop()) : {};
}
const f2 = v => Number(v.toFixed(3));

// ---------- board + footprints ----------
const TW = 168, TH = 92, AX = 42, AY = 46;          // tile and lattice (mm): 4 x 2 cells
const W50 = 0.47, W70 = 0.26, NECK = 0.30;           // 50 / 70.7 ohm on 0.254 mm RO4350B; pad neck-down
const LQ = 12.8;                                     // lambda_g / 4 at 3.55 GHz for the 70.7 ohm arms
const FP = {
  QFN28: 'Package_DFN_QFN.pretty/QFN-28-1EP_6x6mm_P0.65mm_EP4.25x4.25mm',
  LFCSP16: 'Package_CSP.pretty/LFCSP-16-1EP_4x4mm_P0.65mm_EP2.4x2.4mm',
  DFN8: 'Package_DFN_QFN.pretty/DFN-8-1EP_2x2mm_P0.5mm_EP0.8x1.6mm',
  SOT89: 'Package_TO_SOT_SMD.pretty/SOT-89-3',
  SOT235: 'Package_TO_SOT_SMD.pretty/SOT-23-5',
  SMA: 'Connector_Coaxial.pretty/SMA_Amphenol_132289_EdgeMount',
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

// ---------- 1:8 Wilkinson tree (H-tree, all eight paths equal length) ----------
// ring Wilkinson: two 70.7 ohm lambda/4 arcs; outputs 1.02 mm apart carry the 100 ohm 0402 resistor
let r = LQ / Math.PI, dl = 0;
for (let i = 0; i < 20; i++) { dl = Math.asin(0.51 / r); r = LQ / (Math.PI - dl); }
let nRes = 0;
function wilkinson(net, J, d, p) {          // J: input point, d: input direction, p: output A direction
  const C = [J[0] + r * d[0], J[1] + r * d[1]];
  const arc = sgn => {
    const pts = [];
    for (let i = 0; i <= 24; i++) {
      const ph = (Math.PI - dl) * i / 24;
      pts.push([C[0] + r * (-d[0] * Math.cos(ph) + sgn * p[0] * Math.sin(ph)), C[1] + r * (-d[1] * Math.cos(ph) + sgn * p[1] * Math.sin(ph))]);
    }
    return pts;
  };
  const A = arc(1), Bp = arc(-1);
  trace(net, W70, A); trace(net, W70, Bp);
  const EA = A[A.length - 1], EB = Bp[Bp.length - 1];
  const ref = `RW${++nRes}`;
  add('R0402', ref, (EA[0] + EB[0]) / 2, (EA[1] + EB[1]) / 2, p[0] !== 0 ? 0 : 90, '100R');
  // pad1 sits at -0.51 along the resistor axis: tie the pads to the arm ends they touch
  const p1 = pad(ref, 1);
  const nearA = Math.hypot(p1[0] - EA[0], p1[1] - EA[1]) < 0.1;
  conn(net, `${ref}-1`, `${ref}-2`);
  return { EA, EB, nearA };
}
const RFC = 'RF_COM';
const sma = { x: 2.54, y: TH / 2 };
add('SMA', 'J1', sma.x, sma.y, 0, 'SMA common RF (to TRX)');
conn(RFC, 'J1-1'); conn('GND', 'J1-2');
const leaves = [];                           // [x, y, row]
{
  const x1 = 84 - r * (1 + Math.cos(dl));
  rf(RFC, [pad('J1', 1), [x1, TH / 2]]);
  const L1 = wilkinson(RFC, [x1, TH / 2], [1, 0], [0, -1]);           // A: up (top row), B: down
  for (const [E, row] of [[L1.EA, 0], [L1.EB, 1]]) {
    const s = row === 0 ? -1 : 1;                                       // direction away from centre
    const yRow = row === 0 ? 1.5 : TH - 1.5;
    const yJ2 = yRow - s * r * (1 + Math.cos(dl));
    rf(RFC, [E, [E[0], yJ2]]);
    const L2 = wilkinson(RFC, [E[0], yJ2], [0, s], [-1, 0]);           // A: left half, B: right half
    for (const [E2, half] of [[L2.EA, 0], [L2.EB, 1]]) {
      const xJ3 = half === 0 ? 42 : 126;
      const yJ3 = yRow - s * 1.5;
      rf(RFC, [E2, [xJ3, E2[1]], [xJ3, yJ3]]);
      const L3 = wilkinson(RFC, [xJ3, yJ3], [0, -s], [1, 0]);
      for (const E3 of [L3.EA, L3.EB]) {
        const xc = E3[0] > xJ3 ? xJ3 + 21 : xJ3 - 21;
        rf(RFC, [E3, [xc, E3[1]]]);
        leaves.push([xc, E3[1], row]);
      }
    }
  }
}

// ---------- the 8 channels ----------
// cell-local frame (u right, v down) of a top-row cell; bottom-row cells are the same layout
// turned 180 deg about the cell centre so their RF input faces the tree at the tile edge.
const QPIN = { QA: 15, QB: 1, QC: 2, QD: 3, QE: 4, QF: 5, QG: 6, QH: 7 };
const PSBIT = [28, 27, 26, 24, 23, 22];      // HMC648A BIT1 (5.625 deg) .. BIT6 (180 deg)
let serIn = 'J2-3';
const P5 = [], GND = [], VNEG = [], TXEN = [], TXEN_N = [], SRCLK = [], RCLK = [];
for (let k = 0; k < 8; k++) {
  const col = k % 4, row = Math.floor(k / 4);
  const ox = col * AX, oy = row * AY;
  const X = (u, v) => row === 0 ? [ox + u, oy + v] : [ox + AX - u, oy + AY - v];
  const RO = rot => row === 0 ? rot : rot + 180;
  const put = (fpKey, ref, u, v, rot, val) => { const [x, y] = X(u, v); add(fpKey, ref, x, y, RO(rot), val); };
  const n = s => `${s}${k}`;
  const id = s => s.replace(/\d+$/, d => String((k + 1) * 100 + Number(d)));   // C3 of channel 2 -> C203
  const PS = id('U1'), SA = id('U2'), SB = id('U3'), LNA = id('U4'), PA = id('U5'), SR = id('U6');
  // ----- placement (positions in mm, cell-local) -----
  put('QFN28', PS, 6.65, 18.5, 90, 'HMC648ALP6E');
  put('LFCSP16', SA, 5.67, 26.0, 90, 'HMC849ALP4CE');
  put('LFCSP16', SB, 16.5, 22.67, 180, 'HMC849ALP4CE');
  put('DFN8', LNA, 10.25, 25.5, 90, 'QPL9547');
  put('SOT89', PA, 9.0, 36.0, 90, 'GVA-84+');
  put('SOIC-16', SR, 31.0, 36.0, 0, '74HCT595');
  put('C0402', id('C1'), 4.70, 31.0, 90, '10p');    // TX DC blocks
  put('C0402', id('C2'), 13.0, 29.0, 90, '10p');
  put('C0402', id('C3'), 10.0, 23.0, 90, '10p');    // RX DC blocks
  put('C0402', id('C4'), 10.0, 29.2, 90, '10p');
  put('L0402', id('L1'), 14.5, 31.0, 0, '22n');     // PA collector choke
  put('L0402', id('L2'), 11.6, 28.61, 90, '22n');   // LNA drain choke
  put('C0402', id('C5'), 16.6, 31.0, 0, '100n');    // PA supply decoupling
  put('C0402', id('C6'), 12.0, 30.9, 90, '100n');   // LNA supply decoupling
  put('C0402', id('C7'), 3.0, 14.2, 0, '100n');     // PS Vdd
  put('C0402', id('C8'), 1.6, 18.5, 90, '100n');    // PS Vss
  put('C0402', id('C9'), 2.0, 22.8, 0, '100n');     // switch A Vdd
  put('C0402', id('C10'), 19.6, 20.6, 0, '100n');   // switch B Vdd
  put('C0402', id('C11'), 31.0, 31.0, 0, '100n');   // 74HCT595
  put('R0402', id('R1'), 8.3, 23.2, 0, '0R');       // LNA Vb (bias enable) -> +5 V
  put('PIN', id('P1'), 21.0, 23.0, 0, 'feed: balun card RF');
  put('PIN', id('P2'), 21.0, 17.5, 0, 'feed: balun card GND');
  put('PIN', id('P3'), 21.0, 28.5, 0, 'feed: balun card GND');
  // ----- RF copper -----
  const [lx, ly] = leaves.find(L => Math.abs(L[0] - X(21, 0)[0]) < 0.6 && L[2] === row);
  rf(RFC, [[lx, ly], X(21, 13.5), X(6, 13.5), pad(PS, 3)], { neckB: true });
  rf(n('RF_PSO'), [pad(PS, 19), pad(SA, 3)], { neckA: true, neckB: true });
  rf(n('TXA'), [pad(SA, 12), pad(id('C1'), 1)], { neckA: true });
  rf(n('TXB'), [pad(id('C1'), 2), X(4.70, 32.5), X(7.5, 32.5), pad(PA, 1)]);
  rf(n('TXC'), [pad(PA, 3), X(10.5, 32.5), X(13, 32.5), pad(id('C2'), 2)]);
  rf(n('TXC'), [X(13, 31.0), pad(id('L1'), 1)]);
  rf(n('TXD'), [pad(id('C2'), 1), X(13, 23.64), pad(SB, 9)], { neckB: true });
  rf(n('RXA'), [pad(SB, 12), X(10, 21.70), pad(id('C3'), 1)], { neckA: true });
  rf(n('RXB'), [pad(id('C3'), 2), pad(LNA, 2)], { neckB: true });
  rf(n('RXC'), [pad(LNA, 7), pad(id('C4'), 1)], { neckA: true });
  rf(n('RXC'), [X(10, 28.1), pad(id('L2'), 1)]);
  rf(n('RXD'), [pad(id('C4'), 2), X(10, 30.6), X(6.64, 30.6), pad(SA, 9)], { neckB: true });
  // escape the two T/R control pins that sit inside the RF copper: short stub + via to In2
  const esc = (pts, via) => { B.push(['trace', 'TXEN', 'F.Cu', 0.2, ...pts.flat().map(f2)].map(String)); B.push(['via', 'TXEN', ...via.map(f2)].map(String)); };
  esc([pad(LNA, 6), X(10.5, 27.2), X(11.1, 27.45)], X(11.1, 27.45));
  esc([pad(SB, 2), X(19.35, 22.34)], X(19.35, 22.34));
  rf(n('ANT'), [pad(SB, 3), pad(id('P1'), 1)], { neckA: true });
  conn(RFC, `${PS}-3`);
  conn(n('RF_PSO'), `${PS}-19`, `${SA}-3`);
  conn(n('TXA'), `${SA}-12`, `${id('C1')}-1`);
  conn(n('TXB'), `${id('C1')}-2`, `${PA}-1`);
  conn(n('TXC'), `${PA}-3`, `${id('C2')}-2`, `${id('L1')}-1`);
  conn(n('TXD'), `${id('C2')}-1`, `${SB}-9`);
  conn(n('RXA'), `${SB}-12`, `${id('C3')}-1`);
  conn(n('RXB'), `${id('C3')}-2`, `${LNA}-2`);
  conn(n('RXC'), `${LNA}-7`, `${id('C4')}-1`, `${id('L2')}-1`);
  conn(n('RXD'), `${id('C4')}-2`, `${SA}-9`);
  conn(n('ANT'), `${SB}-3`, `${id('P1')}-1`);
  // ----- DC / control -----
  GND.push(`${PS}-2`, `${PS}-20`, `${PS}-21`, `${PS}-29`, ...[4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18].map(q => `${PS}-${q}`));
  for (const S of [SA, SB]) GND.push(...[4, 6, 7, 8, 10, 11, 13, 14, 15, 16, 17].map(q => `${S}-${q}`));
  GND.push(`${LNA}-3`, `${LNA}-4`, `${LNA}-5`, `${LNA}-8`, `${LNA}-9`, `${PA}-2`, `${SR}-8`, `${SR}-13`,
    `${id('P2')}-1`, `${id('P3')}-1`, ...['C5', 'C6', 'C7', 'C8', 'C9', 'C10', 'C11'].map(c => `${id(c)}-2`));
  P5.push(`${PS}-1`, `${SA}-1`, `${SB}-1`, `${SR}-16`, `${SR}-10`, `${id('L1')}-2`, `${id('L2')}-2`, `${id('R1')}-2`,
    ...['C5', 'C6', 'C7', 'C9', 'C10', 'C11'].map(c => `${id(c)}-1`));
  VNEG.push(`${PS}-25`, `${id('C8')}-1`);
  conn(n('LNAVB'), `${LNA}-1`, `${id('R1')}-1`);
  TXEN.push(`${SB}-2`, `${LNA}-6`);              // switch B VCTL, LNA ~EN (off while transmitting)
  TXEN_N.push(`${SA}-2`);                        // switch A VCTL (TX throw is RF2 on A, RF1 on B)
  SRCLK.push(`${SR}-11`); RCLK.push(`${SR}-12`);
  conn(n('SER'), serIn, `${SR}-14`); serIn = `${SR}-9`;
  ['QA', 'QB', 'QC', 'QD', 'QE', 'QF'].forEach((q, b) => conn(n(`PH${b + 1}_`), `${SR}-${QPIN[q]}`, `${PS}-${PSBIT[b]}`));
  conn(n('MUTE'), `${SR}-${QPIN.QG}`, `${SA}-5`, `${SB}-5`);
}
conn('SER_OUT', serIn, 'J2-9');

// ---------- tile services (band between the two rows) ----------
add('Header_2x5', 'J2', 118, TH / 2, 90, 'CTRL: 5V GND SER SRCLK RCLK TXEN TXEN_N SEROUT');
add('Header_1x4', 'J3', 142, TH / 2, 90, 'PWR: +5V +5V GND GND (4 A)');
add('SOT235', 'U9', 100, TH / 2, 0, 'TPS60403DBV (-5 V)');
add('C0402', 'C90', 97.2, TH / 2 - 1.6, 0, '1u');     // flying
add('C0402', 'C91', 97.2, TH / 2 + 1.6, 0, '1u');     // input
add('C0402', 'C92', 103.0, TH / 2 + 1.6, 0, '1u');    // output
add('C_1206', 'C93', 150, TH / 2 + 4, 0, '22u');      // bulk
add('C_1206', 'C94', 150, TH / 2 - 4, 0, '22u');
['H1', 'H2', 'H3', 'H4'].forEach((h, i) => add('Hole_3.2mm', h, ...[[4, 4], [TW - 4, 4], [4, TH - 4], [TW - 4, TH - 4]][i]));
P5.push('J2-1', 'J3-1', 'J3-2', 'U9-2', 'C91-1', 'C93-1', 'C94-1');
GND.push('J2-2', 'J2-4', 'J2-10', 'J3-3', 'J3-4', 'U9-4', 'C91-2', 'C92-2', 'C93-2', 'C94-2');
VNEG.push('U9-1', 'C92-1');
conn('CFLYP', 'U9-5', 'C90-1'); conn('CFLYN', 'U9-3', 'C90-2');
SRCLK.push('J2-5'); RCLK.push('J2-6'); TXEN.push('J2-7'); TXEN_N.push('J2-8');
Object.entries({ GND, '+5V': P5, '-5V': VNEG, TXEN, TXEN_N, SRCLK, RCLK }).forEach(([k, v]) => conn(k, ...v));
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
const rfNets = all.filter(x => /^(RF_|TX[A-D]|RX[A-D]|ANT)/.test(x));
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
