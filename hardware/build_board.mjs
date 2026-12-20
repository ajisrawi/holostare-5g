// HoloStare-FR1: builds the 3.5 GHz (5G NR band n78) reconfigurable holographic
// surface PCB with the openpcb CLI. Run:  node build_board.mjs
//
// Board: 4 layers, 364 x 336 mm
//   F.Cu   8x8 reflective unit cells (patch + grounded stub + PIN diode)
//   In1.Cu kept empty under the array (only control routing in the left margin)
//   In2.Cu solid GND plane = the reflector ground (3.0 mm F4B core below the patches)
//   B.Cu   control electronics: 8x 74HC595, 64 bias resistors, LDO, header
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, rmSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
// Set OPENPCB_HOME to your openpcb checkout (the folder holding packages/cli and packages/router).
const OPENPCB = process.env.OPENPCB_HOME || join(HERE, '..', '..', 'openpcb');
const CLI = join(OPENPCB, 'packages/cli/dist/cli/src/openpcb.js');
const KFP = process.env.KICAD_FOOTPRINTS || 'C:/Program Files/KiCad/10.0/share/kicad/footprints';
const P = join(HERE, 'HoloStare-FR1.openboard.json');

function op(...args) {
  const out = execFileSync('node', [CLI, ...args.map(String)], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 });
  return out.trim() ? JSON.parse(out.trim().split('\n').pop()) : {};
}

// ---------- geometry (mm) ----------
const ROWS = 8, COLS = 8, PITCH = 40;          // 40 mm = 0.47 lambda at 3.5 GHz
const X0 = 34, Y0 = 8;                          // array origin (left margin holds the drivers)
const W = X0 + COLS * PITCH + 10, H = Y0 + ROWS * PITCH + 8;
// unit cell, relative to the cell's top-left corner
const CELL = {
  // FDTD-tuned (rf/opt_cell.py) for a 3.0 mm low-loss core (F4B er 2.65) between F.Cu and In2:
  // 168 deg ON/OFF contrast at 3.5 GHz, |Gamma| >= -2.3 dB across n78
  stub:  { x1: 6,  y1: 2, x2: 9,  y2: 38 },     // grounded strip, 3 x 36 mm
  patch: { x1: 10, y1: 2, x2: 34, y2: 38 },     // resonant length 24 mm (x), width 36 mm (y)
  diode: { x: 9.5, y: 20 },                     // bridges the 1 mm gap at the radiating edge
  gndVias: [[7.5, 5], [7.5, 35]],
  biasVia: [22, 20],                            // patch centre = RF null, safe DC feed point
  res: { x: 22, y: 24.5, rot: 90 },             // bias resistor on B.Cu next to the via
};

rmSync(P, { force: true });
op('new', P, '--name', 'HoloStare-FR1', '--layers', 4, '--width', W, '--height', H);
op('import-footprint', P, `${KFP}/Diode_SMD.pretty/D_SOD-523.kicad_mod`);
op('import-footprint', P, `${KFP}/Resistor_SMD.pretty/R_0402_1005Metric.kicad_mod`);

const B = [];
B.push(['rules', '--width', '0.25', '--clearance', '0.25', '--via', '0.6', '--drill', '0.3']);

// ---------- control electronics (left margin, bottom side) ----------
B.push(['add', 'Header_2x5', 'J1', '12', '16', '--side', 'back', '--value', 'CTRL: 5V SER SRCLK RCLK OE']);
B.push(['add', 'SOT-23', 'U9', '24', '12', '--side', 'back', '--value', 'MCP1700T-3302E/TT']);
B.push(['add', 'C_1206', 'C17', '24', '18', '--side', 'back', '--value', '10u']);
B.push(['add', 'C_1206', 'C18', '24', '6', '--side', 'back', '--value', '10u']);
const gnd = ['J1-2', 'J1-4', 'J1-6', 'J1-8', 'J1-10', 'U9-1', 'C17-2', 'C18-2'];
const v33 = ['U9-2', 'C17-1'];
const v5 = ['J1-1', 'U9-3', 'C18-1'];
const nets = { SRCLK: ['J1-5'], RCLK: ['J1-7'], OE_N: ['J1-9'] };
let serIn = 'J1-3';
const QPIN = [15, 1, 2, 3, 4, 5, 6, 7];          // 74HC595 Q0..Q7

