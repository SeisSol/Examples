#!/usr/bin/env python3
"""fig_rupture.py RUN OUT.png: the tiger stripes unrolled: the slip rate along them against time, their slip with the front of the
rupture, and the damage beside them after the rupture and at the last step."""

import argparse

import h5py
import matplotlib
import numpy as np
from matplotlib.tri import Triangulation

import model as m
import style
from probe import Volume

matplotlib.use("Agg")
import matplotlib.pyplot as plt


class Stripes:
    """The fault output, with the place of its points along each stripe and in height (km)."""

    def __init__(self, source):
        f = h5py.File(source, "r", locking=False)["VTKHDF"]
        self.f, self.n = f, int(f["NumberOfPoints"][0])
        self.points = f["Points"][: self.n].astype(float)
        steps = min(
            v.shape[0] // self.n for v in f["PointData"].values() if isinstance(v, h5py.Dataset)
        )
        self.times = f["Steps/Values"][:steps]
        corners = self.points.reshape(-1, 6, 3)
        self.area = 0.5 * np.linalg.norm(
            np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1
        )
        flat = m.on_plane(self.points)
        middle = flat.reshape(-1, 6, 2).mean(1)
        self.which = np.argmin([stripe.distance(middle) for stripe in m.STRIPES], axis=0)
        self.along = np.stack([stripe.along(flat)[0] for stripe in m.STRIPES]).reshape(
            len(m.STRIPES), -1, 6
        )
        # the length along the curve and not along its line
        for i, stripe in enumerate(m.STRIPES):
            s = np.linspace(-stripe.half, stripe.half, 2001)
            run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(stripe.curve(s), axis=0).T))])
            self.along[i] = np.interp(self.along[i], s, run - 0.5 * run[-1])
        self.length = [stripe.length() for stripe in m.STRIPES]
        self.height = (np.linalg.norm(self.points, axis=1) - m.SURFACE.radius(self.points)).reshape(
            -1, 6
        )

    def values(self, name, i):
        return self.f["PointData"][name][i * self.n : (i + 1) * self.n].astype(float).reshape(-1, 6)

    def size(self, names, i):
        return np.hypot(*(self.values(name, i) for name in names))

    def triangles(self, i):
        """The triangulation of a stripe (four triangles for each face) and its faces."""
        k = np.flatnonzero(self.which == i)
        small = np.array([[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]])
        cells = (6 * np.arange(len(k))[:, None, None] + small).reshape(-1, 3)
        return (
            Triangulation(
                self.along[i][k].reshape(-1) / 1e3, self.height[k].reshape(-1) / 1e3, cells
            ),
            k,
        )


def history(stripes, i, width=1500.0):
    """The slip rate of a stripe against time: the mean over the depth in pieces of its length."""
    k = np.flatnonzero(stripes.which == i)
    edges = np.linspace(-0.5, 0.5, int(stripes.length[i] / width) + 1) * stripes.length[i]
    piece = np.clip(np.digitize(stripes.along[i][k].mean(1), edges) - 1, 0, len(edges) - 2)
    weight = np.bincount(piece, stripes.area[k], len(edges) - 1)
    rows = []
    for step in range(len(stripes.times)):
        rate = stripes.size(("SRs", "SRd"), step)[k].mean(1)
        rows.append(
            np.bincount(piece, stripes.area[k] * rate, len(edges) - 1) / np.maximum(weight, 1e-9)
        )
    return edges / 1e3, np.array(rows)


