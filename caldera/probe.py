"""Values of the wave field at points of a section, from a picked VTKHDF file (pick.py) whose cells are tetrahedra of
order two."""

import h5py
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray,
    vtkStaticCellLocator,
    vtkUnstructuredGrid,
    vtkPolyData,
)
from vtkmodules.vtkFiltersCore import vtkProbeFilter


class Volume:
    def __init__(self, source):
        f = h5py.File(source, "r")["VTKHDF"]
        self.f = f
        self.n = int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        self.points = f["Points"][:]
        self.offsets, self.connectivity, self.types = (
            f["Offsets"][:],
            f["Connectivity"][:],
            f["Types"][:],
        )
        self.cell = {k: v[:] for k, v in f["CellData"].items() if isinstance(v, h5py.Dataset)}
        self.names = [k for k, v in f["PointData"].items() if isinstance(v, h5py.Dataset)]

    def step(self, time):
        return int(np.argmin(np.abs(self.times - time)))

    def values(self, name, time):
        i = self.step(time)
        return self.f["PointData"][name][i * self.n : (i + 1) * self.n]

    # a tetrahedron of order two as eight plane ones: without gaps at curved faces
    SMALL = np.array(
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

    def grid(self, arrays, small=False):
        """The mesh with the arrays {name: values at the points}; cell data as '#name'."""
        g = vtkUnstructuredGrid()
        p = vtkPoints()
        p.SetData(numpy_to_vtk(self.points.astype(np.float64), deep=True))
        g.SetPoints(p)
        cells = vtkCellArray()
        offsets, connectivity, types = self.offsets, self.connectivity, self.types
        if small:
            connectivity = connectivity.reshape(-1, 10)[:, self.SMALL].reshape(-1)
            offsets = np.arange(0, len(connectivity) + 1, 4)
            types = np.full(len(offsets) - 1, 10)
        cells.SetData(
            numpy_to_vtkIdTypeArray(offsets.astype(np.int64), deep=True),
            numpy_to_vtkIdTypeArray(connectivity.astype(np.int64), deep=True),
        )
        g.SetCells(numpy_to_vtk(types.astype(np.uint8), deep=True), cells)
        for name, v in arrays.items():
            a = numpy_to_vtk(np.asarray(v, np.float32), deep=True)
            a.SetName(name)
            g.GetPointData().AddArray(a)
        for name, v in self.cell.items():
            a = numpy_to_vtk(np.asarray(np.repeat(v, 8, 0) if small else v, np.float32), deep=True)
            a.SetName("#" + name)
            g.GetCellData().AddArray(a)
        return g

    def probe(self, at, arrays):
        """{name: values at the points `at`}; not a number outside of the mesh."""
        at = np.asarray(at, float)
        result = self.probe_once(at, arrays, False)
        # points that are not found in a curved cell
        lost = np.isnan(next(v for k, v in result.items() if k.startswith("#")))
        lost = lost if lost.ndim == at.ndim - 1 else lost.any(-1)
        if lost.any():
            for name, v in self.probe_once(at[lost], arrays, True).items():
                result[name][lost] = v
        return result

    def probe_once(self, at, arrays, small):
        p = vtkPoints()
        p.SetData(numpy_to_vtk(at.reshape(-1, 3).copy(), deep=True))
        target = vtkPolyData()
        target.SetPoints(p)
        probe = vtkProbeFilter()
        probe.SetInputData(target)
        probe.SetSourceData(self.grid(arrays, small))
        locator = vtkStaticCellLocator()
        probe.SetCellLocatorPrototype(locator)
        probe.PassPointArraysOff()
        probe.Update()
        out = probe.GetOutput().GetPointData()
        valid = vtk_to_numpy(out.GetArray(probe.GetValidPointMaskArrayName())).astype(bool)
        result = {}
        for name in list(arrays) + ["#" + k for k in self.cell]:
            a = out.GetArray(name)
            v = vtk_to_numpy(a).astype(float).copy()
            v[~valid] = np.nan
            result[name] = v.reshape(at.shape[:-1] + v.shape[1:])
        return result
