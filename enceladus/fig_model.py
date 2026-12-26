#!/usr/bin/env python3
"""fig_model.py MESH OUT.png: the materials and the cells of the mesh: the moon opened to its axis, with the south pole on
top, and a section across the tiger stripes."""

import argparse

import h5py
import matplotlib
import numpy as np
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import to_rgb
from matplotlib.patches import Rectangle

import cutting
import model as m
import render
import style
from globe import Cut

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# what computes in the groups (see inputs.py), and their colors
ABOUT = {
    m.ICE: ("Ice", "viscoelastic, order 5, single precision", "#e4edf2"),
    m.WEAK: ("Ice around the stripes", "damage model, order 4, double precision", "#f8d06b"),
    m.OCEAN: ("Ocean", "acoustic, order 6, single precision", "#a9d2f7"),
    m.POROUS: ("Porous top of the core", "poroelastic, order 4, double precision", "#ea8bc0"),
    m.CORE_ROCK: ("Core", "viscoelastic, order 5, single precision", "#d8c4b0"),
}
STRIPE, LINE, EDGE = "#bf4a13", "#8b979e", "#3a3a3a"
FREE_SURFACE, RUPTURE = 1, 3


class Mesh:
    """The cells of a mesh file as tetrahedra of order two (cells, 10, 3), and their faces, each one once."""

    def __init__(self, source):
        with h5py.File(source, "r") as f:
            corners = f["connect"][:].astype(np.int64)
            p = f["geometry"][:][corners]
            self.group = f["group"][:].astype(int)
            self.curved = f["order"][:] > 1
            bent = f["geometry_ho"][:].reshape(-1, 6, 3)
            boundary = f["boundary"][:]
        # the file has the middles of the edges in the order of gmsh, which swaps the last two
        middle = np.stack([0.5 * (p[:, a] + p[:, b]) for a, b in cutting.EDGES], 1)
        middle[self.curved] = bent[:, [0, 1, 2, 3, 5, 4]]
        self.nodes = np.concatenate([p, middle], 1)
        # and the last two faces of a cell the other way round than cutting.FACES (see mesh.py)
        tags = np.stack([(boundary >> (8 * i)) & 0xFF for i in (0, 1, 3, 2)], 1).reshape(-1)
        ids = np.sort(corners[:, np.array(cutting.FACES)], -1).reshape(-1, 3)
        _, first, inverse = np.unique(ids, axis=0, return_index=True, return_inverse=True)
        low, high = np.full(len(first), 99), np.zeros(len(first), int)
        group = np.repeat(self.group, 4)
        np.minimum.at(low, inverse.reshape(-1), group)
        np.maximum.at(high, inverse.reshape(-1), group)
        self.faces = self.nodes[first // 4][
            np.arange(len(first))[:, None], cutting.FACE_NODES[first % 4]
        ]
        self.tag, self.inside, self.between = tags[first], low, low != high
        # faces whose lines would hide the colors
        self.small = np.linalg.norm(self.faces[:, 1] - self.faces[:, 0], axis=1) < 3.0e3


def colors_of(groups):
    table = np.ones((max(ABOUT) + 1, 3))
    for g, (_, _, color) in ABOUT.items():
        table[g] = to_rgb(color)
    return table[groups]


class Opened(Cut):
    """The moon opened to the axis."""

    CORNER = np.array([0.0, 0.0, 0.0])


def outline(faces, parts=6):
    """The three edges of each face, as paths."""
    s = np.linspace(0, 1, parts + 1)[:, None]
    for i, j, c in ((0, 1, 3), (1, 2, 4), (2, 0, 5)):
        a, b, middle = (faces[:, k][:, None] for k in (i, j, c))
        yield a * (1 - s) * (1 - 2 * s) + middle * 4 * s * (1 - s) + b * s * (2 * s - 1)


