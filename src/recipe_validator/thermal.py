"""1D heat-conduction model of a piece of food.

The food is a stack of layers (e.g. bacon | chicken | bacon), heated from
the bottom and/or top. Each outer face starts wet: while it still holds
surface water it cannot rise above ~100 °C, and extra heat boils water off
instead. Once a face is dry it can climb toward the heat source, which is
when browning (and burning) starts.

This is deliberately the "cheapest model that gets the failure modes right":
conduction, a wet-surface plateau, and simple rate integrals. Material
constants are literature ballpark values; `surface_water_kg_m2` and the
browning rate are placeholders that the training recipes will calibrate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

LATENT_HEAT_J_KG = 2.26e6
BOILING_C = 100.0


@dataclass(frozen=True)
class Material:
    name: str
    conductivity_w_mk: float
    density_kg_m3: float
    specific_heat_j_kgk: float
    # Water available at an exposed face before it can dry and brown.
    # Placeholder value; calibrate against recipes' stated browning times.
    surface_water_kg_m2: float = 0.4

    @property
    def volumetric_heat_j_m3k(self) -> float:
        return self.density_kg_m3 * self.specific_heat_j_kgk


CHICKEN_THIGH = Material("chicken thigh", 0.45, 1050, 3500)
BACON = Material("bacon", 0.25, 950, 2500, surface_water_kg_m2=0.25)


@dataclass(frozen=True)
class Layer:
    material: Material
    thickness_mm: float


@dataclass(frozen=True)
class Boundary:
    """Heat source on one face: its temperature and heat-transfer coefficient.

    Rough h values (W/m²K): still oven air incl. radiation ~25-35,
    fan oven ~40-60, hot pan contact ~300-600, boiling water ~1000+,
    open kitchen air ~8-12.
    """

    temp_c: float
    h_w_m2k: float


def oven(temp_c: float, fan: bool = False) -> tuple[Boundary, Boundary]:
    h = 50.0 if fan else 30.0
    return Boundary(temp_c, h), Boundary(temp_c, h)


def pan(pan_temp_c: float, air_temp_c: float = 25.0) -> tuple[Boundary, Boundary]:
    return Boundary(pan_temp_c, 400.0), Boundary(air_temp_c, 10.0)


@dataclass
class CookResult:
    minutes: float
    reached_target: bool
    core_temp_c: float
    surface_temp_c: tuple[float, float]  # (bottom, top)
    surface_dry_at_min: tuple[float | None, float | None]
    browning_index: tuple[float, float]  # equivalent minutes at 150 °C
    history: list[tuple[float, float]] = field(default_factory=list)  # (min, core °C)


def browning_rate(surface_c: np.ndarray) -> np.ndarray:
    """Relative Maillard rate: 1.0 at 150 °C, doubling every 10 °C, ~0 below 120 °C."""
    rate = 2.0 ** ((surface_c - 150.0) / 10.0)
    return np.where(surface_c > 120.0, rate, 0.0)


def simulate(
    layers: list[Layer],
    heat: tuple[Boundary, Boundary],
    start_temp_c: float = 4.0,
    core_target_c: float | None = 74.0,
    max_minutes: float = 240.0,
    cell_mm: float = 0.25,
    record_every_s: float = 30.0,
) -> CookResult:
    """Cook until the coldest point reaches `core_target_c` (or `max_minutes`).

    Pass `core_target_c=None` to run for exactly `max_minutes`.
    `layers` and `heat` are both ordered bottom to top.
    """
    dx = cell_mm / 1000.0
    k_cells, c_cells, layer_of = [], [], []
    for i, layer in enumerate(layers):
        n = max(1, round(layer.thickness_mm / cell_mm))
        k_cells += [layer.material.conductivity_w_mk] * n
        c_cells += [layer.material.volumetric_heat_j_m3k] * n
        layer_of += [i] * n
    k = np.array(k_cells)
    c = np.array(c_cells)
    temp = np.full(len(k), float(start_temp_c))
    k_face = 2 * k[:-1] * k[1:] / (k[:-1] + k[1:])  # harmonic mean between cells

    surface_water = np.array(
        [layers[0].material.surface_water_kg_m2, layers[-1].material.surface_water_kg_m2]
    )
    env_temp = np.array([heat[0].temp_c, heat[1].temp_c])
    env_h = np.array([heat[0].h_w_m2k, heat[1].h_w_m2k])
    edge = [0, len(k) - 1]
    edge_c = c[edge]

    # Explicit scheme stability: dt < dx² c / (2k), plus the surface term.
    dt = 0.4 * float(min(dx * dx * c.min() / (2 * k.max()), dx * edge_c.min() / (2 * env_h.max())))

    browning = np.zeros(2)
    dry_at: list[float | None] = [None, None]
    history: list[tuple[float, float]] = []
    t = 0.0
    next_record = 0.0
    max_s = max_minutes * 60.0

    while True:
        core = float(temp.min())
        if t >= next_record:
            history.append((t / 60.0, core))
            next_record += record_every_s
        if core_target_c is not None and core >= core_target_c:
            break
        if t >= max_s:
            break

        flux = k_face * (temp[1:] - temp[:-1]) / dx
        net = np.zeros_like(temp)
        net[:-1] += flux
        net[1:] -= flux
        net[edge] += env_h * (env_temp - temp[edge])
        temp += net * dt / (c * dx)

        # Wet faces are pinned at boiling; surplus heat evaporates water.
        for side, cell in enumerate(edge):
            if surface_water[side] > 0 and temp[cell] > BOILING_C:
                surplus_j_m2 = (temp[cell] - BOILING_C) * c[cell] * dx
                surface_water[side] -= surplus_j_m2 / LATENT_HEAT_J_KG
                temp[cell] = BOILING_C
                if surface_water[side] <= 0 and dry_at[side] is None:
                    dry_at[side] = (t + dt) / 60.0

        browning += browning_rate(temp[edge]) * dt / 60.0
        t += dt

    return CookResult(
        minutes=t / 60.0,
        reached_target=core_target_c is not None and float(temp.min()) >= core_target_c,
        core_temp_c=float(temp.min()),
        surface_temp_c=(float(temp[0]), float(temp[-1])),
        surface_dry_at_min=(dry_at[0], dry_at[1]),
        browning_index=(float(browning[0]), float(browning[1])),
        history=history,
    )
