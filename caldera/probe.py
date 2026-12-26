"""Values of the wave field at points of a section, from a picked VTKHDF file (pick.py) whose cells are tetrahedra of
order two."""

import h5py
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import mutable, vtkIdList, vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray,
    vtkStaticCellLocator,
    vtkUnstructuredGrid,
    vtkPolyData,
)
from vtkmodules.vtkFiltersCore import vtkProbeFilter

# the nodes 4 to 9 of a cell lie on the edges between these corners
EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
# a tetrahedron of order two as eight plane ones: without gaps at curved faces
PARTS = np.array(
    [
        [0, 4, 6, 7],
        [1, 5, 4, 8],
        [2, 6, 5, 9],
        [3, 7, 8, 9],
        [4, 9, 5, 6],
        [4, 9, 6, 7],
        [4, 9, 7, 8],
        [4, 9, 8, 5],
    ]
)


def weights(b):
    """The weights of the ten nodes of a cell at its barycentric coordinates b."""
    middle = np.stack([4 * b[:, p] * b[:, q] for p, q in EDGES], 1)
    return np.concatenate([b * (2 * b - 1), middle], 1)


def slopes(b):
    """Their derivatives (points, nodes, 3) by the last three coordinates."""
    d = np.zeros((len(b), 10, 4))
    for i in range(4):
        d[:, i, i] = 4 * b[:, i] - 1
    for n, (p, q) in enumerate(EDGES):
        d[:, 4 + n, p], d[:, 4 + n, q] = 4 * b[:, q], 4 * b[:, p]
    return d[..., 1:] - d[..., :1]