def damage(volume, i, time, aside=1500.0, fine=500.0):
    """The largest damage within `aside` of a stripe at a time, on a grid of its length and height."""
    stripe = m.STRIPES[i]
    s = np.linspace(-stripe.half, stripe.half, int(2 * stripe.half / fine) + 1)
    share = np.linspace(0.02, 0.98, 25)
    off = np.arange(-aside, aside + 1.0, 250.0)
    slope = stripe.slope(s)
    e, n = stripe.axes()
    normal = (n - slope[:, None] * e) / np.hypot(1.0, slope)[:, None]
    flat = stripe.curve(s) + off[:, None, None] * normal  # (off, s, 2)
    down = m.from_plane(flat, 1.0)
    top, low = m.SURFACE.radius(down), m.ICE_BASE.radius(down)
    points = down * (low + share[:, None, None] * (top - low))[..., None]
    found = volume.probe(points, {"alpha": volume.values("alpha", time)})["alpha"]
    middle = len(off) // 2
    height = (low - top)[middle] * (1.0 - share[:, None])
    run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(stripe.curve(s), axis=0).T))])
    return (run - 0.5 * run[-1]) / 1e3, height / 1e3, np.nanmax(found, axis=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("run")
    add("out")
    add("--rate", type=float, default=0.10, help="the slip rate of the strongest color, m/s")
    add("--slip", type=float, default=0.5, help="the slip of the strongest color, m")
    add(
        "--front",
        type=float,
        default=5.0,
        help="seconds between two lines of the front of the rupture",
    )
    add("--until", type=float, default=80.0, help="end of the time axis, s")
    args = parser.parse_args()
    plt.rcParams.update(style.RC)
    stripes = Stripes(f"{args.run}/enceladus-fault.vtkhdf")
    last = len(stripes.times) - 1
    broken = Volume(f"{args.run}/enceladus-damage.vtkhdf")
    # the damage at the end of the time axis, and at the last step
    looks = [broken.times[np.argmin(np.abs(broken.times - args.until))]]
    if broken.times[-1] > looks[0]:
        looks.append(broken.times[-1])
    rows = 2 + len(looks)
    fig, axes = plt.subplots(
        rows,
        4,
        figsize=(13, 5.9 + 1.5 * len(looks)),
        sharex="col",
        sharey="row",
        layout="constrained",
        height_ratios=[3.8] + [1] * (rows - 1),
        width_ratios=stripes.length,
    )
    for i, stripe in enumerate(m.STRIPES):
        edges, rate = history(stripes, i)
        t = stripes.times
        shown = [None] * rows
        shown[0] = axes[0, i].pcolormesh(
            edges,
            np.append(t, 2 * t[-1] - t[-2]),
            rate,
            cmap="size-orange",
            vmin=0,
            vmax=args.rate,
            rasterized=True,
        )
        axes[0, i].set_title(f"{stripe.name} Sulcus")
        shape, k = stripes.triangles(i)
        slip = stripes.size(("Sls", "Sld"), last)[k].reshape(-1)
        shown[1] = axes[1, i].tripcolor(
            shape,
            slip,
            cmap="size-blue",
            vmin=0,
            vmax=args.slip,
            shading="gouraud",
            rasterized=True,
        )
        front = stripes.values("RT", last)[k].reshape(-1)
        if (front > 0).any():
            front = np.where(front > 0, front, np.nan)
            good = ~np.isnan(front[shape.triangles]).any(1)
            part = Triangulation(shape.x, shape.y, shape.triangles[good])
            axes[1, i].tricontour(
                part,
                np.nan_to_num(front),
                levels=np.arange(args.front, t[-1], args.front),
                colors=style.INK,
                linewidths=0.5,
            )
        for row, time in enumerate(looks, start=2):
            s, height, alpha = damage(broken, i, time)
            shown[row] = axes[row, i].pcolormesh(
                np.broadcast_to(s, alpha.shape),
                height,
                alpha,
                cmap="size-orange",
                vmin=0,
                vmax=1,
                shading="gouraud",
                rasterized=True,
            )
        axes[-1, i].set_xlabel("km along the stripe")
        for ax in axes[1:, i]:
            ax.set_ylim(-9, 0.3)
    axes[0, 0].set_ylim(0, min(args.until, stripes.times[-1]))
    axes[0, 0].set_ylabel("time (s)")
    for ax in axes[1:, 0]:
        ax.set_ylabel("height (km)")
    abouts = [
        ("slip rate (m/s)", "mean over the depth"),
        ("slip (m)", f"lines: front of the rupture every {args.front:g} s"),
    ] + [("damage", f"after {time:g} s, largest within 1.5 km") for time in looks]
    for row, (label, about) in enumerate(abouts):
        fig.colorbar(
            shown[row],
            ax=axes[row],
            label=label,
            extend="max",
            pad=0.01,
            aspect=28 if row == 0 else 8,
        )
        where = (0.02, 0.975, "top") if row == 0 else (0.02, 0.05, "bottom")
        axes[row, 0].text(
            *where[:2],
            about,
            transform=axes[row, 0].transAxes,
            fontsize=7,
            va=where[2],
            color=style.SOFT,
        )
    fig.savefig(args.out, dpi=130)
    moment = 0.0
    for i, stripe in enumerate(m.STRIPES):
        k = stripes.which == i
        slip = stripes.size(("Sls", "Sld"), last).mean(1)
        part = 3.3e9 * (slip * stripes.area)[k].sum()
        moment += part
        mean = np.average(slip[k], weights=stripes.area[k])
        print(
            f"{stripe.name:10s} mean slip {mean:5.2f} m, largest {slip[k].max():5.2f} m,"
            f" moment {part:.2e} Nm"
        )
    print(
        f"all: {moment:.2e} Nm, Mw {(np.log10(moment) - 9.1) / 1.5:.2f}, until {stripes.times[-1]:g} s"
    )


if __name__ == "__main__":
    main()
