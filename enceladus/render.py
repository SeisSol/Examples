"""Surfaces and lines as VTK draws them, without a screen."""

import os

os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkEGLRenderWindow")

import numpy as np
import vtkmodules.vtkRenderingFreeType  # noqa: F401
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray,
    vtkImageData,
    vtkImplicitBoolean,
    vtkPlane,
    vtkPolyData,
)
from vtkmodules.vtkFiltersCore import vtkClipPolyData, vtkTubeFilter
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkLight,
    vtkPolyDataMapper,
    vtkRenderer,
    vtkRenderWindow,
    vtkTexture,
    vtkWindowToImageFilter,
)


def sheet(nu, nv):
    """The quadrangles of a grid of nv x nu points."""
    i = np.arange(nu * nv).reshape(nv, nu)
    return np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)


def _cells(cells):
    n = cells.shape[1]
    c = vtkCellArray()
    c.SetData(
        numpy_to_vtkIdTypeArray(np.arange(0, n * len(cells) + 1, n, dtype=np.int64), deep=True),
        numpy_to_vtkIdTypeArray(cells.reshape(-1).astype(np.int64).copy(), deep=True),
    )
    return c


def _points(points):
    p = vtkPoints()
    p.SetData(numpy_to_vtk(np.asarray(points, np.float64).reshape(-1, 3).copy(), deep=True))
    return p


def _colors(data, colors):
    colors = np.asarray(colors)[..., :3].reshape(-1, 3)
    a = numpy_to_vtk((np.clip(colors, 0, 1) * 255).astype(np.uint8).copy(), deep=True)
    a.SetName("colors")
    data.GetPointData().SetScalars(a)


def polydata(points, cells, colors=None, normals=None):
    data = vtkPolyData()
    data.SetPoints(_points(points))
    data.SetPolys(_cells(cells))
    if colors is not None:
        _colors(data, colors)
    if normals is not None:
        a = numpy_to_vtk(np.asarray(normals, np.float32).reshape(-1, 3).copy(), deep=True)
        a.SetName("normals")
        data.GetPointData().SetNormals(a)
    return data


def lines(paths, colors=None):
    """Paths of points, with a color at each point if there are any."""
    data = vtkPolyData()
    data.SetPoints(_points(np.concatenate(paths)))
    ends = np.cumsum([0] + [len(p) for p in paths]).astype(np.int64)
    c = vtkCellArray()
    c.SetData(
        numpy_to_vtkIdTypeArray(ends, deep=True),
        numpy_to_vtkIdTypeArray(np.arange(ends[-1], dtype=np.int64), deep=True),
    )
    data.SetLines(c)
    if colors is not None:
        _colors(data, np.concatenate(colors))
    return data


def tubes(paths, radius, colors=None):
    """The paths as tubes, which unlike lines have no gaps and scale with the picture."""
    f = vtkTubeFilter()
    f.SetInputData(lines(paths, colors))
    f.SetRadius(radius)
    f.SetNumberOfSides(10)
    f.CappingOn()
    f.Update()
    return f.GetOutput()


def without(data, planes):
    """The surface without what lies on the positive side of all planes (point, normal)."""
    region = vtkImplicitBoolean()
    region.SetOperationTypeToIntersection()
    for point, normal in planes:
        p = vtkPlane()
        p.SetOrigin(*point)
        p.SetNormal(*(-np.asarray(normal, float)))
        region.AddFunction(p)
    clip = vtkClipPolyData()
    clip.SetInputData(data)
    clip.SetClipFunction(region)
    clip.InsideOutOff()
    clip.Update()
    return clip.GetOutput()


