#!/usr/bin/env python3
"""mesh.py [OUT.puml.h5] [options]: the mesh of Enceladus in the PUML format, its cells curved (second order) where they
touch the surface of the moon, the lower side of the ice, the core or a tiger stripe.

gmsh meshes the ellipsoids and the stripes of model.py. The nodes in the middle of the edges on them are put onto them, all
other edges stay straight."""

import argparse
import sys
import time
from pathlib import Path

import gmsh
import h5py
import numpy as np

import model as m

# the faces of a tetrahedron as SeisSol numbers them, and the edges as gmsh numbers the nodes in their middle
FACES = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]])
EDGES = np.array([[0, 1], [1, 2], [2, 0], [3, 0], [3, 2], [3, 1]])
REGULAR, FREE_SURFACE, RUPTURE = 0, 1, 3

# the lengths of the edges and how they grow with the distance, and half the width of the ice that may break
FINE = {
    "stripe": 1000.0,
    "ice": 10.0e3,
    "ocean": 12.0e3,
    "core": 20.0e3,
    "growth": 0.3,
    "zone": 2.0e3,
}
COARSE = {
    "stripe": 1600.0,
    "ice": 15.0e3,
    "ocean": 18.0e3,
    "core": 28.0e3,
    "growth": 0.35,
    "zone": 2.5e3,
}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("out", type=Path, nargs="?", default=Path("mesh.puml.h5"))
    add("--coarse", action="store_true", help="larger cells, for a first try")
    add("--threads", type=int, default=4)
    lengths = parser.add_argument_group("lengths of the edges, in m")
    lengths.add_argument("--stripe", type=float, help="on the tiger stripes")
    lengths.add_argument("--ice", type=float, help="at most, in the ice")
    lengths.add_argument("--ocean", type=float, help="at most, in the ocean and on the core")
    lengths.add_argument("--core", type=float, help="at most, in the core")
    lengths.add_argument(
        "--growth", type=float, help="how much longer they get for every meter away"
    )
    add("--zone", type=float, help="half the width of the ice that may break, m")
    add(
        "--porous",
        type=float,
        default=4.5e3,
        help="length of the edges in the porous top of the core, m; none if zero",
    )
    add(
        "--squeeze",
        type=float,
        default=0.3,
        help="smallest det J of a curved cell over the one of the straight cell",
    )
    parser.set_defaults(**FINE)
    if parser.parse_args().coarse:
        parser.set_defaults(**COARSE)
    return parser.parse_args()


def ellipsoid(shape):
    """The solid inside of an ellipsoid. The poles of the sphere it is made from lie on x, and its seam away from the south
    pole, so that neither is close to a stripe."""
    occ = gmsh.model.occ
    ball = [(3, occ.addSphere(0, 0, 0, 1))]
    occ.rotate(ball, 0, 0, 0, 0, 1, 0, -np.pi / 2)
    occ.dilate(ball, 0, 0, 0, *shape.axes)
    occ.translate(ball, *shape.center)
    return ball


def geometry():
    occ = gmsh.model.occ
    moon, base, core = ellipsoid(m.SURFACE), ellipsoid(m.ICE_BASE), ellipsoid(m.CORE)
    ice, _ = occ.cut(moon, base, removeTool=False)
    ocean, _ = occ.cut(base, core, removeTool=False)

    # a stripe is ruled between its curve in the ocean and the one above the ice; what is in the ice of it stays
    stripes = []
    for stripe in m.STRIPES:
        s = np.linspace(-stripe.half, stripe.half, 41)
        curves = []
        for radius in (235.0e3, 255.0e3):
            points = [occ.addPoint(*p) for p in m.from_plane(stripe.curve(s), radius).tolist()]
            curves.append(occ.addSpline(points))
            occ.remove([(0, p) for p in points[1:-1]])
        wires = [occ.addWire([c]) for c in curves]
        stripes += [
            e for e in occ.addThruSections(wires, makeSolid=False, makeRuled=True) if e[0] == 2
        ]
        occ.remove([(1, c) for c in curves], recursive=True)
    stripes, _ = occ.intersect(stripes, ice, removeObject=True, removeTool=False)
    occ.fragment(ice + ocean + core, [e for e in stripes if e[0] == 2])
    occ.synchronize()


