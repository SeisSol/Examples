#!/usr/bin/env python3
"""fig_map.py RUN OUT.png: the largest velocity of the ground on both hemispheres, as seen from above the poles, from the
surface output (areas are true)."""

import argparse

import matplotlib
import numpy as np
from matplotlib.colors import LogNorm

import model as m
import style
from globe import Shells

matplotlib.use("Agg")
import matplotlib.pyplot as plt

VIEW = np.radians(
    m.SHEAR_ANGLE + 90.0
)  # the longitude at the lower edge of both maps, the one of globe.py's camera


def flat(p, north):
    """Points on a disk whose rim is the equator."""
    p = p / np.linalg.norm(p, axis=-1, keepdims=True)
    sign = 1.0 if north else -1.0
    x = sign * (-p[..., 0] * np.sin(VIEW) + p[..., 1] * np.cos(VIEW))
    y = -(p[..., 0] * np.cos(VIEW) + p[..., 1] * np.sin(VIEW))
    # the equal-area projection of Lambert: a distance sqrt(2) sin(c / 2) for the angle c from the pole
    return np.stack([x, y], -1) / np.sqrt(np.maximum(1.0 + sign * p[..., 2:], 1e-9))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("run")
    add("out")
    add("--least", type=float, default=1.0e-4, help="the velocity of the weakest color, m/s")
    add("--most", type=float, default=1.0e-1, help="the velocity of the strongest color, m/s")
    args = parser.parse_args()
    plt.rcParams.update(style.RC)
    shells = Shells(f"{args.run}/enceladus-surface.vtkhdf", parts=4)
    steps = shells.f["PointData/v1"].shape[0] // shells.n
    largest = np.zeros(shells.n)
    for i in range(steps):
        v = [
            shells.f["PointData"][k][i * shells.n : (i + 1) * shells.n].astype(float)
            for k in ("v1", "v2", "v3")
        ]
        largest = np.maximum(largest, np.sqrt(sum(a * a for a in v)))
    p, _, triangles = shells.shape("surface")
    p, values = p.reshape(-1, 3), shells.fine("surface", largest).reshape(-1)
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.6), layout="constrained")
    for ax, north in zip(axes, (False, True)):
        side = p[triangles][..., 2] * (1 if north else -1)
        shown = triangles[side.max(1) > -2.0e4]
        used, small = np.unique(shown, return_inverse=True)
        q = flat(p[used], north)
        field = ax.tripcolor(
            q[:, 0],
            q[:, 1],
            small.reshape(-1, 3),
            np.clip(values[used], args.least, None),
            shading="gouraud",
            norm=LogNorm(args.least, args.most),
            cmap="size-blue",
            rasterized=True,
        )
        rim = plt.Circle((0, 0), 1.0, facecolor="none", edgecolor=style.INK, lw=0.8)
        ax.add_patch(rim)
        field.set_clip_path(rim)
        for latitude in (30, 60):
            r = np.sqrt(2) * np.sin(np.radians(90 - latitude) / 2)
            ax.add_patch(
                plt.Circle((0, 0), r, facecolor="none", edgecolor="#ffffff", lw=0.5, alpha=0.8)
            )
            name = f"{latitude}° {'N' if north else 'S'}"
            ax.text(0, -r + 0.015, name, fontsize=6.5, color="#ffffff", ha="center", va="bottom")
        if not north:
            for stripe in m.STRIPES:
                line = flat(
                    m.from_plane(stripe.curve(np.linspace(-stripe.half, stripe.half, 200)), 1.0),
                    north,
                )
                ax.plot(line[:, 0], line[:, 1], color=style.INK, lw=1.0)
        ax.set_xlim(-1.03, 1.03)
        ax.set_ylim(-1.03, 1.03)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_title(
            "Northern hemisphere" if north else "Southern hemisphere, with the tiger stripes"
        )
    bar = fig.colorbar(field, ax=axes, shrink=0.7, pad=0.02, extend="both")
    bar.set_label(f"largest velocity of the ground until {shells.times[steps - 1]:.0f} s (mm/s)")
    bar.ax.yaxis.set_major_formatter(lambda v, _: f"{1e3 * v:g}")
    bar.outline.set_visible(False)
    fig.savefig(args.out, dpi=150)
    print(args.out, steps, "steps; largest", values.max(), "m/s")


if __name__ == "__main__":
    main()