class Picture:
    def __init__(self, width, height, samples=8, background=(1.0, 1.0, 1.0)):
        self.renderer = vtkRenderer()
        self.renderer.SetBackground(*background)
        self.window = vtkRenderWindow()
        self.window.SetOffScreenRendering(1)
        self.window.SetMultiSamples(samples)
        self.window.SetSize(width, height)
        self.window.AddRenderer(self.renderer)
        self.renderer.AutomaticLightCreationOff()

    def light(self, direction, intensity):
        """Light that comes from a direction."""
        light = vtkLight()
        light.SetLightTypeToSceneLight()
        light.SetPositional(False)
        light.SetPosition(*direction)
        light.SetFocalPoint(0.0, 0.0, 0.0)
        light.SetIntensity(intensity)
        self.renderer.AddLight(light)

    def add(
        self,
        data,
        color=None,
        ambient=0.35,
        diffuse=0.75,
        opacity=1.0,
        width=1.0,
        offset=0.0,
        edges=None,
    ):
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(data)
        if offset:
            mapper.SetResolveCoincidentTopologyToPolygonOffset()
            mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(offset, offset)
            mapper.SetRelativeCoincidentTopologyLineOffsetParameters(offset, offset)
        if color is None:
            mapper.SetColorModeToDirectScalars()
        else:
            mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        p = actor.GetProperty()
        if color is not None:
            p.SetColor(*color)
        if edges is not None:
            p.EdgeVisibilityOn()
            p.SetEdgeColor(*edges)
        p.SetAmbient(ambient)
        p.SetDiffuse(diffuse)
        p.SetSpecular(0.0)
        p.SetOpacity(opacity)
        p.SetLineWidth(width)
        p.SetRenderLinesAsTubes(False)
        self.renderer.AddActor(actor)
        return actor

    def textured(self, points, image, shade=1.0):
        """A sheet of nv x nu points with an image on it, as it is."""
        nv, nu = points.shape[:2]
        data = polydata(points, sheet(nu, nv))
        u, v = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv))
        t = numpy_to_vtk(np.stack([u, v], -1).reshape(-1, 2).astype(np.float32).copy(), deep=True)
        t.SetName("t")
        data.GetPointData().SetTCoords(t)
        pixels = vtkImageData()
        pixels.SetDimensions(image.shape[1], image.shape[0], 1)
        a = numpy_to_vtk(
            (np.clip(image * shade, 0, 1) * 255).astype(np.uint8).reshape(-1, 3).copy(), deep=True
        )
        pixels.GetPointData().SetScalars(a)
        texture = vtkTexture()
        texture.SetInputData(pixels)
        texture.InterpolateOn()
        texture.MipmapOn()
        texture.SetMaximumAnisotropicFiltering(16)
        self.add(data, color=(1, 1, 1), ambient=1.0, diffuse=0.0).SetTexture(texture)

    def camera(self, direction, distance, focus, up, angle):
        """Looks at `focus` from a direction and a distance."""
        c = self.renderer.GetActiveCamera()
        direction = np.asarray(direction, float) / np.linalg.norm(direction)
        c.SetFocalPoint(*focus)
        c.SetPosition(*(np.asarray(focus, float) + distance * direction))
        c.SetViewUp(*up)
        c.SetViewAngle(angle)
        self.renderer.ResetCameraClippingRange()

    def image(self):
        self.window.Render()
        f = vtkWindowToImageFilter()
        f.SetInput(self.window)
        f.ReadFrontBufferOff()
        f.Update()
        out = f.GetOutput()
        w, h, _ = out.GetDimensions()
        return vtk_to_numpy(out.GetPointData().GetScalars()).reshape(h, w, -1)[::-1].copy()

    def on_screen(self, points):
        """Where points of the scene are in the picture: columns and rows from its upper left corner."""
        c = self.renderer.GetActiveCamera()
        w, h = self.window.GetSize()
        matrix = c.GetCompositeProjectionTransformMatrix(w / h, -1, 1)
        matrix = np.array([[matrix.GetElement(i, j) for j in range(4)] for i in range(4)])
        q = (
            np.concatenate([np.asarray(points, float), np.ones(np.shape(points)[:-1] + (1,))], -1)
            @ matrix.T
        )
        q = q[..., :2] / q[..., 3:]
        return np.stack([(q[..., 0] + 1) / 2 * w, (1 - q[..., 1]) / 2 * h], -1)


def signed_root(v, limit):
    """[0, 1] for a color map of a sign, by the square root of the size."""
    v = np.nan_to_num(v)
    return 0.5 + 0.5 * np.clip(np.sign(v) * np.sqrt(np.abs(v) / limit), -1, 1)


def split(parts):
    """A triangle of order two as parts x parts plane ones: the weights of its six nodes at their points, and the triangles."""
    i, j = (
        a.reshape(-1)
        for a in np.meshgrid(np.arange(parts + 1), np.arange(parts + 1), indexing="ij")
    )
    keep = i + j <= parts
    i, j = i[keep], j[keep]
    number = -np.ones((parts + 1, parts + 1), int)
    number[i, j] = np.arange(i.size)
    b, c = i / parts, j / parts
    a = 1.0 - b - c
    weights = np.stack(
        [a * (2 * a - 1), b * (2 * b - 1), c * (2 * c - 1), 4 * a * b, 4 * b * c, 4 * c * a], -1
    )
    small = [
        [number[i, j], number[i + 1, j], number[i, j + 1]]
        for i in range(parts)
        for j in range(parts - i)
    ]
    small += [
        [number[i + 1, j], number[i + 1, j + 1], number[i, j + 1]]
        for i in range(parts)
        for j in range(parts - i - 1)
    ]
    return weights, np.array(small)