class Sizes:
    """The length of an edge at a point. The distance to the stripes comes from a grid in their plane."""

    def __init__(self, args):
        self.args = args
        self.half, self.step = 260.0e3, 1.0e3
        x = np.arange(-self.half, self.half + self.step / 2, self.step)
        plane = np.stack(np.meshgrid(x, x, indexing="ij"), axis=-1)
        self.near = np.min([stripe.distance(plane) for stripe in m.STRIPES], axis=0).tolist()

    def __call__(self, dim, tag, x, y, z, lc):
        a = self.args
        r = (x * x + y * y + z * z) ** 0.5
        if r < 1.0:
            return a.core
        point = np.array([x, y, z])
        away = 1.0e6
        if z < -100.0e3:
            i = (x * m.PLANE / -z + self.half) / self.step
            j = (y * m.PLANE / -z + self.half) / self.step
            if 0 <= i < len(self.near) - 1 and 0 <= j < len(self.near) - 1:
                k, l = int(i), int(j)
                u, v = i - k, j - l
                near = self.near
                away = (near[k][l] * (1 - v) + near[k][l + 1] * v) * (1 - u) + (
                    near[k + 1][l] * (1 - v) + near[k + 1][l + 1] * v
                ) * u
                away = (away**2 + max(0.0, m.ICE_BASE.radius(point) - r) ** 2) ** 0.5
        size = a.stripe + a.growth * max(0.0, away - 1.5 * a.stripe)
        deep = m.CORE.radius(point) - r
        if deep > 0:
            size = min(size, a.ocean + a.growth * deep, a.core)
            if a.porous > 0:
                aside = max(0.0, (x * x + y * y) ** 0.5 - m.POROUS_RADIUS) if z < 0 else 1.0e6
                size = min(size, a.porous + a.growth * (aside + max(0.0, deep - m.POROUS_DEPTH)))
        else:
            size = min(size, a.ice if r > m.ICE_BASE.radius(point) else a.ocean)
            if a.porous > 0:
                aside = max(0.0, (x * x + y * y) ** 0.5 - m.POROUS_RADIUS) if z < 0 else 1.0e6
                size = min(size, a.porous + a.growth * (aside - deep))
        return size


def generate(args):
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.NumThreads", args.threads)
    gmsh.model.add("enceladus")
    geometry()
    gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    gmsh.option.setNumber("Mesh.Algorithm", 6)  # Frontal-Delaunay on the surfaces
    gmsh.option.setNumber("Mesh.Algorithm3D", 1)
    gmsh.option.setNumber("Mesh.OptimizeThreshold", 0.4)
    gmsh.model.mesh.setSizeCallback(Sizes(args))
    gmsh.model.mesh.generate(3)
    # (not with Netgen: it crashes where a surface ends inside of a volume, as the stripes do)
    for _ in range(3):
        gmsh.model.mesh.optimize("Relocate3D")
        gmsh.model.mesh.optimize("")

    tags, xyz, _ = gmsh.model.mesh.getNodes()
    number = np.zeros(int(tags.max()) + 1, dtype=np.int64)
    number[tags] = np.arange(tags.size)
    points = xyz.reshape(-1, 3)
    cells, volumes, triangles, surfaces = [], [], [], []
    for _, tag in gmsh.model.getEntities(3):
        kinds, _, nodes = gmsh.model.mesh.getElements(3, tag)
        for kind, n in zip(kinds, nodes):
            assert kind == 4, "only tetrahedra"
            cells.append(number[n].reshape(-1, 4))
            volumes.append(np.full(cells[-1].shape[0], tag))
    for _, tag in gmsh.model.getEntities(2):
        kinds, _, nodes = gmsh.model.mesh.getElements(2, tag)
        for kind, n in zip(kinds, nodes):
            assert kind == 2, "only triangles"
            triangles.append(number[n].reshape(-1, 3))
            surfaces.append(np.full(triangles[-1].shape[0], tag))
    gmsh.finalize()
    cells = np.concatenate(cells)
    used = np.zeros(points.shape[0], bool)
    used[cells] = True
    assert used.all(), "a node belongs to no cell"
    return (
        points,
        cells,
        np.concatenate(volumes),
        np.concatenate(triangles),
        np.concatenate(surfaces),
    )


SHAPES = {"surface": m.SURFACE, "base": m.ICE_BASE, "core": m.CORE}


def which(points, triangles, surfaces):
    """What each surface of the geometry is, from where its triangles lie: one of SHAPES, or the number of a stripe."""
    kinds = {}
    for tag in np.unique(surfaces):
        p = points[np.unique(triangles[surfaces == tag])]
        r = np.linalg.norm(p, axis=1)
        for name, shape in SHAPES.items():
            if np.abs(shape.radius(p) - r).max() < 5.0:
                kinds[tag] = name
        for i, stripe in enumerate(m.STRIPES):
            if (
                tag not in kinds
                and p[:, 2].max() < -200.0e3
                and np.abs(stripe.along(m.on_plane(p))[1]).max() < 5.0
            ):
                kinds[tag] = i
        if tag not in kinds:
            sys.exit(f"what is the surface {tag}? {p.min(0)} {p.max(0)}")
    return kinds


