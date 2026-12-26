#!/usr/bin/env python3
"""Takes what the pictures need out of a VTKHDF output of SeisSol: some arrays, some steps, some cells, in single
precision. The output can belong to a run that still goes on."""

import argparse

import h5py
import numpy as np

import inputs

# the lengths of vectors
DERIVED = {"SR": ("SRs", "SRd"), "v": ("v1", "v2", "v3"), "Sl": ("Sls", "Sld")}

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source")
parser.add_argument("out")
parser.add_argument(
    "arrays",
    help="separated by commas; also SR, Sl and v, the sizes of the slip rate, the slip and the velocity",
)
parser.add_argument(
    "--steps", default="::", help="FIRST:LAST:STEP, counted from zero (default: all)"
)
parser.add_argument(
    "--walls",
    action="store_true",
    help="only the cells that the scene of fig_waves.py and movie.py cuts",
)
parser.add_argument(
    "--gap", type=float, default=100.0, help="the angle of the piece that the scene cuts out"
)
parser.add_argument("--radius", type=float, default=7000.0, help="of the scene, m")
args = parser.parse_args()
source, out, arrays = args.source, args.out, args.arrays
steps = slice(*(int(v) if v else None for v in args.steps.split(":")))
start = np.degrees(np.arctan2(*inputs.start_point()[[1, 0]]))
walls = [start - args.gap / 2, start + args.gap / 2, args.radius] if args.walls else None


def near_walls(corners):
    """Which cells (their corners, of the shape (cells, 4, 3)) the walls cut, with some room for curved faces."""
    size = np.linalg.norm(corners.max(1) - corners.min(1), axis=1)
    room = 0.1 * size + 5.0
    r = np.hypot(corners[..., 0], corners[..., 1])
    hit = (r.min(1) - room < walls[2]) & (r.max(1) + room > walls[2])
    for a in np.radians(walls[:2]):
        off = corners[..., 1] * np.cos(a) - corners[..., 0] * np.sin(a)
        along = corners[..., 0] * np.cos(a) + corners[..., 1] * np.sin(a)
        hit |= (off.min(1) - room < 0) & (off.max(1) + room > 0) & (along.max(1) + room > 0)
    return hit & (r.min(1) - room < walls[2])


with h5py.File(source, "r", locking=False) as f, h5py.File(out, "w") as g:
    a = f["VTKHDF"]
    b = g.create_group("VTKHDF")
    b.attrs.create("Type", np.bytes_("UnstructuredGrid"))
    b.attrs["Version"] = np.array([2, 0])
    n = int(a["NumberOfPoints"][0])
    offsets = a["Steps/PointDataOffsets"]
    names = [name for name in arrays.split(",") if DERIVED.get(name, (name,))[0] in a["PointData"]]
    times = a["Steps/Values"][:]
    # a run that still goes on: only the steps that are complete
    # (the groups hold named types as well)
    data = lambda group: [k for k, v in group.items() if isinstance(v, h5py.Dataset)]
    whole = min(a["PointData"][name].shape[0] // n for name in data(a["PointData"]))
    chosen = list(range(len(times)))[:whole][steps]
    if walls:
        nodes = a["Connectivity"][:].reshape(len(a["Types"]), -1)  # cells of one kind
        points = a["Points"][:n]
        cells = near_walls(points[nodes[:, :4]].astype(float))
        used, new = np.unique(nodes[cells], return_inverse=True)
        b["Connectivity"] = new.reshape(-1).astype(np.int64)
        b["Offsets"] = np.arange(cells.sum() + 1, dtype=np.int64) * nodes.shape[1]
        b["Types"] = a["Types"][:][cells]
        b["NumberOfCells"], b["NumberOfPoints"], b["NumberOfConnectivityIds"] = (
            [cells.sum()],
            [len(used)],
            [new.size],
        )
        b["Points"] = points[used].astype(np.float32)
        print(cells.sum(), "of", len(cells), "cells")
    else:
        cells, used = slice(None), slice(None)
        for name in (
            "Connectivity",
            "NumberOfCells",
            "NumberOfConnectivityIds",
            "NumberOfPoints",
            "Offsets",
            "Types",
        ):
            b[name] = a[name][:]
        b["Points"] = a["Points"][:n].astype(np.float32)
    kept = len(b["Points"])
    for name in data(a["CellData"]):
        b[f"CellData/{name}"] = a[f"CellData/{name}"][:][cells]
    s = b.create_group("Steps")
    s.attrs["NSteps"] = len(chosen)
    s["Values"] = times[chosen]
    zeros = np.zeros(len(chosen), np.int64)
    s["PartOffsets"], s["NumberOfParts"], s["PointOffsets"] = zeros, zeros + 1, zeros
    s["CellOffsets"], s["ConnectivityIdOffsets"] = zeros[:, None], zeros[:, None]
    for name in data(a["CellData"]):
        s[f"CellDataOffsets/{name}"] = zeros
    for name in names:
        d = b.create_dataset(f"PointData/{name}", (len(chosen) * kept,), np.float32)
        parts = DERIVED.get(name, (name,))
        for i, step in enumerate(chosen):
            values = []
            for part in parts:
                o = int(offsets[part][step])
                values.append(a[f"PointData/{part}"][o : o + n])
            v = values[0] if len(values) == 1 else np.sqrt(sum(v**2 for v in values))
            d[i * kept : (i + 1) * kept] = v[used]
        s[f"PointDataOffsets/{name}"] = np.arange(len(chosen)) * kept
print(len(chosen), "steps", times[chosen][:1], "...", times[chosen][-1:], "of", names)