def globe(mesh, args):
    picture = render.Picture(args.width, args.width)
    a, e = np.radians(args.azimuth), np.radians(args.latitude)
    towards = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), -np.sin(e)])
    up = np.array([0.0, 0.0, -1.0])
    right = np.cross(up, towards) / np.linalg.norm(np.cross(up, towards))
    picture.light(towards - 0.8 * right + 0.9 * np.cross(towards, right), 0.95)
    cut = Opened()
    pixel = 2.0 * 1500.0e3 * np.tan(np.radians(args.angle / 2)) / args.width
    ink = dict(ambient=1.0, diffuse=0.0)
    # the surface, its cells and the stripes
    chosen = mesh.tag == FREE_SURFACE
    faces, group = mesh.faces[chosen], mesh.inside[chosen]
    turned = (
        np.einsum(
            "fd,fd->f", np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]), faces[:, 0]
        )
        < 0
    )
    faces[turned] = faces[turned][:, [0, 2, 1, 5, 4, 3]]
    weights, small = render.split(6)
    p = np.einsum("pk,ckd->cpd", weights, faces)
    n = p / m.SURFACE.axes**2
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    k = p.shape[1]
    triangles = (small + k * np.arange(len(p))[:, None, None]).reshape(-1, 3)
    data = render.polydata(p, triangles, np.repeat(colors_of(group)[:, None], k, 1), n)
    picture.add(render.without(data, cut.planes()), ambient=0.70, diffuse=0.34)
    paths = np.concatenate(list(outline(faces)))
    seen = ~((paths[..., 0] > 0) & (paths[..., 1] > 0)).any(1) & ((paths @ towards).max(1) > 0)
    picture.add(render.tubes(list(paths[seen]), 0.28 * pixel), color=to_rgb(LINE), **ink)
    # the walls, down to the axis
    for side, (_, along, normal) in enumerate(cut.SIDES):
        half = [(np.zeros(3), -along)]
        pieces, owners = cutting.cut_cells(mesh.nodes, np.zeros(3), normal)
        colors = np.repeat(colors_of(mesh.group[owners])[:, None], 3, 1) * (0.95 if side else 1.0)
        number = np.arange(3 * len(pieces)).reshape(-1, 3)
        picture.add(render.without(render.polydata(pieces, number, colors), half), **ink)
        lines, owners = cutting.cut_faces(mesh.faces, np.zeros(3), normal)
        for kind, width, color in (
            (~mesh.between & ~mesh.small, 0.30, "#6f6f6f"),
            (~mesh.between & mesh.small, 0.12, "#8f8f8f"),
            (mesh.between, 0.75, EDGE),
        ):
            chosen = kind[owners] & ((lines @ along).min(1) > 0)
            picture.add(
                render.tubes(list(lines[chosen]), width * pixel), color=to_rgb(color), **ink
            )
        picture.add(
            render.tubes([cut.arc(side, m.SURFACE, 800)], 0.9 * pixel), color=to_rgb(EDGE), **ink
        )
    pole = np.array([0.0, 0.0, 1.0])
    axis = np.array([-pole * m.SURFACE.radius(-pole), pole * m.SURFACE.radius(pole)])
    picture.add(render.tubes([axis], 0.7 * pixel), color=to_rgb(EDGE), **ink)
    traces = []
    for stripe in m.STRIPES:
        q = m.from_plane(stripe.curve(np.linspace(-stripe.half, stripe.half, 400)), 1.0)
        q = q * m.SURFACE.radius(q)[:, None]
        kept = ~((q[:, 0] > 0) & (q[:, 1] > 0))
        for part in np.split(np.arange(len(q)), np.flatnonzero(np.diff(kept.astype(int))) + 1):
            if kept[part[0]] and len(part) > 1:
                traces.append(q[part] + pixel * towards)
    picture.add(render.tubes(traces, 1.6 * pixel), color=to_rgb(STRIPE), **ink)
    picture.camera(towards, 1500.0e3, (0.0, 0.0, 0.0), up, args.angle)
    return picture.image()


