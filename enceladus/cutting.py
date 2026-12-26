"""Tetrahedra of order two cut by planes: the pieces of the cells and of their faces in the plane."""

import numpy as np

# the nodes of a cell: its corners, then the middles of these edges (as VTK orders them)
EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
FACES = ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3))


def _middle(a, b):
    return 4 + [frozenset(e) for e in EDGES].index(frozenset((a, b)))


FACE_NODES = np.array([[a, b, c, _middle(a, b), _middle(b, c), _middle(c, a)] for a, b, c in FACES])


def small_cells(n):
    """A cell cut n times along each edge: the weights of its ten nodes at the points, and the small tetrahedra. Cells
    that share a face cut it in the same way."""
    number = {}
    for k in range(n + 1):
        for j in range(n + 1 - k):
            for i in range(n + 1 - k - j):
                number[i, j, k] = len(number)
    x = np.array(list(number)) / n
    b = np.concatenate([1.0 - x.sum(1, keepdims=True), x], 1)
    weights = np.concatenate(
        [b * (2 * b - 1), np.stack([4 * b[:, p] * b[:, q] for p, q in EDGES], 1)], 1
    )
    cells = []
    for i, j, k in number:
        at = lambda *d: number[i + d[0], j + d[1], k + d[2]]
        s = i + j + k
        if s <= n - 1:
            cells.append([at(0, 0, 0), at(1, 0, 0), at(0, 1, 0), at(0, 0, 1)])
        if s <= n - 2:
            ends = at(1, 0, 0), at(0, 1, 1)
            ring = at(0, 1, 0), at(0, 0, 1), at(1, 0, 1), at(1, 1, 0)
            cells += [[*ends, ring[m], ring[(m + 1) % 4]] for m in range(4)]
        if s <= n - 3:
            cells.append([at(1, 1, 0), at(1, 0, 1), at(0, 1, 1), at(1, 1, 1)])
    return weights, np.array(cells)


def small_faces(n):
    """The same for a face of six nodes."""
    number = {}
    for j in range(n + 1):
        for i in range(n + 1 - j):
            number[i, j] = len(number)
    x = np.array(list(number)) / n
    b = np.concatenate([1.0 - x.sum(1, keepdims=True), x], 1)
    weights = np.concatenate(
        [
            b * (2 * b - 1),
            np.stack([4 * b[:, p] * b[:, q] for p, q in ((0, 1), (1, 2), (2, 0))], 1),
        ],
        1,
    )
    faces = []
    for i, j in number:
        if i + j <= n - 1:
            faces.append([number[i, j], number[i + 1, j], number[i, j + 1]])
        if i + j <= n - 2:
            faces.append([number[i + 1, j], number[i + 1, j + 1], number[i, j + 1]])
    return weights, np.array(faces)


def _between(p, d, a, b):
    """Where the plane cuts the edges between the corners a and b, with the distances d of the corners."""
    rows = np.arange(len(p))
    da, db = d[rows, a], d[rows, b]
    share = (da / (da - db))[:, None]
    return p[rows, a] + share * (p[rows, b] - p[rows, a])


def near(nodes, distance, room=0.15):
    """Which cells or faces a plane may cut, given the distances of their nodes."""
    low, high = distance.min(1), distance.max(1)
    more = room * (high - low)
    return (low - more <= 0) & (high + more >= 0)


def cut_cells(nodes, point, normal, n=3):
    """The pieces of cells (cells, 10, 3) in a plane: triangles (pieces, 3, 3) and the cells that they belong to."""
    normal = np.asarray(normal, float)
    chosen = np.flatnonzero(near(nodes, (nodes - point) @ normal))
    weights, small = small_cells(n)
    p = np.einsum("pk,ckd->cpd", weights, nodes[chosen])
    d = (p - point) @ normal
    p, d = p[:, small].reshape(-1, 4, 3), d[:, small].reshape(-1, 4)
    owner = np.repeat(chosen, len(small))
    above = d > 0
    count = above.sum(1)
    pieces, owners = [], []
    for alone in (1, 3):  # one corner on its side: a triangle
        k = np.flatnonzero(count == alone)
        a = np.argmax(above[k] if alone == 1 else ~above[k], 1)
        corners = [_between(p[k], d[k], a, (a + m) % 4) for m in (1, 2, 3)]
        pieces.append(np.stack(corners, 1))
        owners.append(owner[k])
    k = np.flatnonzero(count == 2)  # two on each side: a quadrangle
    order = np.argsort(~above[k], axis=1, kind="stable")
    a, b, c, e = order.T
    corners = [_between(p[k], d[k], *pair) for pair in ((a, c), (a, e), (b, e), (b, c))]
    pieces += [np.stack([corners[i] for i in t], 1) for t in ((0, 1, 2), (0, 2, 3))]
    owners += [owner[k], owner[k]]
    return np.concatenate(pieces), np.concatenate(owners)


def cut_faces(faces, point, normal, n=6):
    """The lines in which faces (faces, 6, 3) cut a plane: (lines, 2, 3) and the faces that they belong to."""
    normal = np.asarray(normal, float)
    chosen = np.flatnonzero(near(faces, (faces - point) @ normal))
    weights, small = small_faces(n)
    p = np.einsum("pk,ckd->cpd", weights, faces[chosen])
    d = (p - point) @ normal
    p, d = p[:, small].reshape(-1, 3, 3), d[:, small].reshape(-1, 3)
    owner = np.repeat(chosen, len(small))
    above = d > 0
    count = above.sum(1)
    pieces, owners = [], []
    for alone in (1, 2):
        k = np.flatnonzero(count == alone)
        a = np.argmax(above[k] if alone == 1 else ~above[k], 1)
        pieces.append(np.stack([_between(p[k], d[k], a, (a + m) % 3) for m in (1, 2)], 1))
        owners.append(owner[k])
    return np.concatenate(pieces), np.concatenate(owners)


if __name__ == "__main__":
    # a cell with plane faces: the area of the cut is the one of the triangle; curved cells side by side leave no gap
    corners = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    nodes = np.concatenate([corners, [0.5 * (corners[a] + corners[b]) for a, b in EDGES]])[None]
    area = lambda t: 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    for n in (1, 2, 3, 5):
        w, small = small_cells(n)
        p = w @ nodes[0]
        volume = np.abs(np.linalg.det(p[small[:, 1:]] - p[small[:, :1]])).sum() / 6
        cut, _ = cut_cells(nodes, np.array([0, 0, 0.3]), [0, 0, 1.0], n)
        assert abs(volume - 1 / 6) < 1e-12 and abs(area(cut).sum() - 0.7**2 / 2) < 1e-12, (
            n,
            volume,
            area(cut).sum(),
        )
    lines, _ = cut_faces(nodes[0][FACE_NODES], np.array([0, 0, 0.3]), [0, 0, 1.0])
    assert (
        abs(np.linalg.norm(lines[:, 1] - lines[:, 0], axis=1).sum() - 0.7 * (2 + np.sqrt(2)))
        < 1e-12
    )
    print("fine")
