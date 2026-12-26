#!/usr/bin/env python3
"""fig_section.py RUN OUT.png: the radial velocity along two great circles through the south pole against time, from the surface
output: across the tiger stripes, and along them."""

import argparse

import matplotlib
import numpy as np
from scipy.spatial import cKDTree

import model as m
import render
import style
from globe import Shells

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def circle(azimuth, count=721):
    """Directions along a great circle through the south pole, from north pole to north pole, and their angles from the south
    pole, positive towards the azimuth (degrees)."""
    angle = np.radians(np.linspace(-180.0, 180.0, count))
    a = np.radians(azimuth)
    return np.degrees(angle), np.stack(
        [np.sin(angle) * np.cos(a), np.sin(angle) * np.sin(a), -np.cos(angle)], -1
    )


class Line:
    """The surface output along a line: the values at the nearest points of the finely split faces."""

    def __init__(self, shells, directions):
        self.shells = shells
        fine = shells.fine("surface", shells.points).reshape(-1, 3)
        self.near = cKDTree(fine).query(directions * m.SURFACE.radius(directions)[:, None])[1]

    def __call__(self, time):
        return self.shells.radial("surface", time).reshape(-1)[self.near]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("run")
    add("out")
    add(
        "--limit", type=float, default=0.012, help="the radial velocity of the strongest color, m/s"
    )
    add("--until", type=float, default=1.0e9)
    add("--speeds", type=float, nargs="*", default=[3.5, 1.43], help="of the guiding lines, km/s")
    args = parser.parse_args()
    plt.rcParams.update(style.RC)
    shells = Shells(f"{args.run}/enceladus-surface.vtkhdf", parts=12)
    whole = shells.f["PointData/v1"].shape[0] // shells.n
    times = shells.times[:whole][shells.times[:whole] <= args.until]
    azimuths = (("across the stripes", m.SHEAR_ANGLE + 90.0), ("along the stripes", m.SHEAR_ANGLE))
    found = [circle(a) for _, a in azimuths]
    lines = [Line(shells, d) for _, d in found]
    values = np.array([[line(t) for line in lines] for t in times])
    fig, axes = plt.subplots(1, 2, figsize=(11, 6.2), sharey=True, layout="constrained")
    for i, (ax, (title, _)) in enumerate(zip(axes, azimuths)):
        x = found[i][0]
        ax.pcolormesh(
            x,
            times,
            render.signed_root(values[:, i], args.limit),
            cmap="sign",
            vmin=0,
            vmax=1,
            shading="gouraud",
            rasterized=True,
        )
        ax.set_title(title)
        ax.set_xticks(
            np.arange(-180, 181, 90),
            ["north pole", "equator", "south pole", "equator", "north pole"],
        )
        ax.get_xticklabels()[0].set_ha("left")
        ax.get_xticklabels()[-1].set_ha("right")
        for speed, dash in zip(args.speeds, ((4, 3), (1, 2))):
            for sign in (-1, 1):
                far = np.radians(180.0) * 252.0 / speed
                label = f"{speed:g} km/s" if sign > 0 else None
                ax.plot(
                    [0, sign * 180], [0, far], color=style.INK, lw=0.7, dashes=dash, label=label
                )
        ax.set_ylim(times[0], times[-1])
    axes[0].set_ylabel("time (s)")
    axes[0].legend(loc="lower left", fontsize=8, frameon=False, handlelength=3)
    ticks = np.array([-1, -0.25, 0, 0.25, 1]) * args.limit
    bar = fig.colorbar(
        plt.cm.ScalarMappable(plt.Normalize(0, 1), "sign"), ax=axes, shrink=0.6, pad=0.02
    )
    bar.set_ticks(render.signed_root(ticks, args.limit), labels=[f"{1e3 * t:g}" for t in ticks])
    bar.set_label("radial velocity (mm/s), outwards positive")
    fig.savefig(args.out, dpi=130)
    print(args.out, len(times), "steps")


if __name__ == "__main__":
    main()
