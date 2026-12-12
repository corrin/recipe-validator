// One cooking scenario on Kitchen Table (vendor/kitchen-table): JSON in on stdin, JSON out.
// {food, mass_g?, thickness_mm?, method: oven|pot, temp_c, cold_start?,
//  oven?: {model, mode, humidity} (Kitchen Table's OVENS),
//  minutes | max_min, rest_min?}. With minutes, cooks that long; else until safe or max_min.
// rest_min: then out onto a board on the bench for that long (carry-over cooking).
// Doneness (at the centre, and by depth: Piece.donenessProfile), surface temperature and the water
// kept in the outer 2 mm are sampled every 30 s.
import { text } from 'node:stream/consumers';
import { World } from '../../../vendor/kitchen-table/js/sim/world.js';

const s = JSON.parse(await text(process.stdin));
const W = new World();
const p = W.add(s.food, { mass: (s.mass_g ?? 0) / 1000, thickness: (s.thickness_mm ?? 0) / 1000 });
const m0 = p.mass();
if (s.method === 'pot') { W.pot.hold = s.temp_c; W.place(p, 'pot'); }
else { W.oven.start(s.temp_c, { ...s.oven, preheated: !s.cold_start }); W.place(p, 'oven'); }
const end = (s.minutes ?? s.max_min ?? 120) * 60, timeline = [];
let t = 0, safeAt = null;
const whole = () => p.grid.core >= 0;
const sample = (phase) => timeline.push({ min: t / 60, phase, coreT: whole() ? p.coreT() : null, surfaceT: p.surfaceT(),
  doneness: whole() ? p.doneness() : 'collapsed', browning: p.skinMean(p.grid.brown),
  profile: p.donenessProfile(), water_outer_2mm: p.waterKept(0.002).outer });
while (t < end && (s.minutes || !p.safe)) {
  W.tick(1); t++;
  if (p.safe && safeAt === null) safeAt = t / 60;
  if (t % 30 === 0) sample('cook');
}
if (s.rest_min) {
  W.place(p, 'board');
  const stop = t + s.rest_min * 60;
  while (t < stop) { W.tick(1); t++; if (t % 30 === 0) sample('rest'); }
}
console.log(JSON.stringify({ minutes: t / 60, safe_at_min: safeAt, coreT: whole() ? p.coreT() : null, safe: p.def.safe ? p.safe : null,
  doneness: whole() ? p.doneness() : 'collapsed', yield: p.mass() / m0, grams: m0 * 1000, timeline }));
