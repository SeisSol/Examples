#!/usr/bin/env python3
"""fig_rupture.py FAULT.vtkhdf OUT.png TIME...: the ring fault rolled out, from above: the slip rate at the times, then
the rupture time, the slip and the pore pressure at the end."""

import sys

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import rolled
import style

source, out, *times = sys.argv[1:]
times = [float(t) for t in times]
f = h5py.File(source)["VTKHDF"]
n = int(f["NumberOfPoints"][0])
t = f["Steps/Values"][:]
data = {k: v for k, v in f["PointData"].items() if isinstance(v, h5py.Dataset)}
get = lambda name, step: data[name][step * n : (step + 1) * n]

tri, nodes = rolled.triangles(f["Points"][:n])
along, _, heights = rolled.grid()

plt.rcParams.update(style.RC)
rows = len(times) + 3
fig, axes = plt.subplots(
    rows, 1, figsize=(8.4, 0.98 * rows + 0.7), sharex=True, sharey=True, layout="constrained"
)
SR = [get("SR", int(np.argmin(np.abs(t - time)))) for time in times]
top = max(np.quantile(v, 0.999) for v in SR)
last = len(t) - 1
panels = [
    (f"{time:.1f} s", v, "size-orange", 0, top, "slip rate (m/s)") for time, v in zip(times, SR)
]
slip = get("Sl", last) if "Sl" in data else get("ASl", last)
rt = get("RT", last).copy()
rt[rt <= 0] = np.nan
panels.append(("rupture time", rt, "size-blue_r", 0, np.nanmax(rt), "s"))
panels.append(
    (f"slip after {t[last]:.0f} s", slip, "size-orange", 0, np.quantile(slip, 0.999), "m")
)
pf = -get("P_f", last) / 1e6
panels.append(
    (f"pore pressure after {t[last]:.0f} s", pf, "size-blue", 0, np.quantile(pf, 0.999), "MPa")
)
from matplotlib import colormaps

if "size-blue_r" not in colormaps:
    colormaps.register(style.BLUE.reversed("size-blue_r"))
groups = {}
for ax, (title, v, cmap, low, high, unit) in zip(axes, panels):
    v = np.ma.masked_invalid(v)
    if title == "rupture time":
        arrival = np.ma.masked_greater(
            rolled.fronts(f["Points"][:n], np.nan_to_num(rt), 10 * high), high
        )
        image = ax.pcolormesh(
            along / 1e3,
            heights / 1e3,
            arrival,
            cmap=cmap,
            vmin=low,
            vmax=high,
            shading="gouraud",
            rasterized=True,
        )
        ax.contour(
            along / 1e3,
            heights / 1e3,
            arrival,
            levels=np.arange(0.5, high, 0.5),
            colors="white",
            linewidths=0.6,
        )
    else:
        image = ax.tripcolor(
            tri, v[nodes], cmap=cmap, vmin=low, vmax=high, shading="gouraud", rasterized=True
        )
    ax.set_title(title, pad=2)
    ax.set_xlim(-rolled.TOTAL / 2e3, rolled.TOTAL / 2e3)
    ax.set_ylabel("height (km)")
    ax.spines[["top", "right"]].set_visible(False)
    groups.setdefault((unit, cmap), []).append((ax, image))
for (unit, cmap), members in groups.items():
    bar = fig.colorbar(
        members[0][1],
        ax=[a for a, _ in members],
        pad=0.01,
        aspect=6 if len(members) == 1 else 28,
        shrink=0.95,
    )
    bar.set_label(unit)
    bar.outline.set_visible(False)
axes[-1].set_xlabel(
    "distance along the ring from where the rupture starts (km), counterclockwise from above"
)
fig.savefig(out, dpi=170)
print(
    f"last step {t[last]:.2f} s; largest slip {slip.max():.2f} m, mean {slip.mean():.2f} m; largest slip rate {max(v.max() for v in SR):.1f} m/s; "
    f"ruptured {np.mean(~np.isnan(rt)):.2f}; pore pressure up to {pf.max():.1f} MPa"
)
