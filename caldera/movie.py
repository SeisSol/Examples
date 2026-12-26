#!/usr/bin/env python3
"""movie.py VOLUME FAULT SURFACE OUT.mp4 FIRST LAST STEP [options]: the scene as a movie: on the left the waves, on the
right what they leave (with --both), each with the scales of its colors; below, with --energy, how fast the ring
slips as a whole (the rate of the seismic moment), and the height of the sea surface above the caldera.

The volume output may be one that pick.py reduced to the cells at the walls."""

import argparse
import multiprocessing
import subprocess
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.cm import ScalarMappable
from matplotlib.colors import FuncNorm, Normalize

import scene as sc
import style

parser = sc.options(argparse.ArgumentParser())
parser.add_argument("--both", action="store_true")
parser.add_argument("--walls", choices=("waves", "damage"), default="waves")
parser.add_argument("--rate-of-frames", type=float, default=15.0)
parser.add_argument("--jobs", type=int, default=5)
parser.add_argument("--size", type=float, nargs=2, default=None, help="of the frames, in pixels")
parser.add_argument("--energy", default="", help="the energy output of the run")
parser.add_argument("--still", type=int, default=None, help="only this frame, as OUT.png")
parser.add_argument("--quality", type=int, default=20, help="of H.264: smaller is better")
args = parser.parse_args()
first, last, step = args.times
args.times = list(np.arange(first, last + step / 2, step))
KINDS = ("waves", "damage") if args.both else (args.walls,)
QUANTITY = {"waves": "v3", "damage": "alpha"}
root = lambda limit: FuncNorm(
    (lambda v: np.sign(v) * np.sqrt(np.abs(v)), lambda v: np.sign(v) * v**2), -limit, limit
)
signs = lambda limit: [
    s * f * limit for s, f in ((-1, 1), (-1, 0.4), (-1, 0.1), (0, 0), (1, 0.1), (1, 0.4), (1, 1))
]


def curves():
    """(times, values, label) of the lines below the scene."""
    if not args.energy:
        return []
    rows = [line.replace('"', "").split(",") for line in open(args.energy)][1:]
    moment = np.array([(float(r[0]), float(r[3])) for r in rows if r[1] == "seismic_moment"])
    rate = np.diff(moment[:, 1]) / np.diff(moment[:, 0])
    surface = SCENE["surface"]
    height = np.array([surface.values("sea", "u3", t)[0, 0] for t in surface.times])
    out = [
        (0.5 * (moment[1:, 0] + moment[:-1, 0]), rate / 1e17, "moment rate ($10^{17}$ N m/s)"),
        (surface.times, height, "sea surface above the caldera (m)"),
    ]
    return out if args.both else out[:1]