def section(mesh, ax):
    """The plane through the south pole across the stripes, with the pole on top."""
    a = np.radians(m.SHEAR_ANGLE + 90.0)
    u, normal = np.array([np.cos(a), np.sin(a), 0.0]), np.array([-np.sin(a), np.cos(a), 0.0])
    flat = lambda p: np.stack([p @ u, p[..., 2]], -1) / 1e3
    window = (-105.0, 105.0), (-165.0, -253.0)
    shown = lambda q: (q[..., 1].min(1) < window[1][0]) & (np.abs(q[..., 0]).min(1) < window[0][1])
    pieces, owners = cutting.cut_cells(mesh.nodes, np.zeros(3), normal)
    pieces = flat(pieces)
    keep = shown(pieces)
    colors = colors_of(mesh.group[owners[keep]])
    ax.add_collection(
        PolyCollection(pieces[keep], facecolors=colors, edgecolors=colors, linewidths=0.3)
    )
    lines, owners = cutting.cut_faces(mesh.faces, np.zeros(3), normal)
    lines = flat(lines)
    keep = shown(lines)
    for kind, width, color in (
        (~mesh.between & ~mesh.small, 0.3, "#7a7a7a"),
        (~mesh.between & mesh.small, 0.1, "#7a7a7a"),
        (mesh.between | (mesh.tag == FREE_SURFACE), 0.7, EDGE),
        (mesh.tag == RUPTURE, 1.6, STRIPE),
    ):
        chosen = keep & kind[owners]
        ax.add_collection(
            LineCollection(lines[chosen], colors=color, linewidths=width, capstyle="round")
        )
    ax.set_xlim(*window[0])
    ax.set_ylim(*window[1])
    ax.set_aspect("equal")
    ax.set_yticks([-250, -230, -210, -190, -170], ["250", "230", "210", "190", "170"])
    ax.set_xlabel("distance from the south pole across the stripes (km)")
    ax.set_ylabel("distance from the center (km)")
    for stripe in m.STRIPES:
        q = m.from_plane(stripe.curve(np.linspace(-stripe.half, stripe.half, 4001)), 1.0)
        q = q[np.argmin(np.abs(q @ normal))]
        top = flat(q * m.SURFACE.radius(q))
        ax.annotate(
            stripe.name,
            top,
            (0, 6),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8,
            color=style.INK,
        )
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("mesh")
    add("out")
    add("--azimuth", type=float, default=45.0)
    add("--latitude", type=float, default=40.0)
    add("--angle", type=float, default=20.0)
    add("--width", type=int, default=1500)
    args = parser.parse_args()
    mesh = Mesh(args.mesh)
    plt.rcParams.update(style.RC)
    fig = plt.figure(figsize=(14.0, 7.6))
    ax = fig.add_axes([0.0, 0.0, 0.543, 1.0])
    ax.imshow(globe(mesh, args))
    ax.axis("off")
    section(mesh, fig.add_axes([0.585, 0.55, 0.395, 0.38]))
    side = fig.add_axes([0.585, 0.02, 0.40, 0.42])
    side.axis("off")
    side.set_xlim(0, 1)
    side.set_ylim(0, 1)
    side.text(0.0, 0.97, "Materials and cells", fontsize=13, color=style.INK, va="top")
    number = lambda n: f"{n:,}".replace(",", " ")
    entries = []
    for g, (name, law, color) in ABOUT.items():
        here = mesh.group == g
        about = f"{number(here.sum())} cells, {number((here & mesh.curved).sum())} curved"
        entries.append((name, law, about, color, "#8a8a8a"))
    about = f"{number((mesh.tag == RUPTURE).sum())} curved triangles"
    entries.append(
        ("Tiger stripes", "rate and state, thermal pressurization", about, "#f8c9ad", STRIPE)
    )
    for i, (name, law, about, color, edge) in enumerate(entries):
        x, y = 0.52 * (i // 3), 0.80 - 0.27 * (i % 3)
        side.add_patch(
            Rectangle((x, y - 0.13), 0.045, 0.13, facecolor=color, edgecolor=edge, lw=0.8)
        )
        side.text(x + 0.065, y, name, fontsize=11, va="top", color=style.INK)
        side.text(x + 0.065, y - 0.075, law, fontsize=8.5, va="top", color=style.SOFT)
        side.text(x + 0.065, y - 0.135, about, fontsize=8.5, va="top", color=style.SOFT)
    fig.savefig(args.out, dpi=130)
    print(args.out)


if __name__ == "__main__":
    main()
