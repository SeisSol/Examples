#!/usr/bin/env python3
"""globe.py RUN OUT.png TIME...: Enceladus with the south pole on top, opened in front of the tiger stripes down to the core:
the radial velocity on its surface, in the ice and the ocean, and on the core, and the slip rate along the stripes.

All surfaces are those of model.py. The values come from the outputs of SeisSol, by the shape functions of their faces and
cells. RUN is the directory of the output files."""

import argparse

import h5py
import numpy as np

import model as m
import render
import style  # noqa: F401 (the color maps)
from probe import Volume


class Cut:
    """The piece that is cut out, x > CUT and y > CUT, and its two planes."""

    # the name of the plane, along what it runs from the corner of the piece, and the normal into the piece
    SIDES = (
        ("x", np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0])),
        ("y", np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
    )
    CORNER = np.array([m.CUT, m.CUT, 0.0])

    def planes(self):
        return [(self.CORNER, inward) for _, _, inward in self.SIDES]

    def arc(self, side, shape, count):
        """The curve in which a plane cuts a surface of model.py, from the south to the north."""
        u, q = self.SIDES[side][1], self.CORNER
        a = ((u / shape.axes) ** 2).sum()
        b = (u * q / shape.axes**2).sum()
        c = ((q / shape.axes) ** 2).sum()
        size = np.sqrt(1.0 - c + b * b / a)
        middle, wide, high = -b / a, size / np.sqrt(a), size * shape.axes[2]
        end = np.arccos(np.clip(-middle / wide, -1.0, 1.0))
        t = np.linspace(-end, end, count)
        s, z = middle + wide * np.cos(t), shape.center[2] + high * np.sin(t)
        return q + s[:, None] * u + z[:, None] * np.array([0.0, 0.0, 1.0])

    def wall(self, side, inner, outer, along, across):
        """The points of a plane between two surfaces: (across, along, 3)."""
        low, high = (self.arc(side, shape, along) for shape in (inner, outer))
        share = np.linspace(0.0, 1.0, across)[:, None, None]
        return low + share * (high - low)


LAYERS = {"ocean": (m.CORE, m.ICE_BASE), "ice": (m.ICE_BASE, m.SURFACE)}


class Shells:
    """The surface output: the surface of the moon, the lower side of the ice and the core, in finer triangles."""

    def __init__(self, source, parts=8):
        f = h5py.File(source, "r", locking=False)["VTKHDF"]
        self.f, self.n = f, int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        points = f["Points"][: self.n].astype(float)
        cells = f["Connectivity"][:].reshape(-1, 6)
        flag = f["CellData/locationFlag"][: len(cells)]
        center = points[cells].mean(1)
        core = np.linalg.norm(center, axis=1) < 0.5 * (
            m.CORE.radius(center) + m.ICE_BASE.radius(center)
        )
        # 2: a free surface; 0: the solid side of an interface between a solid and a fluid
        self.cells = {
            "surface": cells[flag == 2],
            "core": cells[(flag == 0) & core],
            "base": cells[(flag == 0) & ~core],
        }
        self.weights, self.small = render.split(parts)
        self.points = points

    def fine(self, name, v):
        """Values at the nodes of all faces, at the points of the finer triangles of a surface."""
        return np.einsum("pk,ck...->cp...", self.weights, v[self.cells[name]])

    def shape(self, name):
        """(points, normals, triangles) of a surface."""
        p = self.fine(name, self.points)
        solid = {"surface": m.SURFACE, "core": m.CORE, "base": m.ICE_BASE}[name]
        n = (p - solid.center) / solid.axes**2
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        k = p.shape[1]
        return p, n, (self.small + k * np.arange(p.shape[0])[:, None, None]).reshape(-1, 3)

    def step(self, time):
        i = int(np.argmin(np.abs(self.times - time)))
        if abs(self.times[i] - time) > 0.51 * np.diff(self.times[:2])[0] or (i + 1) * self.n > len(
            self.f["PointData/v1"]
        ):
            raise ValueError(f"the outputs have no step at {time} s")
        return i

    def radial(self, name, time, of="v"):
        """The radial part of the velocity, or of the displacement (of="u")."""
        i = self.step(time)
        v = np.stack(
            [self.f["PointData"][f"{of}{k}"][i * self.n : (i + 1) * self.n] for k in (1, 2, 3)], -1
        )
        r = self.points / np.linalg.norm(self.points, axis=1, keepdims=True)
        return self.fine(name, (v * r).sum(1))


