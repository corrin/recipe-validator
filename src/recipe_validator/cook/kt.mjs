// One cooking scenario on Kitchen Table (vendor/kitchen-table): JSON in on stdin, JSON out.
import { text } from 'node:stream/consumers';
import { World } from '../../../vendor/kitchen-table/js/sim/world.js';
import { pv } from '../../../vendor/kitchen-table/js/sim/params.js';

const s = JSON.parse(await text(process.stdin));
const W = new World(), p = W.add(s.food), m0 = p.mass(), T = s.temp_c;
if (s.method === 'pot') { W.pot.hold = T; W.place(p, 'pot'); }
else { const h = pv(s.fan ? 'h_oven_fan' : 'h_oven_still'); p.envOverride = () => ({ air: { h, T, Trad: T, eps: pv('eps_food'), w: 0 }, ins: { h, T } }); }
let t = 0;
while (!p.safe && t < (s.max_min ?? 120) * 60) { W.tick(1); t++; }
console.log(JSON.stringify({ minutes: t / 60, coreT: p.coreT(), safe: p.safe, doneness: p.doneness(), yield: p.mass() / m0 }));
