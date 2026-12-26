#!/usr/bin/env python3
"""movie.py RUN OUT.mp4 [options]: the globe of globe.py as a movie. Beside it are the slip rate along the stripe that breaks
first, later the globe from the north, and the radial velocity along the great circle that follows the stripes, up to the time
of the picture. The colors get stronger while the waves spread and weaken, and their scale goes along.
"""

import argparse
import multiprocessing
import subprocess
import tempfile
from pathlib import Path

import matplotlib
import numpy as np

import fig_waves
import globe as gl
import model as m
import render
import fig_section
import style

matplotlib.use("Agg")
import matplotlib.pyplot as plt

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("run")
parser.add_argument("out")
parser.add_argument(
    "--times",
    default="0:60:1,60:600:2",
    help="FIRST:LAST:STEP of the pictures, parts separated by commas",
)
parser.add_argument("--stripe", default="Baghdad")
parser.add_argument(
    "--gain",
    type=float,
    default=5.0,
    help="how many times as strong the colors get for the velocity",
)
parser.add_argument("--fade", default="60:120", help="FIRST:LAST, the time over which they do, s")
parser.add_argument(
    "--north",
    type=float,
    default=70.0,
    help="when the globe from the north takes the place of the slip rate, s",
)
parser.add_argument("--rate-of-frames", type=float, default=15.0)
parser.add_argument("--jobs", type=int, default=4)
parser.add_argument("--still", type=int, default=None, help="only this picture, as OUT.png")
parser.add_argument("--quality", type=int, default=15, help="of H.264: smaller is better")
parser.add_argument(
    "--hold", type=float, default=2.0, help="how long the first and the last picture stand still, s"
)
args = gl.options(parser).parse_args()
PIXELS, DPI = (1920, 1080), 160
FADE = [float(v) for v in args.fade.split(":")]


def schedule(text):
    times, steps = [], []
    for part in text.split(","):
        first, last, step = (float(v) for v in part.split(":"))
        t = np.arange(first, last - step / 2, step)
        times += list(t)
        steps += [step] * len(t)
    return times + [last], steps + [step]


def strongest(t):
    """The radial velocity of the strongest color at a time."""
    return args.limit * args.gain ** -np.clip((t - FADE[0]) / (FADE[1] - FADE[0]), 0.0, 1.0)


def along(traces, stripe):
    """The slip rate along a stripe at the surface at all times of the fault output."""
    i = [s.name for s in m.STRIPES].index(stripe)
    whole = traces.f["PointData/SRs"].shape[0] // traces.n
    times = traces.times[:whole]
    return times, traces.where[i][0] / 1e3, np.array([traces.rate(t)[i] for t in times])


TIMES, STEPS = schedule(args.times)
if args.still is not None:
    chosen = [args.still]
else:
    chosen = list(range(len(TIMES)))
GLOBE = gl.Globe(args.run, sorted({TIMES[k] for k in chosen}), args.parts)
RATE = along(GLOBE.traces, args.stripe)
ANGLE, DIRECTIONS = fig_section.circle(m.SHEAR_ANGLE)
LINE = fig_section.Line(gl.Shells(f"{args.run}/enceladus-surface.vtkhdf", parts=6), DIRECTIONS)
SEEN = GLOBE.shells.times[: GLOBE.shells.step(TIMES[chosen[-1]]) + 1]
LIMITS = np.array([[strongest(t)] for t in SEEN])
RECORD = render.signed_root(np.array([LINE(t) for t in SEEN]), LIMITS)


def past(ax, x, times, values, now, cmap, vmin, vmax, end):
    """A picture of values (time, place) up to now."""
    k = times <= now + 1e-9
    if k.sum() > 1:
        ax.pcolormesh(
            x,
            times[k],
            values[k],
            cmap=cmap,
            vmin=vmin,
            vmax=vmax,
            shading="gouraud",
            rasterized=True,
        )
    ax.axhline(now, color=style.INK, lw=0.8)
    ax.set_xlim(x[0], x[-1])
    ax.set_ylim(0, end)
    ax.tick_params(labelsize=7, length=2)


def slip_rate(fig, place, t):
    ax = fig.add_axes(place)
    times, x, rate = RATE
    past(ax, x, times, rate, t, "size-orange", 0, args.rate, min(args.north, TIMES[-1]))
    ax.set_title(f"Slip rate along {args.stripe} Sulcus", fontsize=9, color=style.INK)
    ax.set_xlabel("km from its middle", fontsize=7.5)
    ax.set_ylabel("time (s)", fontsize=7.5)


