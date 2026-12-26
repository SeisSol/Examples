#!/usr/bin/env python3
"""fig_waves.py RUN OUT.png TIME...: the globe of globe.py at several times, with the scales of its colors. A time with an
n behind it (420n) is seen from the north, and one with x and a number (240x5) has colors that many times as strong.
"""

import argparse
import re

import matplotlib
import numpy as np
from matplotlib.cm import ScalarMappable
from matplotlib.colors import FuncNorm, Normalize

import globe as gl
import style

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def picture(text):
    found = re.fullmatch(r"([0-9.]+)(n?)(?:x([0-9.]+))?", text)
    if not found:
        raise argparse.ArgumentTypeError(f"{text} is not a time such as 40, 420n or 240x5")
    return float(found[1]), bool(found[2]), float(found[3] or 1)


def write(ax, marks, at, alpha=1.0):
    """The names that globe.names gives, at the places in the picture that globe.draw returns for them."""
    for (name, _), (x, y) in zip(marks, at):
        where = {"ice": (27, 3), "ocean": (40, 24), "core": (0, 0)}.get(name, (5, 0))
        line = (
            dict(arrowstyle="-", lw=0.6, color=style.INK, shrinkA=1, shrinkB=0, alpha=alpha)
            if name in ("ice", "ocean")
            else None
        )
        ax.annotate(
            name,
            (x, y),
            xytext=where,
            textcoords="offset points",
            fontsize=7.5,
            color=style.INK,
            alpha=alpha,
            ha="center" if name == "core" else "left",
            va="center",
            arrowprops=line,
        )


def bars(fig, args, left, width, bottom, height, factor=1.0):
    """The scales of the radial velocity and of the slip rate, beside each other."""
    root = FuncNorm(
        (lambda v: np.sign(v) * np.sqrt(np.abs(v)), lambda v: np.sign(v) * v**2),
        -args.limit,
        args.limit,
    )
    ticks = [
        s * f * args.limit
        for s, f in ((-1, 1), (-1, 0.4), (-1, 0.1), (0, 0), (1, 0.1), (1, 0.4), (1, 1))
    ]
    number = lambda v, _: f"{float(f'{1e3 * v:.2g}'):g}".replace("-", "\u2212")
    for x, norm, colors, extend, at, label in (
        (0.0, root, "sign", "both", ticks, "radial velocity (mm/s), outwards positive"),
        (
            0.56,
            Normalize(0, args.rate),
            "size-orange",
            "max",
            np.linspace(0, args.rate, 3),
            "slip rate of the stripes at the surface (mm/s)",
        ),
    ):
        ax = fig.add_axes([left + x * width, bottom, 0.44 * width, height])
        bar = fig.colorbar(
            ScalarMappable(norm, colors), cax=ax, orientation="horizontal", extend=extend
        )
        bar.set_ticks(at)
        bar.ax.minorticks_off()
        bar.ax.xaxis.set_major_formatter(number)
        bar.ax.tick_params(labelsize=8 * factor, length=2)
        bar.outline.set_visible(False)
        bar.set_label(label, fontsize=8.5 * factor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("out")
    parser.add_argument("times", type=picture, nargs="+")
    parser.add_argument("--columns", type=int, default=3)
    args = gl.options(parser).parse_args()
    globe = gl.Globe(args.run, [t for t, _, _ in args.times], args.parts)
    plt.rcParams.update(style.RC)
    columns = min(args.columns, len(args.times))
    rows = -(-len(args.times) // columns)
    side, foot = 4.4, 0.75
    fig = plt.figure(figsize=(columns * side, rows * side + foot))
    high = rows * side + foot
    for k, (t, north, gain) in enumerate(args.times):
        i, j = divmod(k, columns)
        ax = fig.add_axes(
            [j / columns, (foot + (rows - 1 - i) * side) / high, 1 / columns, side / high]
        )
        marks = gl.names(globe, north) if k == 0 else []
        image, at = gl.draw(
            globe, t, args, np.array([q for _, q in marks]).reshape(-1, 3), north, args.limit / gain
        )
        ax.imshow(image, interpolation="lanczos")
        write(ax, marks, at)
        ax.axis("off")
        ax.text(
            0.02, 0.98, f"{t:g} s", transform=ax.transAxes, fontsize=13, va="top", color=style.INK
        )
        about = ["from the north"] * north + [f"colors \u00d7 {gain:g}"] * (gain != 1)
        ax.text(
            0.02,
            0.915,
            "\n".join(about),
            transform=ax.transAxes,
            fontsize=8,
            va="top",
            color=style.SOFT,
        )
    bars(fig, args, 0.14, 0.72, 0.52 / high, 0.12 / high)
    fig.savefig(args.out, dpi=150)
    print(args.out)


if __name__ == "__main__":
    main()
