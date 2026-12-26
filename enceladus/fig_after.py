#!/usr/bin/env python3
"""fig_after.py RUN OUT.png: the slow motion of the ice after the quake, from the surface output: how far the ground around the
stripes has risen or sunk, and its course at the highest and the lowest point of each quadrant."""

import argparse

import matplotlib
import numpy as np

import model as m
import style
from fig_map import flat
from globe import Shells

matplotlib.use("Agg")
import matplotlib.pyplot as plt

UP, DOWN = "#dc3c3d", "#257de0"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("run")
    add("out")
    add("--time", type=float, help="of the map, s (default: the last output)")
    add(
        "--limit",
        type=float,
        help="the displacement of the strongest color, m (default: the largest one away from the stripes)",
    )
    add("--reach", type=float, default=60.0, help="of the map from the south pole, degrees")
    args = parser.parse_args()
    plt.rcParams.update(style.RC)
    shells = Shells(f"{args.run}/enceladus-surface.vtkhdf", parts=4)
    times = shells.times[: shells.f["PointData/u1"].shape[0] // shells.n]
    shown = args.time if args.time is not None else times[-1]
    p, _, triangles = shells.shape("surface")
    p = p.reshape(-1, 3)
    u = shells.radial("surface", shown, of="u").reshape(-1)
    # (next to the stripes, the broken ice moves on its own)
    away = m.distance_to_stripes(p) > 5.0e3
    limit = args.limit or 1.0e-2 * np.ceil(100.0 * abs(u[away]).max())

    angle = np.degrees(np.arccos(-p[:, 2] / np.linalg.norm(p, axis=1)))
    along = np.radians(m.SHEAR_ANGLE)
    first = p[:, 0] * np.cos(along) + p[:, 1] * np.sin(along) > 0
    second = -p[:, 0] * np.sin(along) + p[:, 1] * np.cos(along) > 0
    places = []
    for a, b in ((False, True), (True, True), (True, False), (False, False)):
        inside = np.flatnonzero((first == a) & (second == b) & (angle < args.reach - 5.0) & away)
        places.append(inside[abs(u[inside]).argmax()])
    course = np.array([shells.radial("surface", t, of="u").reshape(-1)[places] for t in times])

    fig, (ax, graph) = plt.subplots(
        1, 2, figsize=(11.5, 5.2), layout="constrained", width_ratios=(1, 1.15)
    )
    reach = np.sqrt(2) * np.sin(np.radians(args.reach) / 2)
    cells = triangles[(angle[triangles] < args.reach + 4.0).all(1)]
    used, small = np.unique(cells, return_inverse=True)
    q = flat(p[used], False)
    field = ax.tripcolor(
        q[:, 0],
        q[:, 1],
        small.reshape(-1, 3),
        100.0 * u[used],
        shading="gouraud",
        cmap="sign",
        vmin=-100.0 * limit,
        vmax=100.0 * limit,
        rasterized=True,
    )
    rim = plt.Circle((0, 0), reach, facecolor="none", edgecolor=style.INK, lw=0.8)
    ax.add_patch(rim)
    field.set_clip_path(rim)
    for distance in range(20, int(args.reach), 20):
        r = np.sqrt(2) * np.sin(np.radians(distance) / 2)
        ax.add_patch(
            plt.Circle((0, 0), r, facecolor="none", edgecolor="#ffffff", lw=0.6, alpha=0.9)
        )
        ax.text(
            0,
            -r + 0.01,
            f"{90 - distance}° S",
            fontsize=6.5,
            color=style.SOFT,
            ha="center",
            va="bottom",
        )
    for stripe in m.STRIPES:
        line = flat(
            m.from_plane(stripe.curve(np.linspace(-stripe.half, stripe.half, 200)), 1.0), False
        )
        ax.plot(line[:, 0], line[:, 1], color=style.INK, lw=1.0)
    at = flat(p[places], False)
    for k, (x, y) in enumerate(at):
        ax.plot(x, y, "o", ms=13, mfc="#ffffff", mec=style.INK, mew=0.8)
        ax.text(x, y - 0.002, str(k + 1), ha="center", va="center", fontsize=8)
    ax.set_xlim(-1.02 * reach, 1.02 * reach)
    ax.set_ylim(-1.02 * reach, 1.02 * reach)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"The ground around the south pole after {shown:.0f} s")
    bar = fig.colorbar(field, ax=ax, shrink=0.7, pad=0.02)
    bar.set_label("radial displacement (cm), outwards positive")
    bar.outline.set_visible(False)

    order = np.argsort(course[-1])
    label = np.array([100.0 * v for v in course[-1]])
    room = 0.05 * 200.0 * limit
    for low, high in zip(order[:-1], order[1:]):  # the numbers at the ends of the lines keep apart
        label[high] = max(label[high], label[low] + room)
    for k in range(4):
        color = UP if course[-1, k] > 0 else DOWN
        graph.plot(times, 100.0 * course[:, k], color=color, lw=1.6)
        graph.text(
            times[-1] * 1.015, label[k], str(k + 1), color=style.INK, va="center", fontsize=9
        )
    graph.axhline(0.0, color="#b5b5b5", lw=0.6)
    graph.set_xlim(0.0, times[-1])
    graph.set_xlabel("time (s)")
    graph.set_ylabel("radial displacement (cm)")
    graph.set_title("Its course at the four numbered places")
    graph.grid(axis="y", color=style.GRID, lw=0.6)
    graph.set_axisbelow(True)
    for side in ("top", "right"):
        graph.spines[side].set_visible(False)
    fig.savefig(args.out, dpi=150)
    print(
        args.out,
        f"at {shown:.0f} s from {100 * u[away].min():.1f} to {100 * u[away].max():.1f} cm;",
        " ".join(f"{100 * v:.1f}" for v in course[-1]),
    )


if __name__ == "__main__":
    main()