def frame(job):
    k, t, out, box = job
    plt.rcParams.update(style.RC)
    images = []
    for kind in KINDS:
        SCENE["probed"] = SCENE[QUANTITY[kind]]
        images.append(sc.draw(SCENE, t, args, kind)[box])
    height, width = images[0].shape[:2]
    pixels = args.size or (1920 if args.both else 1440, 1080)
    dpi = 160
    fig = plt.figure(figsize=(pixels[0] / dpi, pixels[1] / dpi), dpi=dpi)
    fw, fh = fig.get_size_inches()
    foot, head = 0.86, 0.36
    strip = 0.95 if CURVES else 0.0
    share = 1.0 / len(images)
    for i, (kind, image) in enumerate(zip(KINDS, images)):
        ax = fig.add_axes([i * share, (foot + strip) / fh, share, 1 - (foot + strip + head) / fh])
        ax.imshow(image, interpolation="lanczos")
        ax.axis("off")
        title = "waves" if kind == "waves" else "what is left"
        if args.both:
            fig.text(
                (i + 0.5) * share,
                1 - 0.5 * head / fh,
                title,
                fontsize=11,
                va="center",
                ha="center",
                color=style.INK,
            )
        if i < len(CURVES):
            x, y, label = CURVES[i]
            ax = fig.add_axes(
                [(i + 0.05) * share, (foot + 0.22) / fh, 0.90 * share, (strip - 0.42) / fh]
            )
            ax.axhline(0, color="#c9c9c9", lw=0.6)
            ax.plot(x, y, color="#c4c4c4", lw=1.2)
            past = x <= t + 1e-9
            now = np.interp(t, x, y)
            ax.plot(
                np.append(x[past], t),
                np.append(y[past], now),
                color="#257de0",
                lw=1.6,
                solid_capstyle="round",
            )
            ax.plot([t], [now], "o", color="#257de0", ms=4)
            ax.set_xlim(TIMES[0] - 0.02 * (TIMES[-1] - TIMES[0]), TIMES[-1])
            ax.set_ylim(
                *(
                    np.array([min(y.min(), 0), max(y.max(), 0)])
                    + np.array([-0.08, 0.12]) * np.ptp(y)
                )
            )
            ax.spines[["top", "right"]].set_visible(False)
            ax.tick_params(labelsize=7, length=2)
            ax.locator_params(axis="y", nbins=3)
            ax.xaxis.set_major_formatter(lambda v, _: f"{v:g} s")
            ax.yaxis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "−"))
            ax.set_title(label, fontsize=7.5, loc="left", color=style.SOFT, pad=3)

        def bar(x, w, cmap, norm, label, ticks, extend):
            ax = fig.add_axes([(i + x) * share, 0.50 / fh, w * share, 0.11 / fh])
            b = fig.colorbar(
                ScalarMappable(norm, cmap), cax=ax, orientation="horizontal", extend=extend
            )
            b.set_ticks(ticks)
            b.ax.minorticks_off()
            b.ax.tick_params(labelsize=7, length=2)
            b.ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}".replace("-", "−"))
            b.outline.set_visible(False)
            b.set_label(label, fontsize=7.5)

        if kind == "waves":
            bar(
                0.05,
                0.40,
                "sign",
                root(args.limit),
                "vertical velocity of the rock (m/s)",
                signs(args.limit),
                "both",
            )
            bar(
                0.55,
                0.40,
                "size-orange",
                Normalize(0, args.rate),
                "slip rate of the ring fault (m/s)",
                np.linspace(0, args.rate, 4),
                "max",
            )
        else:
            bar(
                0.04,
                0.27,
                "size-orange",
                Normalize(0, args.damage),
                "damage on the cuts",
                np.linspace(0, args.damage, 3),
                "max",
            )
            bar(
                0.365,
                0.27,
                "size-blue",
                Normalize(0, args.slip),
                "slip of the ring fault (m)",
                np.linspace(0, args.slip, 4),
                "max",
            )
            bar(
                0.69,
                0.27,
                "sign",
                root(args.sink),
                "displacement of the sea floor (m)",
                signs(args.sink)[::3],
                "both",
            )
    fig.text(0.015, 1 - 0.5 * head / fh, f"{t:.2f} s", fontsize=13, va="center", color=style.INK)
    if args.lift > 0:
        fig.text(
            0.985,
            1 - 0.5 * head / fh,
            f"sea surface × {args.lift:g}, a line every {args.lines * 100:g} cm",
            fontsize=7.5,
            va="center",
            ha="right",
            color=style.SOFT,
        )
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    return k


SCENE, TIMES = sc.load(args, [QUANTITY[k] for k in KINDS])
CURVES = curves()


def box():
    """What the block takes of the picture, with some room for the sea surface."""
    SCENE["probed"] = SCENE[QUANTITY[KINDS[0]]]
    image = sc.draw(SCENE, TIMES[len(TIMES) // 2], args, KINDS[0])
    ink = np.any(image < 250, -1)
    rows, columns = np.where(ink.any(1))[0], np.where(ink.any(0))[0]
    room = 24
    return slice(max(rows[0] - room, 0), rows[-1] + room), slice(
        max(columns[0] - room, 0), columns[-1] + room
    )


def crop(queue):
    queue.put(box())


if __name__ == "__main__":
    context = multiprocessing.get_context(
        "fork"
    )  # the scene is there in every process; each opens its own window
    queue = context.Queue()
    probe = context.Process(target=crop, args=(queue,))
    probe.start()
    where = queue.get(timeout=120)
    probe.join()
    if args.still is not None:
        out = args.out.rsplit(".", 1)[0] + ".png"
        with context.Pool(1) as pool:
            pool.map(frame, [(args.still, TIMES[args.still], out, where)])
        print(out)
        raise SystemExit
    with tempfile.TemporaryDirectory(prefix="movie-") as folder:
        jobs = [(k, t, f"{folder}/{k:04d}.png", where) for k, t in enumerate(TIMES)]
        with context.Pool(args.jobs) as pool:
            for k in pool.imap_unordered(frame, jobs):
                pass
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-framerate",
                str(args.rate_of_frames),
                "-i",
                f"{folder}/%04d.png",
                "-c:v",
                "libx264",
                "-preset",
                "slow",
                "-crf",
                str(args.quality),
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                args.out,
            ],
            check=True,
        )
    print(args.out, len(TIMES), "frames", f"{Path(args.out).stat().st_size / 1e6:.1f} MB")
