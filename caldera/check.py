#!/usr/bin/env python3
"""check.py [DIR]: a look at what inputs.py has written, before the run. It evaluates the Lua functions of the rock that may
break and of the fault at points on the ring, and prints the speeds of the waves, the stresses, and how far the rock is
from damage. It needs PyYAML and the program `lua`."""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml

import model as m


class EasiLoader(yaml.SafeLoader):
    """Reads an easi file as plain dictionaries and lists, whatever the maps are."""


def _plain(loader, _tag, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, True)
    return loader.construct_sequence(node, True)


EasiLoader.add_multi_constructor("!", _plain)


def evaluate(lua_map, points):
    """The values that a LuaMap returns at the points, by their names."""
    names = lua_map["returns"]
    values = ', " ", '.join(f'r["{name}"]' for name in names)
    calls = [
        f"r = f({{x = {x!r}, y = {y!r}, z = {z!r}}}); print({values})"
        for x, y, z in points.tolist()
    ]
    program = "\n".join([lua_map["function"], *calls])
    result = subprocess.run(["lua", "-"], input=program, capture_output=True, text=True)
    if result.returncode:
        sys.exit(result.stderr)
    table = np.array([[float(v) for v in line.split()] for line in result.stdout.splitlines()])
    return dict(zip(names, table.T))


def points_on_the_ring():
    """Six points around the ring at six heights, where they are in the mesh."""
    points = []
    for height in (-1801.0, -1900.0, -2100.0, -2500.0, -2900.0, -3050.0):
        radius = float(m.ring_radius(height))
        for angle in np.radians(np.arange(-60.0, 300.0, 60.0)):
            x = radius * np.cos(angle) * m.SCALE_X
            y = radius * np.sin(angle) * m.SCALE_Y
            points.append(m.to_space(np.array([x, y, height])))
    return np.array(points)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dir", type=Path, nargs="?", default=Path("."))
    args = parser.parse_args()

    groups = yaml.load((args.dir / "material.yaml").read_text(), EasiLoader)["components"]
    damaged = next(g["components"][0] for g in groups if g["groups"] == [m.DAMAGE])
    points = points_on_the_ring()
    rock = evaluate(damaged, points)
    fault = evaluate(yaml.load((args.dir / "fault.yaml").read_text(), EasiLoader), points)

    depth = m.FLOOR + m.relief(points[:, 0], points[:, 1]) - points[:, 2]
    vs = np.sqrt(rock["mu0"] / rock["rho"])
    vp = np.sqrt((rock["lambda0"] + 2 * rock["mu0"]) / rock["rho"])

    # the stress before the eruption, from the strain that the solid starts with
    normal = np.stack([rock[f"eps_{c}0"] for c in ("xx", "yy", "zz")])
    sheared = np.stack([rock[f"eps_{c}0"] for c in ("xy", "yz", "xz")])
    pressure = -(3 * rock["lambda0"] + 2 * rock["mu0"]) * normal[0]
    shear = 2 * rock["mu0"] * np.linalg.norm(sheared, axis=0)
    # damage grows where the ratio of the strain invariants is above -xi0
    second = (normal**2).sum(0) + 2 * (sheared**2).sum(0)
    ratio = normal.sum(0) / np.sqrt(second)
    overstress = np.hypot(fault["nuc_yz"], fault["nuc_xz"])

    columns = (
        ("depth (m)", depth, "9.0f"),
        ("vp (m/s)", vp, "9.0f"),
        ("vs (m/s)", vs, "9.0f"),
        ("rho", rock["rho"], "7.0f"),
        ("mu (GPa)", rock["mu0"] / 1e9, "9.1f"),
        ("gammaR/mu", rock["gammaR"] / rock["mu0"], "10.2f"),
        ("p (MPa)", pressure / 1e6, "8.2f"),
        ("tau (MPa)", shear / 1e6, "10.2f"),
        ("tau/p", shear / pressure, "7.3f"),
        ("xi+xi0", ratio + rock["xi0"], "9.2f"),
        ("over (MPa)", overstress / 1e6, "11.2f"),
        ("a", fault["rs_a"], "7.3f"),
        ("Vw (m/s)", fault["rs_srW"], "9.2f"),
    )
    print(" ".join(f"{name:>{form.split('.')[0]}}" for name, _, form in columns))
    for i in range(len(points)):
        print(" ".join(f"{values[i]:{form}}" for _, values, form in columns))


if __name__ == "__main__":
    main()
