#!/usr/bin/env python3
"""fig_damage.py VOLUME FAULT OUT.png TIME... [--limit L] [--reach M]: the damage next to the ring fault. Above, rolled
out: the largest within the reach of the fault at the times, with the front of the rupture; below, at the last time,
cuts across the ring at four places."""

import argparse

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import model as m
import rolled
import style
from probe import Volume

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("volume")
parser.add_argument("fault")
parser.add_argument("out")
parser.add_argument("times", type=float, nargs="+")
parser.add_argument("--limit", type=float, default=1.0)
parser.add_argument("--reach", type=float, default=250.0, help="m")
parser.add_argument("--width", type=float, default=700.0, help="of the cuts, to each side, m")
args = parser.parse_args()

volume = Volume(args.volume)
f = h5py.File(args.fault)["VTKHDF"]
n = int(f["NumberOfPoints"][0])
points = f["Points"][:]
rupture = f["PointData/RT"][-n:].astype(float)

# the places: along the ring, over the height of the fault, at some distances on both sides
along, high, heights = rolled.grid()
s, h = along[:, 0], high[0]
near = args.reach * np.array([0.08, 0.25, 0.5, 0.75, 1.0])
d = np.concatenate([-near[::-1], near])
S, H, D = np.meshgrid(s, h, d, indexing="ij")
at = rolled.beside(rolled.angle_at(S), H, D)

front = rolled.fronts(points, rupture, 2 * max(args.times))

places = [0.0, 0.25, 0.5, 0.75]  # shares of the way around
across = np.linspace(-args.width, args.width, 281)
P, HC, DC = np.meshgrid(np.array(places) * rolled.TOTAL, h, across, indexing="ij")
cuts = rolled.beside(rolled.angle_at(P), HC, DC)

steps = {f"a{i}": volume.values("alpha", t) for i, t in enumerate(args.times)}
steps = {k: np.nan_to_num(v) for k, v in steps.items()}
beside = volume.probe(at, steps)
last = f"a{len(args.times) - 1}"
cut = volume.probe(cuts, {last: steps[last]})[last]

plt.rcParams.update(style.RC)
rows = len(args.times)
fig = plt.figure(figsize=(8.4, 0.98 * rows + 2.9), layout="constrained")
upper, lower = fig.subfigures(2, 1, height_ratios=[0.98 * rows + 0.35, 2.3])
axes = np.atleast_1d(upper.subplots(rows, 1, sharex=True, sharey=True))
for i, (ax, t) in enumerate(zip(axes, args.times)):
    v = np.nanmax(beside[f"a{i}"], axis=-1)
    image = ax.pcolormesh(
        along / 1e3,
        heights / 1e3,
        v,
        cmap="size-blue",
        vmin=0,
        vmax=args.limit,
        shading="gouraud",
        rasterized=True,
    )
    if np.nanmin(front) < t < np.nanmax(front):
        ax.contour(
            along / 1e3, heights / 1e3, front, levels=[t], colors=[style.INK], linewidths=0.9
        )
    ax.set_title(f"{volume.times[volume.step(t)]:.1f} s", pad=2)
    if i == 0:
        # what the line is, next to it
        k = np.argmax(np.where(front[:, 35] <= t, s, -np.inf))
        ax.annotate(
            "front of the rupture",
            (s[k] / 1e3 + 0.12, heights[k].mean() / 1e3),
            color=style.SOFT,
            fontsize=8,
            va="center",
        )
    ax.set_ylabel("height (km)")
    ax.spines[["top", "right"]].set_visible(False)
axes[-1].set_xlabel(
    "distance along the ring from where the rupture starts (km), counterclockwise from above"
)
bar = upper.colorbar(image, ax=axes, pad=0.01, aspect=28, extend="max")
bar.set_label(f"damage (largest within {args.reach:.0f} m)")
bar.outline.set_visible(False)

panels = lower.subplots(1, len(places), sharey=True)
for i, (ax, place) in enumerate(zip(panels, places)):
    z = cuts[i, ..., 2] / 1e3
    image = ax.pcolormesh(
        DC[i] / 1e3,
        z,
        np.nan_to_num(cut[i]),
        cmap="size-blue",
        vmin=0,
        vmax=args.limit,
        shading="gouraud",
        rasterized=True,
    )
    ring = rolled.beside(rolled.angle_at(place * rolled.TOTAL), h, 0.0)
    ax.plot(0 * h, ring[..., 2] / 1e3, color=style.INK, lw=0.9)
    where = place * rolled.TOTAL / 1e3
    ax.set_title(
        (
            "at the start"
            if place == 0
            else f"at {where if where <= rolled.TOTAL / 2e3 else where - rolled.TOTAL / 1e3:+.1f} km".replace(
                "-", "\u2212"
            )
        ),
        pad=2,
    )
    ax.set_xlabel("distance (km)")
    ax.set_aspect("equal")
    ax.spines[["top", "right"]].set_visible(False)
panels[0].set_ylabel("height (km)")
panels[0].annotate("caldera", (0.03, 0.03), xycoords="axes fraction", color=style.SOFT, fontsize=8)
panels[0].annotate(
    "outside", (0.97, 0.03), xycoords="axes fraction", color=style.SOFT, fontsize=8, ha="right"
)
lower.suptitle(
    f"across the ring at {volume.times[volume.step(args.times[-1])]:.1f} s",
    fontsize=9,
    x=0.01,
    ha="left",
)
fig.savefig(args.out, dpi=170)
print(
    "; ".join(
        f"{t:.1f} s: largest {np.nanmax(beside[f'a{i}']):.2f}, mean of the largest {np.nanmean(np.nanmax(beside[f'a{i}'], -1)):.3f}"
        for i, t in enumerate(args.times)
    )
)