def onto(points, on, stripes):
    """The points moved to the surfaces they belong to: on[name] says which of them lie on that ellipsoid, stripes[i] which
    lie on that stripe."""
    points = points.copy()
    for i, here in stripes.items():
        points[here] = m.onto_stripe(points[here], m.STRIPES[i])
    for name, here in on.items():
        points[here] = SHAPES[name].onto(points[here])
    return points


def jacobians(vertices, middles, lattice):
    """The determinants of the Jacobian of the quadratic cells at points of the reference tetrahedron, over the one of
    the cell through the vertices."""
    nodes = np.concatenate([vertices, middles], axis=1)  # cells x 10 x 3
    l1, l2, l3 = lattice.T
    l0 = 1 - l1 - l2 - l3
    grads = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    bary = np.stack([l0, l1, l2, l3], axis=1)
    shape = np.zeros((lattice.shape[0], 10, 3))
    for i in range(4):
        shape[:, i] = (4 * bary[:, i, None] - 1) * grads[i]
    for e, (i, j) in enumerate(EDGES):
        shape[:, 4 + e] = 4 * (bary[:, i, None] * grads[j] + bary[:, j, None] * grads[i])
    jac = np.einsum("cni,pnj->cpij", nodes, shape)
    straight = np.linalg.det(np.stack([vertices[:, k] - vertices[:, 0] for k in (1, 2, 3)], axis=2))
    return np.linalg.det(jac) / straight[:, None]