class Traces:
    """The stripes at the surface: their curves, and the values of the fault output along them."""

    def __init__(self, source, spacing=500.0):
        f = h5py.File(source, "r", locking=False)["VTKHDF"]
        self.f, self.n = f, int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        points = f["Points"][: self.n].astype(float)
        top = m.SURFACE.radius(points) - np.linalg.norm(points, axis=1) < 60.0
        flat = m.on_plane(points)
        near = np.argmin([stripe.distance(flat) for stripe in m.STRIPES], axis=0)
        self.paths, self.where = [], []
        for i, stripe in enumerate(m.STRIPES):
            s = np.linspace(-stripe.half, stripe.half, int(2 * stripe.half / spacing) + 1)
            p = m.from_plane(stripe.curve(s), 1.0)
            self.paths.append(p * m.SURFACE.radius(p)[:, None])
            k = np.flatnonzero(top & (near == i))
            at = stripe.along(flat[k])[0]
            order = np.argsort(at)
            self.where.append((s, at[order], k[order]))

    def rate(self, time):
        i = int(np.argmin(np.abs(self.times - time)))
        get = lambda name: self.f["PointData"][name][i * self.n : (i + 1) * self.n].astype(float)
        v = np.hypot(get("SRs"), get("SRd"))
        return [np.interp(s, at, v[k]) for s, at, k in self.where]


def radial(points, v):
    r = points / np.linalg.norm(points, axis=-1, keepdims=True)
    return (r * v).sum(-1)


class Globe:
    """Everything that a picture needs, at the times that it shows."""

    def __init__(self, run, times, parts=8, along=1400, across=(110, 70)):
        self.cut = Cut()
        self.shells = Shells(f"{run}/enceladus-surface.vtkhdf", parts)
        self.traces = Traces(f"{run}/enceladus-fault.vtkhdf")
        self.shapes = {name: self.shells.shape(name) for name in ("surface", "core")}
        self.walls = []
        for name, count in zip(LAYERS, across):
            for side in (0, 1):
                volume = Volume(f"{run}/enceladus-{name}-{Cut.SIDES[side][0]}.vtkhdf")
                p = self.cut.wall(side, *LAYERS[name], along, count)
                # (a point on a boundary lies in the cells of either side, or in none: values from just beside it)
                share = np.clip(np.linspace(0, 1, count), 0.004, 0.996)[:, None, None]
                at = p[0] + share * (p[-1] - p[0])
                arrays = {
                    f"{t}/{k}": volume.values(k, t) for t in times for k in ("v1", "v2", "v3")
                }
                got = volume.probe(at, arrays)
                values = {
                    t: radial(at, np.stack([got[f"{t}/{k}"] for k in ("v1", "v2", "v3")], -1))
                    for t in times
                }
                self.walls.append((p, render.sheet(along, count), values))

    def edges(self):
        """The outlines of the walls."""
        paths = []
        for side in (0, 1):
            arcs = [self.cut.arc(side, shape, 600) for shape in (m.CORE, m.ICE_BASE, m.SURFACE)]
            paths += arcs
            paths += [np.stack([arcs[0][end], arcs[-1][end]]) for end in (0, -1)]
        return paths


