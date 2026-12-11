// One cooking scenario on Kitchen Table (vendor/kitchen-table): JSON in on stdin, JSON out.
// Optional thickness_mm stretches the food's shape vertically to the recipe's size.
import { text } from 'node:stream/consumers';
import { World } from '../../../vendor/kitchen-table/js/sim/world.js';
import { FOODS } from '../../../vendor/kitchen-table/js/sim/foods.js';
import { pv } from '../../../vendor/kitchen-table/js/sim/params.js';

const s = JSON.parse(await text(process.stdin));
// The food's thickest point: the tallest column of its shape, sampled at 0.5 mm.
function thickness({ dims: [X, Y, Z], sdf }) {
  let most = 0;
  for (let x = -X / 2; x <= X / 2; x += 0.002) for (let z = -Z / 2; z <= Z / 2; z += 0.002) {
    let n = 0;
    for (let y = -Y / 2; y <= Y / 2; y += 0.0005) n += sdf(x, y, z) < 0;
    most = Math.max(most, n * 0.0005);
  }
  return most;
}
if (s.thickness_mm) {
  const def = FOODS[s.food], build = def.build;
  def.build = (o) => {
    const spec = build(o), k = s.thickness_mm / 1000 / thickness(spec);
    const { sdf, mat } = spec;
    return { ...spec, dims: [spec.dims[0], spec.dims[1] * k, spec.dims[2]], cell: [spec.cell[0], spec.cell[1] * k, spec.cell[2]],
      sdf: (x, y, z) => sdf(x, y / k, z) * Math.min(1, k), mat: (x, y, z) => mat(x, y / k, z) };
  };
}
const W = new World(), p = W.add(s.food), m0 = p.mass(), T = s.temp_c;
if (s.method === 'pot') { W.pot.hold = T; W.place(p, 'pot'); }
else { const h = pv(s.fan ? 'h_oven_fan' : 'h_oven_still'); p.envOverride = () => ({ air: { h, T, Trad: T, eps: pv('eps_food'), w: 0 }, ins: { h, T } }); }
let t = 0;
while (!p.safe && t < (s.max_min ?? 120) * 60) { W.tick(1); t++; }
console.log(JSON.stringify({ minutes: t / 60, coreT: p.coreT(), safe: p.safe, doneness: p.doneness(), yield: p.mass() / m0, grams: m0 * 1000 }));
