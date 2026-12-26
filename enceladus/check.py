#!/usr/bin/env python3
"""check.py [DIR]: a look at what inputs.py has written, before the run. It evaluates the Lua functions of the materials at
points through the ice, the ocean and the core, and those of the ice that may break and of the fault at points on the
stripes, and prints the speeds of the waves, the stresses, and how far the ice is from damage. It needs PyYAML and the
program `lua`."""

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


def table(columns):
    print(" ".join(f"{name:>{form.split('.')[0]}}" for name, _, form in columns))
    for row in zip(*(values for _, values, _ in columns)):
        print(" ".join(f"{value:{form}}" for value, (_, _, form) in zip(row, columns)))


def speeds(v, names=("lambda", "mu")):
    return np.sqrt((v[names[0]] + 2 * v[names[1]]) / v["rho"]), np.sqrt(v[names[1]] / v["rho"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dir", type=Path, nargs="?", default=Path("."))
    args = parser.parse_args()
    components = yaml.load((args.dir / "material.yaml").read_text(), EasiLoader)["components"]
    maps = {g["groups"][0]: g["components"][0] for g in components}

    for name, d in (("south pole", (0, 0, -1.0)), ("equator, towards Saturn", (1.0, 0, 0))):
        d = np.array(d)
        print(f"below the {name}")
        for group, top, low, count in (
            (m.ICE, m.SURFACE.radius(d) - 1, m.ICE_BASE.radius(d) + 1, 6),
            (m.OCEAN, m.ICE_BASE.radius(d) - 1, m.CORE.radius(d) + 1, 2),
            (m.CORE_ROCK, m.CORE.radius(d) - 1, 1.0, 4),
        ):
            r = np.linspace(top, low, count)
            v = evaluate(maps[group], r[:, None] * d)
            vp, vs = speeds(v)
            print(f"  {m.NAMES[group]}")
            columns = [
                ("radius (km)", r / 1e3, "12.2f"),
                ("vp (m/s)", vp, "9.0f"),
                ("vs (m/s)", vs, "9.0f"),
                ("rho", v["rho"], "7.0f"),
            ]
            if "Qs" in v:
                columns += [("Qp", v["Qp"], "7.0f"), ("Qs", v["Qs"], "7.0f")]
            table(columns)

    for stripe in m.STRIPES:
        s = np.linspace(-0.95, 0.95, 3) * stripe.half
        d = m.from_plane(stripe.curve(s), 1.0)
        top, low = m.SURFACE.radius(d), m.ICE_BASE.radius(d)
        share = np.array([0.01, 0.1, 0.5, 0.99])
        points = (d[:, None] * (top[:, None] + share * (low - top)[:, None])[..., None]).reshape(
            -1, 3
        )
        ice, slip = evaluate(maps[m.WEAK], points), evaluate(
            yaml.load((args.dir / "fault.yaml").read_text(), EasiLoader), points
        )
        vp, vs = speeds(ice, ("lambda0", "mu0"))
        strain = np.zeros((len(points), 3, 3))
        for i, j, c in (
            (0, 0, "xx"),
            (1, 1, "yy"),
            (2, 2, "zz"),
            (0, 1, "xy"),
            (1, 2, "yz"),
            (0, 2, "xz"),
        ):
            strain[:, i, j] = strain[:, j, i] = ice[f"eps_{c}0"]
        first = np.trace(strain, axis1=1, axis2=2)
        stress = (
            ice["lambda0"][:, None, None] * first[:, None, None] * np.eye(3)
            + 2 * ice["mu0"][:, None, None] * strain
        )
        # the traction on the stripe, whose normal is horizontal and lies across the curve
        e, n = stripe.axes()
        slope = np.repeat(stripe.slope(s), share.size)
        tangent = np.zeros((len(points), 3))
        tangent[:, :2] = e + slope[:, None] * n
        up = points / np.linalg.norm(points, axis=1)[:, None]
        normal = np.cross(up, tangent)
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        along = np.cross(normal, up)
        traction = np.einsum("nij,nj->ni", stress, normal)
        pressure, shear = -(traction * normal).sum(1), (traction * along).sum(1)
        ratio = first / np.sqrt((strain**2).sum((1, 2)))
        print(f"on {stripe.name} Sulcus")
        table(
            [
                ("s (km)", np.repeat(s, share.size) / 1e3, "7.1f"),
                ("depth (m)", np.repeat(top, share.size) - np.linalg.norm(points, axis=1), "9.0f"),
                ("vp (m/s)", vp, "9.0f"),
                ("vs (m/s)", vs, "9.0f"),
                ("mu (GPa)", ice["mu0"] / 1e9, "9.2f"),
                ("gammaR/mu", ice["gammaR"] / ice["mu0"], "10.2f"),
                ("Cd", ice["Cd"], "6.2f"),
                ("p (kPa)", pressure / 1e3, "8.1f"),
                ("tau (kPa)", shear / 1e3, "10.1f"),
                ("tau/p", shear / pressure, "7.3f"),
                ("xi+xi0", ratio + ice["xi0"], "9.2f"),
                ("a", slip["rs_a"], "7.3f"),
            ]
        )


if __name__ == "__main__":
    main()