def draw(globe, time, args, marks=None, north=False, limit=None):
    """One picture, from the south or from the north, and where the points of `marks` are in it."""
    from matplotlib import colormaps

    picture = render.Picture(args.width, args.height)
    a, e = np.radians(args.azimuth), np.radians(args.latitude)
    pole = 1.0 if north else -1.0
    towards = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), pole * np.sin(e)])
    up = np.array([0.0, 0.0, pole])
    right = np.cross(up, towards) / np.linalg.norm(np.cross(up, towards))
    above = np.cross(towards, right)
    picture.light(towards - 0.8 * right + 0.9 * above, 0.95)
    sign = lambda v: colormaps["sign"](render.signed_root(v, limit or args.limit))
    for name in ("surface", "core"):
        p, n, triangles = globe.shapes[name]
        data = render.polydata(p, triangles, sign(globe.shells.radial(name, time)), n)
        if name == "surface":
            data = render.without(data, globe.cut.planes())
        picture.add(data, ambient=0.62, diffuse=0.42)
    for p, cells, values in globe.walls:
        picture.add(render.polydata(p, cells, sign(values[time])), ambient=0.97, diffuse=0.0)
    pixel = 2.0 * 1500.0e3 * np.tan(np.radians(args.angle / 2)) / args.height * args.scale
    ink = dict(color=(0.15, 0.15, 0.15), ambient=1.0, diffuse=0.0)
    picture.add(render.tubes(globe.edges(), 0.55 * pixel), **ink)
    paths = [p + pixel * towards for p in globe.traces.paths]
    picture.add(render.tubes(paths, 0.8 * pixel), **ink)
    slips, colors = [], []
    for p, v in zip(paths, globe.traces.rate(time)):
        on = v > 0.02 * args.rate
        for part in np.split(np.arange(len(p)), np.flatnonzero(np.diff(on.astype(int))) + 1):
            if on[part[0]] and len(part) > 1:
                slips.append(p[part] + pixel * towards)
                colors.append(
                    colormaps["size-orange"](np.clip(0.35 + 0.65 * v[part] / args.rate, 0, 1))
                )
    if slips:
        picture.add(render.tubes(slips, 2.6 * pixel, colors), ambient=0.9, diffuse=0.15)
    picture.camera(towards, 1500.0e3, (0.0, 0.0, 0.0), up, args.angle)
    image = picture.image()
    return image if marks is None else (image, picture.on_screen(marks))


def names(globe, north=False):
    """What the walls and the stripes are, and where to write it; from the north, there are no stripes to see."""
    wall = lambda name: globe.cut.wall(1, *LAYERS[name], 201, 3)[1][110]
    a, e = np.radians(m.SHEAR_ANGLE + 90.0), np.radians(10.0 if north else -10.0)
    front = np.array([np.cos(a) * np.cos(e), np.sin(a) * np.cos(e), np.sin(e)])
    marks = [("ice", wall("ice")), ("ocean", wall("ocean")), ("core", front * m.CORE.radius(front))]
    if not north:
        marks += [(stripe.name, path[-1]) for stripe, path in zip(m.STRIPES, globe.traces.paths)]
    return marks


def options(parser):
    add = parser.add_argument
    add("--limit", type=float, default=0.02, help="the radial velocity of the strongest color, m/s")
    add("--rate", type=float, default=0.2, help="the slip rate of the strongest color, m/s")
    add("--azimuth", type=float, default=m.SHEAR_ANGLE + 90.0, help="of the camera, degrees from x")
    add("--latitude", type=float, default=52.0, help="of the camera, degrees south")
    add("--angle", type=float, default=20.5)
    add("--width", type=int, default=1100)
    add("--height", type=int, default=1100)
    add("--scale", type=float, default=1.0, help="of the widths of the lines")
    add(
        "--parts",
        type=int,
        default=8,
        help="a face of the mesh is drawn as this many squared triangles",
    )
    return parser


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("out")
    parser.add_argument("times", type=float, nargs="+")
    args = options(parser).parse_args()
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    globe = Globe(args.run, args.times, args.parts)
    for k, t in enumerate(args.times):
        out = args.out if len(args.times) == 1 else args.out.replace(".png", f"-{k:03d}.png")
        plt.imsave(out, draw(globe, t, args))
        print(out, t)


if __name__ == "__main__":
    main()
