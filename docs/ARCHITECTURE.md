# Architecture

## Goal

Given one recipe, report the places where following it literally gives a bad result:
undercooked, burnt, pale, tough, or a step that can't be done in the time allowed.
Do this cheaply enough to run on every recipe, and accurately enough that the warnings
are worth reading.

## The fidelity question

Too coarse, like a lookup table of "chicken thighs: 25 min", misses the interactions that
matter: thickness, bacon wraps, a crowded pan, a cold start from the fridge, garlic added
too early. Too fine, like CFD or a full 3D mesh, is slow and needs inputs no recipe gives.

The middle ground: **each ingredient piece is a 1D stack of layers** with a heat source on
each face. Recipes give you about this much information anyway: a thickness, a method and
a temperature. On top of the temperature field, a few **rate integrators** answer the
questions recipes actually fail on.

| Tracker | Model | Catches |
|---|---|---|
| Core temperature | 1D conduction, Robin boundary per face | raw centre, food safety |
| Surface moisture | face pinned at 100 °C until its water reservoir boils off | won't brown, steaming in a crowded pan |
| Browning | Arrhenius-style rate above ~120 °C, integrated over time | pale vs. good crust vs. scorched |
| Burn-sensitive ingredients | same integral, lower threshold, faster rate (garlic, sugar, spices, nuts) | garlic added too early |
| Collagen / starch conversion | time above temperature | tough braise, crunchy rice |
| Carry-over | keep simulating during rest | overshoot after resting |

Shape matters only through the length heat has to travel. A slab uses its thickness; a
cylinder or sphere (sausage, meatball, potato) uses its radius plus a geometry factor. Bone
counts as an insulating core. Cook time scales roughly with the square of that length, so
getting thickness right matters far more than getting conductivity right.

### Worked example: chicken thighs, 200 °C oven

From `cook/thermal.py`, with uncalibrated literature properties:

| Thigh thickness | Bare, core 74 °C | Wrapped in 4 mm bacon |
|---|---|---|
| 15 mm | ~9 min | ~18 min |
| 25 mm | ~18 min | ~29 min |
| 40 mm | ~38 min | ~49 min |

Real recipes say about 20–25 min for boneless thighs and 30–40 min bacon-wrapped, so the
model is in range before any calibration. The bacon result shows why layers matter:
bacon adds thickness (and time grows with thickness squared) and puts a wet, fatty skin
on the outside. Bacon also needs its own surface to dry and crisp. In the model, the bacon on a 25 mm
thigh only dries out at ~20 min and has barely started browning when the chicken reaches
74 °C, so the bacon, not the chicken, sets the cook time. A recipe that gives 20 min for bacon-wrapped thighs fails twice.

## Pipeline

```
recipe text
  └─ parser (LLM + schema) ──► structured recipe
         ingredients: quantity, cut, size, start temperature
         steps: actions with explicit inputs, heat source, duration or end condition
              │
              ├─► cooking simulator ──► per-ingredient state over time ──► food findings
              │      (thermal.py + trackers, one stack per piece)
              │
              └─► kitchen scheduler ──► who is doing what, when ──► timing findings
                     (task-time model: mince, dice, sear, ...; hands vs. heat)
                                │
                          robot check: a model executes each step using only the text,
                          reporting ambiguity ("until golden": which surface?) and
                          missing information (pan size, oven rack position)
              │
              ▼
          report: findings with step references, severity and evidence
```

### Components

- **Parser** (`parse/`). Turns free text into a typed recipe. Uses Claude with a strict
  output schema; anything the parser had to guess (thickness, pan size) is recorded as an
  assumption, so a finding can say "assuming 25 mm thighs".
- **Ingredient database** (`ingredients/`). Composition (water, fat, protein) from USDA
  FoodData Central, mapped to thermal properties with standard composition-based formulas
  (Choi–Okos). Typical piece sizes and burn sensitivity come from here as well.
- **Cooking simulator** (`thermal.py`, `trackers/`). The 1D model above. One method
  preset per heat source (oven, fan oven, pan, grill, deep fry, poach, steam), each a pair
  of boundary conditions. A pan that cools when food goes in is a later refinement.
- **Task-time model** (`tasks/`). How long prep actions take: base time per unit plus
  skill factor, e.g. `mince garlic: 30 s/clove`. Fitted from training recipes that state
  prep times, and from timed reference videos where available.
- **Scheduler** (`schedule/`). Treats the cook's hands as a single resource and heat
  sources as parallel resources. Finds steps that need hands while another step needs
  attention ("stir constantly"), and prep that can't finish before its ingredient is due.
- **Robot check** (`robot/`). An agent that may act only on the recipe text, with a
  simple kitchen API. Every question it has to ask is a clarity finding.
- **Calibration** (`calibrate/`). Fits the free parameters (h per method, surface water,
  browning rates, task times) so that simulated outcomes match what training recipes say
  happens ("bake 25 min until golden" → core done and browning index in the golden band
  at 25 min). Recipes that disagree with the fitted model the most are either wrong or
  reveal a missing mechanism, and both are worth looking at.

## What is deliberately left out (for now)

- 2D/3D geometry, unless a specific failure needs it.
- Moisture transport inside food; only the surface water reservoir is modelled.
- Fat rendering as a heat-transfer change (bacon fat basting the chicken).
- Oven recovery after the door opens; pan cooling when a cold load goes in. Probably the
  first refinement, because crowded pans are a common real failure.

## Future: correction

The same simulator scores candidate edits: move "add garlic" later, extend a time, lower
the heat, cut thinner. A search over small edits, scored by how many findings they
clear, gives suggested fixes.
