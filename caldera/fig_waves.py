#!/usr/bin/env python3
"""fig_waves.py VOLUME FAULT SURFACE OUT.png TIME... [options]: the scene at several times, with the scales of its
colors. --walls damage: what is left at the end: the damage, the slip and how far the sea floor sank.
"""

import argparse

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.cm import ScalarMappable
from matplotlib.colors import FuncNorm, Normalize

import scene as sc
import style

parser = sc.options(argparse.ArgumentParser())
parser.add_argument("--walls", choices=("waves", "damage"), default="waves")
parser.add_argument("--columns", type=int, default=2)
args = parser.parse_args()
waves = args.walls == "waves"
quantity = "v3" if waves else "alpha"
scene, times = sc.load(args, [quantity])
scene["probed"] = scene[quantity]
images = [sc.draw(scene, t, args, args.walls) for t in times]

# without the white around all of them
ink = np.any([np.any(i < 250, -1) for i in images], 0)
rows, columns = np.where(ink.any(1))[0], np.where(ink.any(0))[0]
crop = (
    slice(max(rows[0] - 10, 0), rows[-1] + 10),
    slice(max(columns[0] - 10, 0), columns[-1] + 10),
)
images = [i[crop] for i in images]

plt.rcParams.update(style.RC)
nc = min(args.columns, len(images))
nr = -(-len(images) // nc)
height, width = images[0].shape[:2]
w = 5.6 if nc > 1 else 8.4
h = w * height / width
fig = plt.figure(figsize=(w * nc, h * nr + 0.95))
total = fig.get_size_inches()
for k, (image, t) in enumerate(zip(images, times)):
    row, column = divmod(k, nc)
    ax = fig.add_axes([column / nc, 1 - (row + 1) * h / total[1], 1 / nc, h / total[1]])
    ax.imshow(image, interpolation="lanczos")
    ax.axis("off")
    ax.text(
        0.03, 0.97, f"{t:.1f} s", transform=ax.transAxes, fontsize=13, va="top", color=style.INK
    )

root = lambda limit: FuncNorm(
    (lambda v: np.sign(v) * np.sqrt(np.abs(v)), lambda v: np.sign(v) * v**2), -limit, limit
)


def bar(x, cmap, norm, label, ticks, extend):
    ax = fig.add_axes([x, 0.52 / total[1], 0.27, 0.13 / total[1]])
    b = fig.colorbar(ScalarMappable(norm, cmap), cax=ax, orientation="horizontal", extend=extend)
    b.set_ticks(ticks)
    b.ax.minorticks_off()
    b.ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "−"))
    b.outline.set_visible(False)
    b.set_label(label)


signs = lambda limit: [
    s * f * limit for s, f in ((-1, 1), (-1, 0.4), (-1, 0.1), (0, 0), (1, 0.1), (1, 0.4), (1, 1))
]
if waves:
    bar(
        0.04,
        "sign",
        root(args.limit),
        "vertical velocity of the rock (m/s)",
        signs(args.limit),
        "both",
    )
    bar(
        0.365,
        "size-orange",
        Normalize(0, args.rate),
        "slip rate of the ring fault (m/s)",
        np.linspace(0, args.rate, 4),
        "max",
    )
else:
    bar(
        0.04,
        "size-orange",
        Normalize(0, args.damage),
        "damage on the cuts",
        np.linspace(0, args.damage, 6),
        "max",
    )
    bar(
        0.365,
        "size-blue",
        Normalize(0, args.slip),
        "slip of the ring fault (m)",
        np.linspace(0, args.slip, 4),
        "max",
    )
    ax = None
if args.lift > 0:
    note = (
        f"sea surface: raised {args.lift:g} times,\none line every {args.lines * 100:g} cm"
        if waves
        else ""
    )
    if note:
        fig.text(0.70, 0.58 / total[1], note, fontsize=9, color=style.SOFT, va="center")
if not waves:
    bar(
        0.69,
        "sign",
        root(args.sink),
        "vertical displacement of the sea floor (m)",
        signs(args.sink),
        "both",
    )
fig.savefig(args.out, dpi=150)
print(args.out, times)
