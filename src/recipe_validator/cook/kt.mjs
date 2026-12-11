// One cooking scenario on Kitchen Table (vendor/kitchen-table): JSON in on stdin, JSON out.
// Optional piece size: thickness_mm stretches the shape vertically, mass_g scales it across
// (or all over, with no thickness). With minutes, cooks that long; else until safe or max_min.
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
if (s.thickness_mm || s.mass_g) {
  const def = FOODS[s.food], build = def.build;
  const m0 = new World().add(s.food).mass() * 1000;
  def.build = (o) => {
    const spec = build(o);
    const ky = s.thickness_mm ? s.thickness_mm / 1000 / thickness(spec) : Math.cbrt(s.mass_g / m0);
    const kx = s.mass_g ? Math.sqrt(s.mass_g / m0 / ky) : 1;
    const k = [kx, ky, kx], { sdf, mat } = spec;
    return { ...spec, dims: spec.dims.map((d, i) => d * k[i]), cell: spec.cell.map((d, i) => d * k[i]),
      sdf: (x, y, z) => sdf(x / kx, y / ky, z / kx) * Math.min(kx, ky), mat: (x, y, z) => mat(x / kx, y / ky, z / kx) };
  };
}
const W = new World(), p = W.add(s.food), m0 = p.mass(), T = s.temp_c;
let t = 0, safeAt = null;
// Methods: oven (preheated, or cold_start), pot (simmering water), steam (100 % steam oven).
// Steam condensing on food that is below 100 °C transfers heat at least as well as boiling
// water (film condensation h ≈ 5,000–25,000 W/m²K, Incropera), so the surface sits at
// 100 °C either way: a steam oven runs as Kitchen Table's pot at 100 °C (no browning).
if (s.method === 'pot' || s.method === 'steam') { W.pot.hold = s.method === 'steam' ? 100 : T; W.place(p, 'pot'); }
else {
  // CALIBRATE: a cold oven warms from 20 °C at a steady rate; ~15 °C/min is a typical
  // domestic oven reaching 200 °C in 12 min. Measure against real ovens.
  const h = pv(s.fan ? 'h_oven_fan' : 'h_oven_still'), rate = s.heat_c_per_min ?? 15;
  const air = () => (s.cold_start ? Math.min(T, 20 + (rate * t) / 60) : T);
  p.envOverride = () => ({ air: { h, T: air(), Trad: air(), eps: pv('eps_food'), w: 0 }, ins: { h, T: air() } });
}
const end = (s.minutes ?? s.max_min ?? 120) * 60, timeline = [];
const surface = () => p.skinMean(p.grid.brown);
const sample = () => timeline.push({ min: t / 60, coreT: p.grid.core >= 0 ? p.coreT() : null, doneness: p.grid.core >= 0 ? p.doneness() : 'collapsed', browning: surface() });
while (t < end && (s.minutes || !p.safe)) {
  W.tick(1); t++;
  if (p.safe && safeAt === null) safeAt = t / 60;
  if (t % 30 === 0) sample();
}
const last = timeline.at(-1) ?? {};
console.log(JSON.stringify({ minutes: t / 60, safe_at_min: safeAt, coreT: last.coreT ?? p.coreT(), safe: p.def.safe ? p.safe : null,
  doneness: last.doneness ?? p.doneness(), yield: p.mass() / m0, grams: m0 * 1000, timeline }));