def main():
    args = arguments()
    start = time.time()
    points, cells, volumes, triangles, surfaces = generate(args)
    n = points.shape[0]
    kinds = which(points, triangles, surfaces)
    missing = set(range(len(m.STRIPES))) - set(kinds.values())
    assert not missing, f"no faces on {[m.STRIPES[i].name for i in missing]}"

    # every vertex exactly on its surfaces
    on = {
        k: np.unique(triangles[np.isin(surfaces, [t for t, v in kinds.items() if v == k])])
        for k in kinds.values()
    }
    points = onto(points, {k: on[k] for k in SHAPES}, {i: on[i] for i in range(len(m.STRIPES))})

    # every cell with a positive orientation
    p = points[cells]
    volume = np.einsum(
        "ci,ci->c", np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), p[:, 3] - p[:, 0]
    )
    cells[volume < 0] = cells[volume < 0][:, [0, 2, 1, 3]]

    # what the faces of the cells are
    def facekey(t):
        t = np.sort(t, axis=-1).astype(object)
        return t[..., 0] * n * n + t[..., 1] * n + t[..., 2]

    kind_of = np.array([kinds[s] for s in surfaces], dtype=object)
    on_stripe = np.array([isinstance(k, int) for k in kind_of])
    tagged = dict.fromkeys(facekey(triangles[kind_of == "surface"]).tolist(), FREE_SURFACE)
    tagged.update(dict.fromkeys(facekey(triangles[on_stripe]).tolist(), RUPTURE))
    faces = facekey(cells[:, FACES])
    boundary = np.array(
        [[tagged.get(f, REGULAR) for f in row] for row in faces.tolist()], dtype=np.int64
    )

    # the edges on the surfaces, and the nodes in their middle
    def edgekey(edges):
        edges = np.sort(edges, axis=-1)
        return edges[..., 0] * n + edges[..., 1]

    edges = np.concatenate([cells[:, e] for e in EDGES])
    unique, first, inverse = np.unique(edgekey(edges), return_index=True, return_inverse=True)
    ends = edges[first]
    of = {}
    for k in set(kinds.values()):
        t = triangles[kind_of == k]
        of[k] = np.isin(unique, edgekey(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])))
    straight = 0.5 * (points[ends[:, 0]] + points[ends[:, 1]])
    middle = onto(straight, {k: of[k] for k in SHAPES}, {i: of[i] for i in range(len(m.STRIPES))})
    length = np.linalg.norm(points[ends[:, 0]] - points[ends[:, 1]], axis=1)
    bend = np.linalg.norm(middle - straight, axis=1) / length
    # a node that is off by less than a millionth of its edge is none
    middle[bend < 1e-6] = straight[bend < 1e-6]
    of_cell = inverse.reshape(6, -1).T
    steps = [i / 4 for i in range(5)]
    lattice = np.array([(a, b, c) for a in steps for b in steps for c in steps if a + b + c <= 1.0])
    # a cell that its bent edges squeeze too much gets edges that are bent less, and so do its neighbors
    flattened = np.zeros(unique.size, bool)
    for _ in range(12):
        midpoints = middle[of_cell]
        curved = (bend[of_cell] >= 1e-6).any(axis=1)
        ratio = jacobians(points[cells[curved]], midpoints[curved], lattice)
        squeezed = np.unique(of_cell[curved][ratio.min(axis=1) < args.squeeze])
        squeezed = squeezed[bend[squeezed] >= 1e-6]
        if squeezed.size == 0:
            break
        middle[squeezed] = 0.3 * straight[squeezed] + 0.7 * middle[squeezed]
        bend[squeezed] *= 0.7
        flattened[squeezed] = True

    # the groups: the ellipsoids separate the volumes, the rest goes by the centers of the cells
    centers = points[cells].mean(axis=1)
    depth = {}
    for v in np.unique(volumes):
        p = centers[volumes == v]
        depth[v] = [
            np.median(np.linalg.norm(p, axis=1) - shape.radius(p)) for shape in (m.ICE_BASE, m.CORE)
        ]
    group = np.array(
        [
            m.ICE if a > 0 else m.OCEAN if b > 0 else m.CORE_ROCK
            for a, b in (depth[v] for v in volumes)
        ]
    )
    group[(group == m.ICE) & (m.distance_to_stripes(centers) < args.zone)] = m.WEAK
    if args.porous > 0:
        deep = m.CORE.radius(centers) - np.linalg.norm(centers, axis=1)
        aside = np.hypot(centers[:, 0], centers[:, 1])
        group[
            (group == m.CORE_ROCK)
            & (deep < m.POROUS_DEPTH)
            & (aside < m.POROUS_RADIUS)
            & (centers[:, 2] < 0)
        ] = m.POROUS
    touching = (boundary == RUPTURE).any(axis=1)
    assert np.all(group[touching] == m.WEAK), "a cell at a stripe lies outside of its zone"
    assert (boundary == RUPTURE).sum() == 2 * on_stripe.sum()
    assert (boundary == FREE_SURFACE).sum() == (kind_of == "surface").sum()

    # how good the cells are
    p = points[cells]
    volume = (
        np.einsum("ci,ci->c", np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), p[:, 3] - p[:, 0]) / 6
    )
    area = sum(
        0.5 * np.linalg.norm(np.cross(p[:, b] - p[:, a], p[:, c] - p[:, a]), axis=1)
        for a, b, c in FACES
    )
    insphere = 6 * volume / area  # the diameter

    order = np.where(curved, 2, 1).astype(np.uint8)
    offsets = np.concatenate([[0], np.cumsum(np.where(curved, 18, 0))]).astype(np.uint64)
    ascii_str = h5py.string_dtype(encoding="ascii")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(args.out, "w") as out:
        out["connect"] = cells.astype(np.uint64)
        out["geometry"] = points
        out["group"] = group.astype(np.int32)
        shifts = np.arange(4) * 8
        out["boundary"] = (boundary << shifts).sum(axis=1).astype(np.int32)
        out.attrs.create("boundary-format", "i32", dtype=ascii_str)
        out.attrs.create("topology-format", "geometric", dtype=ascii_str)
        out["order"] = order
        nodes = out.create_dataset("geometry_ho", data=midpoints[curved].reshape(-1))
        nodes.attrs.create("node-ordering", "gmsh", dtype=ascii_str)
        out["geometry_ho_offsets"] = offsets

    print(
        f"{cells.shape[0]} cells, {n} vertices, {curved.sum()} curved cells ({time.time() - start:.0f} s)"
    )
    for g, name in m.NAMES.items():
        here = group == g
        if here.any():
            print(
                f"  {name:22s} {here.sum():7d} cells, {curved[here].sum():6d} curved; diameter of the insphere"
                f" {insphere[here].min():6.0f} m at least, {np.median(insphere[here]):6.0f} m in the middle"
            )
    print(
        f"  {on_stripe.sum()} faces on the stripes, {(kind_of == 'surface').sum()} on the surface of the moon;"
        f" edges bent by up to {bend.max():.3f} of their length;"
        f" {flattened.sum()} edges flattened;"
        f" smallest det J of a curved cell {ratio.min():.3f} of the straight one, largest {ratio.max():.3f}"
    )
    if ratio.min() <= 0.05:
        sys.exit("a cell is turned inside out")


if __name__ == "__main__":
    main()