def other_side(fig, bottom, t):
    high = 0.985 - bottom
    wide = high * PIXELS[1] / PIXELS[0]
    ax = fig.add_axes([0.80 - wide / 2, bottom, wide, high])
    # it is half as large, so its lines are drawn twice as wide
    small = argparse.Namespace(**{**vars(args), "scale": 2.0 * args.scale})
    ax.imshow(gl.draw(GLOBE, t, small, north=True, limit=strongest(t)), interpolation="lanczos")
    ax.axis("off")
    fig.text(0.625, 0.965, "from the north", fontsize=9, va="center", color=style.INK)


def frame(job):
    k, out = job
    t = TIMES[k]
    limit = strongest(t)
    plt.rcParams.update(style.RC)
    fig = plt.figure(figsize=(PIXELS[0] / DPI, PIXELS[1] / DPI), dpi=DPI)
    wide = PIXELS[1] / PIXELS[0]
    ax = fig.add_axes([0.0, 0.085, 0.915 * wide, 0.915])
    marks = gl.names(GLOBE)
    image, at = gl.draw(GLOBE, t, args, np.array([q for _, q in marks]), limit=limit)
    ax.imshow(image, interpolation="lanczos")
    ax.axis("off")
    if t < 10.0:
        fig_waves.write(ax, marks, at, min(1.0, (10.0 - t) / 4.0))
    fig.text(0.012, 0.965, f"{t:.0f} s", fontsize=16, va="center", color=style.INK)
    speed = STEPS[k] * args.rate_of_frames
    about = f"{speed:.0f} times as fast as in nature\nfrom the south"
    fig.text(0.012, 0.938, about, fontsize=7.5, va="top", linespacing=1.5, color=style.SOFT)
    scales = argparse.Namespace(limit=limit, rate=args.rate)
    fig_waves.bars(fig, scales, 0.03, 0.53, 0.082, 0.014, 0.85)
    left, width = 0.625, 0.352
    # one goes over six pictures, and the other one comes over the next six
    turn = np.clip((t - args.north) / STEPS[k] / 6.0, -1.0, 1.0)
    if turn < 0.0:
        slip_rate(fig, [left, 0.60, width, 0.335], t)
    else:
        other_side(fig, 0.525, t)
    if abs(turn) < 1.0:
        veil = dict(transform=fig.transFigure, facecolor="white", edgecolor="none", zorder=50)
        fig.add_artist(plt.Rectangle((0.57, 0.515), 0.43, 0.485, alpha=1.0 - abs(turn), **veil))
    ax = fig.add_axes([left, 0.085, width, 0.37])
    past(ax, ANGLE, SEEN, RECORD, t, "sign", 0, 1, TIMES[-1])
    title = "Radial velocity on the great circle along the stripes, colors as on the globe"
    ax.set_title(title, fontsize=8, color=style.INK)
    ax.set_xticks(
        np.arange(-180, 181, 90), ["north pole", "equator", "south pole", "equator", "north pole"]
    )
    ax.get_xticklabels()[0].set_ha("left")
    ax.get_xticklabels()[-1].set_ha("right")
    ax.set_ylabel("time (s)", fontsize=7.5)
    fig.savefig(out, dpi=DPI)
    plt.close(fig)
    return k


if args.still is not None:
    frame((args.still, args.out))
    print(args.out)
else:
    with tempfile.TemporaryDirectory(dir=Path(args.out).parent) as d:
        jobs = [(k, f"{d}/{k:05d}.png") for k in chosen]
        with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
            for n, _ in enumerate(pool.imap_unordered(frame, jobs), 1):
                if n % 20 == 0 or n == len(jobs):
                    print(n, "of", len(jobs), flush=True)
        still = (
            f"start_mode=clone:start_duration={args.hold}:stop_mode=clone:stop_duration={args.hold}"
        )
        # the smooth shades need more bits than usual, they show steps of the colors otherwise
        coded = (
            f"-c:v libx264 -crf {args.quality} -preset slow -x264-params aq-mode=3:deblock=-1,-1"
        )
        coded += " -pix_fmt yuv420p -movflags +faststart"
        pictures = ["-framerate", str(args.rate_of_frames), "-i", f"{d}/%05d.png"]
        command = ["ffmpeg", "-y", "-loglevel", "error", *pictures, "-vf", f"tpad={still}"]
        subprocess.run([*command, *coded.split(), args.out], check=True)
    print(args.out)