class Volume:
    def __init__(self, source):
        f = h5py.File(source, "r")["VTKHDF"]
        self.f = f
        self.n = int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        self.points = f["Points"][:].astype(float)
        self.cells = f["Connectivity"][:].reshape(-1, 10)
        corners, middle = np.split(self.points[self.cells], [4], axis=1)
        straight = np.stack([corners[:, p] + corners[:, q] for p, q in EDGES], 1) / 2
        self.curved = abs(middle - straight).max((1, 2)) > 1e-6 * np.ptp(corners, axis=1).max(1)
        self.cell = {k: v[:] for k, v in f["CellData"].items() if isinstance(v, h5py.Dataset)}
        self.names = [k for k, v in f["PointData"].items() if isinstance(v, h5py.Dataset)]

    def step(self, time):
        return int(np.argmin(np.abs(self.times - time)))

    def values(self, name, time):
        i = self.step(time)
        return self.f["PointData"][name][i * self.n : (i + 1) * self.n]

    def parts(self):
        """The mesh of the plane parts, which knows the cell of each."""
        g = vtkUnstructuredGrid()
        p = vtkPoints()
        p.SetData(numpy_to_vtk(self.points, deep=True))
        g.SetPoints(p)
        connectivity = self.cells[:, PARTS].reshape(-1)
        offsets = np.arange(0, len(connectivity) + 1, 4)
        cells = vtkCellArray()
        cells.SetData(
            numpy_to_vtkIdTypeArray(offsets.astype(np.int64), deep=True),
            numpy_to_vtkIdTypeArray(connectivity.astype(np.int64), deep=True),
        )
        g.SetCells(numpy_to_vtk(np.full(len(offsets) - 1, 10, np.uint8), deep=True), cells)
        number = np.repeat(np.arange(len(self.cells), dtype=float), len(PARTS))
        a = numpy_to_vtk(number, deep=True)
        a.SetName("cell")
        g.GetCellData().AddArray(a)
        return g

    def place(self, at, cell):
        """The barycentric coordinates of points in cells, by Newton's method in the curved ones; -1 far away."""
        nodes = self.points[self.cells[cell]]
        edges = (nodes[:, 1:4] - nodes[:, :1]).transpose(0, 2, 1)
        x = np.linalg.solve(edges, (at - nodes[:, 0])[..., None])[..., 0]
        close = 1e-10 * abs(edges).max((1, 2))
        far = abs(x).max(1) > 3
        x[far] = 0.25
        moving = np.flatnonzero(~far & self.curved[cell])
        for _ in range(8):
            b = np.concatenate([1 - x[moving].sum(1, keepdims=True), x[moving]], 1)
            off = at[moving] - np.einsum("pn,pnd->pd", weights(b), nodes[moving])
            still = abs(off).max(1) > close[moving]
            moving, b, off = moving[still], b[still], off[still]
            if len(moving) == 0:
                break
            change = np.einsum("pnd,pnj->pdj", nodes[moving], slopes(b))
            x[moving] += np.linalg.solve(change, off[..., None])[..., 0]
        b = np.concatenate([1 - x.sum(1, keepdims=True), x], 1)
        b[far] = -1
        return b

    def find(self, at):
        """The cell of each point and its barycentric coordinates there; negative ones outside of the mesh."""
        mesh = self.parts()
        p = vtkPoints()
        p.SetData(numpy_to_vtk(at.copy(), deep=True))
        target = vtkPolyData()
        target.SetPoints(p)
        probe = vtkProbeFilter()
        probe.SetInputData(target)
        probe.SetSourceData(mesh)
        locator = vtkStaticCellLocator()
        probe.SetCellLocatorPrototype(locator)
        probe.Update()
        out = probe.GetOutput().GetPointData()
        valid = vtk_to_numpy(out.GetArray(probe.GetValidPointMaskArrayName())).astype(bool)
        cell = vtk_to_numpy(out.GetArray("cell")).astype(np.int64).copy()
        locator.SetDataSet(mesh)
        locator.BuildLocator()
        close, part, sub, distance = [0.0] * 3, mutable(0), mutable(0), mutable(0.0)
        for i in np.flatnonzero(~valid):
            locator.FindClosestPoint(at[i], close, part, sub, distance)
            cell[i] = part.get() // len(PARTS)
        b = self.place(at, cell)
        # next to a curved face, the plane part of another cell holds the point: look at the cells around it
        near = vtkIdList()
        for reach in (0.001, 0.05):
            doubtful = np.flatnonzero((b.min(1) < -1e-9) & (b.min(1) > -1))
            corners = self.points[self.cells[cell[doubtful]]]
            size = reach * np.ptp(corners, axis=1).max(1, keepdims=True)
            boxes = np.stack([at[doubtful] - size, at[doubtful] + size], 2).reshape(-1, 6)
            point, other = [], []
            for i, box in zip(doubtful, boxes):
                locator.FindCellsWithinBounds(box, near)
                ids = {near.GetId(k) // len(PARTS) for k in range(near.GetNumberOfIds())}
                point += [i] * len(ids)
                other += ids
            if not point:
                break
            point, other = np.array(point), np.array(other)
            there = self.place(at[point], other)
            best = np.lexsort((there.min(1), point))
            best = best[np.append(np.diff(point[best]) != 0, True)]
            best = best[there[best].min(1) > b[point[best]].min(1)]
            cell[point[best]], b[point[best]] = other[best], there[best]
        return cell, b

    def probe(self, at, arrays):
        """{name: values at the points `at`}, and the data of their cells as '#name'; not a number outside of the mesh."""
        at = np.asarray(at, float)
        cell, b = self.find(at.reshape(-1, 3))
        w, inside = weights(b), b.min(1) > -0.2
        result = {}
        for name, v in arrays.items():
            found = np.einsum("pn,pn->p", w, np.asarray(v, float)[self.cells[cell]])
            result[name] = np.where(inside, found, np.nan).reshape(at.shape[:-1])
        for name, v in self.cell.items():
            found = v[cell].astype(float)
            found[~inside] = np.nan
            result["#" + name] = found.reshape(at.shape[:-1] + v.shape[1:])
        return result
