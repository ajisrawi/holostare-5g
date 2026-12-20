// HoloStare-D64 radiator sheet: the 8 printed dipoles of one tile, generated with openpcb.
// The sheet (0.508 mm RO4003C, 2 layers) sits on standoffs 16.7 mm above the tile's B.Cu
// reflector. Each dipole is fed at its centre gap by a vertical balun card that plugs into
// the tile (RF pin + 2 GND pins) and into the two plated holes at the dipole's inner ends.
// Dimensions come from rf2/results/best_element.json (EMerge infinite-array optimisation).
//    node build_radiator.mjs
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const OPENPCB = process.env.OPENPCB_HOME || join(HERE, '..', '..', '..', 'openpcb');
const CLI = join(OPENPCB, 'packages/cli/dist/cli/src/openpcb.js');
const KFP = process.env.KICAD_FOOTPRINTS || 'C:/Program Files/KiCad/10.0/share/kicad/footprints';
const NAME = 'HoloStare-D64-radiator';
const P = join(HERE, `${NAME}.openboard.json`);
const op = (...a) => { const o = execFileSync('node', [CLI, ...a.map(String)], { cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 26 }); return o.trim() ? JSON.parse(o.trim().split('\n').pop()) : {}; };

const bestFile = join(HERE, '..', '..', 'rf2', 'results', 'best_element.json');
const E = existsSync(bestFile) ? JSON.parse(readFileSync(bestFile, 'utf8')) : { Ld: 31.01, wd: 15.2, h: 16.74, g: 1.18 };
const TW = 168, TH = 92, AX = 42, AY = 46, TAB = 2.2;   // TAB: balun-card tab hole offset from the gap centre
const f3 = v => (typeof v === "number" ? Number(v.toFixed(3)) : v);

rmSync(P, { force: true });
op('new', P, '--name', NAME, '--layers', 2, '--width', TW, '--height', TH);
op('import-footprint', P, `${KFP}/Connector_Pin.pretty/Pin_D1.0mm_L10.0mm.kicad_mod`);
const B = [];
for (let k = 0; k < 8; k++) {
  const cx = (k % 4) * AX + AX / 2, cy = Math.floor(k / 4) * AY + AY / 2;
  const a = `ARM_A${k}`, b = `ARM_B${k}`;
  // arms along y (E-plane), width wd along x, centre gap g
  B.push(['zone', a, 'F.Cu', cx - E.wd / 2, cy + E.g / 2, cx + E.wd / 2, cy + E.Ld / 2, '--static'].map(f3).map(String));
  B.push(['zone', b, 'F.Cu', cx - E.wd / 2, cy - E.Ld / 2, cx + E.wd / 2, cy - E.g / 2, '--static'].map(f3).map(String));
  B.push(['add', 'Pin_D1.0mm_L10.0mm', `TA${k + 1}`, f3(cx), f3(cy + TAB), '--value', 'balun tab A'].map(String));
  B.push(['add', 'Pin_D1.0mm_L10.0mm', `TB${k + 1}`, f3(cx), f3(cy - TAB), '--value', 'balun tab B'].map(String));
  B.push(['net', a, `TA${k + 1}-1`]);
  B.push(['net', b, `TB${k + 1}-1`]);
}
['H1', 'H2', 'H3', 'H4'].forEach((h, i) => B.push(['add', 'Hole_3.2mm', h, ...[[4, 4], [TW - 4, 4], [4, TH - 4], [TW - 4, TH - 4]][i].map(String)]));
writeFileSync(join(HERE, `${NAME}.batch.json`), JSON.stringify(B, null, 1));
op('batch', P, join(HERE, `${NAME}.batch.json`));
console.log(JSON.stringify(op('info', P)).slice(0, 300));
console.log(JSON.stringify(op('drc', P)).slice(0, 300));