for (let r = 0; r < ROWS; r++) {
  const u = `U${r + 1}`, c = `C${r + 1}`, cy = Y0 + r * PITCH;
  const uy = r === 0 ? cy + 26 : cy + 20;        // row 0 shares the margin with J1/U9
  B.push(['add', 'SOIC-16', u, '16', String(uy), '--rot', '90', '--side', 'back', '--value', '74HC595D']);
  B.push(['add', 'C_0402', c, '23', String(uy - 6), '--side', 'back', '--value', '100n']);
  v33.push(`${u}-16`, `${u}-10`, `${c}-1`);
  gnd.push(`${u}-8`, `${c}-2`);
  nets.SRCLK.push(`${u}-11`); nets.RCLK.push(`${u}-12`); nets.OE_N.push(`${u}-13`);
  B.push(['net', `SER${r}`, serIn, `${u}-14`]);
  serIn = `${u}-9`;                               // Q7' -> next register
  for (let col = 0; col < COLS; col++) {
    const cx = X0 + col * PITCH, id = `${r}_${col}`;
    const d = `D${r * COLS + col + 1}`, rr = `R${r * COLS + col + 1}`;
    B.push(['add', 'D_SOD-523', d, String(cx + CELL.diode.x), String(cy + CELL.diode.y), '--value', 'SMP1345-079LF']);
    B.push(['add', 'R_0402_1005Metric', rr, String(cx + CELL.res.x), String(cy + CELL.res.y), '--rot', String(CELL.res.rot), '--side', 'back', '--value', '1k']);
    // D pad1 = cathode -> grounded stub, pad2 = anode -> patch
    gnd.push(`${d}-1`);
    B.push(['net', `CELL${id}`, `${d}-2`, `${rr}-1`]);
    B.push(['net', `Q${id}`, `${rr}-2`, `${u}-${QPIN[col]}`]);
    const s = CELL.stub, p = CELL.patch;
    B.push(['zone', `CELL${id}`, 'F.Cu', cx + p.x1, cy + p.y1, cx + p.x2, cy + p.y2, '--static'].map(String));
    B.push(['zone', 'GND', 'F.Cu', cx + s.x1, cy + s.y1, cx + s.x2, cy + s.y2, '--static'].map(String));
    B.push(['via', `CELL${id}`, String(cx + CELL.biasVia[0]), String(cy + CELL.biasVia[1])]);
    for (const [gx, gy] of CELL.gndVias) B.push(['via', 'GND', String(cx + gx), String(cy + gy)]);
    // short RF ground for the diode cathode, and anode -> bias via, both inside their own copper
    const dx = cx + CELL.diode.x, dy = cy + CELL.diode.y;
    B.push(['via', 'GND', String(cx + 7.5), String(dy)]);
    B.push(['trace', 'GND', 'F.Cu', '0.5', String(dx - 0.7), String(dy), String(cx + 7.5), String(dy)]);
    B.push(['trace', `CELL${id}`, 'F.Cu', '0.5', String(dx + 0.7), String(dy), String(cx + CELL.biasVia[0]), String(cy + CELL.biasVia[1])]);
  }
}
['H1', 'H2', 'H3', 'H4'].forEach((h, i) => {
  const [x, y] = [[4.5, 4.5], [W - 4.5, 4.5], [4.5, H - 4.5], [W - 4.5, H - 4.5]][i];
  B.push(['add', 'Hole_3.2mm', h, String(x), String(y)]);
});
B.push(['net', 'GND', ...gnd]);
B.push(['net', '+3V3', ...v33]);
B.push(['net', '+5V', ...v5]);
for (const [n, pins] of Object.entries(nets)) B.push(['net', n, ...pins]);
B.push(['zone', 'GND', 'In2.Cu', '0.5', '0.5', String(W - 0.5), String(H - 0.5)]);
// header GND pins: tie the column together and drop a plane via
B.push(['trace', 'GND', 'B.Cu', '0.4', '10.73', '10.92', '10.73', '21.08', '8', '21.08']);
B.push(['via', 'GND', '8', '21.08']);
const batchFile = join(HERE, 'HoloStare-FR1.batch.json');
writeFileSync(batchFile, JSON.stringify(B, null, 1));
op('batch', P, batchFile);

// In2 = reflector ground plane (power layer, not routed).
const prj = JSON.parse(readFileSync(P, 'utf8'));
prj.layers.find(l => l.name === 'In2.Cu').type = 'power';
// nothing may run on In1 between the patches and their ground plane
prj.keepouts.push({ id: prj.nextId++, layer: 'In1.Cu', kind: 'wire_keepout', rect: { x1: X0 + 1, y1: 0, x2: W, y2: H } });
// the router does not see J1's through-hole pads on In1: keep In1 wires away from them
prj.keepouts.push({ id: prj.nextId++, layer: 'In1.Cu', kind: 'wire_keepout', rect: { x1: 8.5, y1: 8.5, x2: 15.5, y2: 23.5 } });
writeFileSync(P, JSON.stringify(prj, null, 1));

// ---------- route ----------
// openpcb does not write net classes into the DSN, so add SPECCTRA use_layer classes:
// F.Cu carries only the fixed RF copper; array nets route on B.Cu only; the control
// bus in the left margin may also use In1.
const dsn = join(HERE, 'HoloStare-FR1.dsn'), ses = join(HERE, 'HoloStare-FR1.ses');
op('export-dsn', P, dsn);
const allNets = JSON.parse(readFileSync(P, 'utf8')).nets.map(n => n.name);
const back = allNets.filter(n => /^CELL/.test(n) || n === 'GND');
const ctrl = allNets.filter(n => !back.includes(n));
const q = n => (/^[A-Za-z_][\w.]*$/.test(n) ? n : `"${n}"`);
const classes =
  `    (class ARRAY ${back.map(q).join(' ')}\n      (circuit (use_layer B.Cu))\n    )\n` +
  `    (class CTRL ${ctrl.map(q).join(' ')}\n      (circuit (use_layer In1.Cu B.Cu))\n    )\n`;
writeFileSync(dsn, readFileSync(dsn, 'utf8').replace(/\(network\s*\n/, m => m + classes));
const ROUTER = join(OPENPCB, 'packages/router/dist/cli.js');
let log;
try { log = execFileSync('node', [ROUTER, dsn, '-ses', ses], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 }); }
catch (e) { log = e.stdout; }   // exit 1 = not 100 % routed; keep the best session
writeFileSync(join(HERE, 'route.log'), log);
op('import-ses', P, ses);

console.log(JSON.stringify(op('info', P)).slice(0, 300));
console.log(log.split('\n').filter(l => /Completion|Conflicts/.test(l)).join('\n'));
