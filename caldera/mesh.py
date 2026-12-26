#!/usr/bin/env python3
"""mesh.py [OUT.puml.h5] [options]: the mesh of the caldera in the PUML format, its cells curved (second order) where
they touch the sea floor, the ring fault or the magma chamber.

gmsh meshes the reference space of model.py, where these surfaces are planes, a cone and a pill. The nodes in the middle
of the edges on them are put onto the surface there, and everything is moved to its place by model.to_space. All other
edges stay straight."""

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
REGULAR, GRAVITY, RUPTURE, ABSORBING = 0, 2, 3, 5


# the lengths of the edges and how they grow with the distance, for about 252 000 cells and for 68 000
FINE = {
    "ring": 100.0,
    "floor": 180.0,
    "flank": 400.0,
    "chamber": 140.0,
    "rim": 75.0,
    "water": 380.0,
    "rock": 800.0,
    "growth": 0.22,
}
COARSE = {
    "ring": 200.0,
    "floor": 330.0,
    "flank": 600.0,
    "chamber": 260.0,
    "rim": 130.0,
    "water": 600.0,
    "rock": 1200.0,
    "growth": 0.3,
}


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    add = parser.add_argument
    add("out", type=Path, nargs="?", default=Path("mesh.puml.h5"))
    add("--coarse", action="store_true", help="cells twice as large, for a first try")
    add("--threads", type=int, default=4)
    lengths = parser.add_argument_group("lengths of the edges, in m")
    lengths.add_argument("--ring", type=float, help="on the ring fault")
    lengths.add_argument("--floor", type=float, help="on the sea floor around the summit")
    lengths.add_argument("--flank", type=float, help="on the sea floor at the sides of the box")
    lengths.add_argument("--chamber", type=float, help="on the magma chamber")
    lengths.add_argument("--rim", type=float, help="on the round rim of the chamber")
    lengths.add_argument("--water", type=float, help="at most, in the water")
    lengths.add_argument("--rock", type=float, help="at most, in the rock")
    lengths.add_argument(
        "--growth", type=float, help="how much longer they get for every meter away"
    )
    add(
        "--zone",
        type=float,
        default=450.0,
        help="half the width of the zone that may be damaged, m",
    )
    add(
        "--vents",
        type=float,
        default=350.0,
        help="depth of the hydrothermal field below the caldera, m; none if zero",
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


def geometry():
    """The solids of the reference space; returns the tags of the volumes by what they are."""
    occ = gmsh.model.occ
    width, w = 2 * m.HALF_WIDTH, m.HALF_WIDTH
    rock = occ.addBox(-w, -w, m.BOTTOM, width, width, m.FLOOR - m.BOTTOM)
    water = occ.addBox(-w, -w, m.FLOOR, width, width, -m.FLOOR)

    # the pill: half of its section, turned around the axis
    r, c, z = m.CHAMBER_RADIUS, m.CHAMBER_HALF, m.CHAMBER_CENTER
    p = [
        occ.addPoint(*q)
        for q in (
            (0, 0, z - c),
            (r, 0, z - c),
            (r, 0, z),
            (r + c, 0, z),
            (r, 0, z + c),
            (0, 0, z + c),
        )
    ]
    lines = [
        occ.addLine(p[0], p[1]),
        occ.addCircleArc(p[1], p[2], p[3]),
        occ.addCircleArc(p[3], p[2], p[4]),
        occ.addLine(p[4], p[5]),
        occ.addLine(p[5], p[0]),
    ]
    section = occ.addPlaneSurface([occ.addCurveLoop(lines)])
    chamber = [t for d, t in occ.revolve([(2, section)], 0, 0, 0, 0, 0, 1, 2 * np.pi) if d == 3]
    occ.remove([(2, section)], recursive=False)

    # the ring: a line from the sea floor to the roof of the chamber, turned around the axis
    top = occ.addPoint(float(m.ring_radius(m.FLOOR)), 0, m.FLOOR)
    low = occ.addPoint(float(m.ring_radius(m.ROOF)), 0, m.ROOF)
    ring = [
        t
        for d, t in occ.revolve([(1, occ.addLine(top, low))], 0, 0, 0, 0, 0, 1, 2 * np.pi)
        if d == 2
    ]

    occ.dilate([(3, t) for t in chamber] + [(2, t) for t in ring], 0, 0, 0, m.SCALE_X, m.SCALE_Y, 1)
    occ.fragment([(3, rock), (3, water)], [(3, t) for t in chamber] + [(2, t) for t in ring])
    occ.synchronize()


def sizes(args):
    """The length of an edge at a point of the reference space."""
    g = args.growth

    def size(dim, tag, x, y, z, lc):
        ring = args.ring + g * max(0.0, float(m.distance_to_ring(x, y, z)) - 1.5 * args.ring)
        chamber = args.chamber + g * max(
            0.0, abs(float(m.distance_to_chamber(x, y, z))) - args.chamber
        )
        rim = args.rim + g * float(m.distance_to_rim(x, y, z))
        away = min(1.0, max(0.0, (np.hypot(x, y) - 3000.0) / 5000.0))
        floor = args.floor + (args.flank - args.floor) * away + g * abs(z - m.FLOOR)
        largest = args.water if z > m.FLOOR else args.rock
        return min(ring, chamber, rim, floor, largest)

    return size


def generate(args):
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setNumber("General.NumThreads", args.threads)
    gmsh.model.add("caldera")
    geometry()
    gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    gmsh.option.setNumber("Mesh.Algorithm", 6)  # Frontal-Delaunay on the surfaces
    gmsh.option.setNumber("Mesh.Algorithm3D", 1)
    gmsh.option.setNumber("Mesh.OptimizeThreshold", 0.4)
    gmsh.model.mesh.setSizeCallback(sizes(args))
    gmsh.model.mesh.generate(3)
    for _ in range(2):
        gmsh.model.mesh.optimize("Netgen")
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
    return (
        points,
        np.concatenate(cells),
        np.concatenate(volumes),
        np.concatenate(triangles),
        np.concatenate(surfaces),
    )


def which(points, triangles, surfaces):
    """What each surface of the geometry is, from where its triangles lie."""
    kinds = {}
    for tag in np.unique(surfaces):
        p = points[triangles[surfaces == tag]].reshape(-1, 3)
        r = m.round_radius(p[:, 0], p[:, 1])
        near = lambda a, b: np.all(np.abs(a - b) < 1e-3)
        middle = np.hypot(r - m.CHAMBER_RADIUS, p[:, 2] - m.CHAMBER_CENTER)
        if near(p[:, 2], 0.0):
            kinds[tag] = "surface"
        elif near(p[:, 2], m.FLOOR):
            kinds[tag] = "floor"
        elif near(p[:, 2], m.BOTTOM) or any(near(np.abs(p[:, d]), m.HALF_WIDTH) for d in (0, 1)):
            kinds[tag] = "side"
        elif near(p[:, 2], m.ROOF) or near(p[:, 2], m.CHAMBER_CENTER - m.CHAMBER_HALF):
            kinds[tag] = "roof"
        elif near(r, m.ring_radius(p[:, 2])):
            kinds[tag] = "ring"
        elif near(middle, m.CHAMBER_HALF):
            kinds[tag] = "rim"
        else:
            sys.exit(f"what is the surface {tag}? {p.min(0)} {p.max(0)}")
    return kinds


def key(edges, n):
    edges = np.sort(edges, axis=-1)
    return edges[..., 0] * n + edges[..., 1]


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

    kind_of = np.array([kinds[s] for s in surfaces])
    tagged = {}
    condition = {"surface": GRAVITY, "side": ABSORBING, "ring": RUPTURE}
    for k, tag in condition.items():
        for f in facekey(triangles[kind_of == k]).tolist():
            tagged[f] = tag
    faces = facekey(cells[:, FACES])
    boundary = np.array(
        [[tagged.get(f, REGULAR) for f in row] for row in faces.tolist()], dtype=np.int64
    )

    # the edges on the curved surfaces, and the nodes in their middle
    edges = np.concatenate([cells[:, e] for e in EDGES])
    keys = key(edges, n)
    unique, first, inverse = np.unique(keys, return_index=True, return_inverse=True)
    ends = edges[first]
    of = {}
    for k in ("ring", "rim", "roof", "floor"):
        t = triangles[kind_of == k]
        of[k] = np.isin(unique, key(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), n))
    middle = 0.5 * (points[ends[:, 0]] + points[ends[:, 1]])
    middle[of["ring"]] = m.onto_ring(middle[of["ring"]])
    middle[of["rim"]] = m.onto_rim(middle[of["rim"]])
    moved = m.to_space(points)
    straight = 0.5 * (moved[ends[:, 0]] + moved[ends[:, 1]])
    on = of["ring"] | of["rim"] | of["roof"] | of["floor"]
    middle = np.where(on[:, None], m.to_space(middle), straight)
    length = np.linalg.norm(moved[ends[:, 0]] - moved[ends[:, 1]], axis=1)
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
        ratio = jacobians(moved[cells[curved]], midpoints[curved], lattice)
        squeezed = np.unique(of_cell[curved][ratio.min(axis=1) < args.squeeze])
        squeezed = squeezed[bend[squeezed] >= 1e-6]
        if squeezed.size == 0:
            break
        middle[squeezed] = 0.3 * straight[squeezed] + 0.7 * middle[squeezed]
        bend[squeezed] *= 0.7
        flattened[squeezed] = True

    # the groups
    centers = points[cells].mean(axis=1)
    group = np.full(cells.shape[0], m.CRUST)
    rock = centers[:, 2] < m.FLOOR
    group[~rock] = m.WATER
    chamber = m.distance_to_chamber(*centers.T) < 0
    # cells at the rim: by the volume they were made in
    inside = [v for v in np.unique(volumes) if np.mean(chamber[volumes == v]) > 0.5]
    chamber = np.isin(volumes, inside)
    group[rock & (centers[:, 2] > m.CHAMBER_CENTER - 700.0)] = m.EDIFICE
    ring = m.distance_to_ring(*centers.T)
    group[rock & (ring < args.zone)] = m.DAMAGE
    if args.vents > 0:
        r = m.round_radius(centers[:, 0], centers[:, 1])
        group[
            rock & (ring >= args.zone) & (r < m.RING_BASE) & (centers[:, 2] > m.FLOOR - args.vents)
        ] = m.VENTS
    group[chamber] = m.MAGMA
    touching = (boundary == RUPTURE).any(axis=1)
    assert np.all(group[touching] == m.DAMAGE), "a cell at the fault lies outside of its zone"
    assert (boundary == RUPTURE).sum() == 2 * (kind_of == "ring").sum()

    # how good the cells are
    p = moved[cells]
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
        out["geometry"] = moved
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
                f"  {name:18s} {here.sum():7d} cells, {curved[here].sum():6d} curved; diameter of the insphere"
                f" {insphere[here].min():6.1f} m at least, {np.median(insphere[here]):6.1f} m in the middle"
            )
    print(
        f"  {(kind_of == 'ring').sum()} faces on the fault, {(kind_of == 'floor').sum()} on the sea floor;"
        f" edges bent by up to {bend.max():.3f} of their length;"
        f" {flattened.sum()} edges flattened;"
        f" smallest det J of a curved cell {ratio.min():.3f} of the straight one, largest {ratio.max():.3f}"
    )
    if ratio.min() <= 0.05:
        sys.exit("a cell is turned inside out")


if __name__ == "__main__":
    main()
