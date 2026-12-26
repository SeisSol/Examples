#!/usr/bin/env python3
"""scene.py VOLUME FAULT OUT.png TIME [options]: the block of the caldera with a piece cut out of it, so that the ring
fault and the magma chamber show: the wave field on the cuts, the slip rate on the fault, and the sea surface.

All surfaces are those of model.py (planes, the sea floor, the ring, the pill); the values at their points come from the
output of SeisSol (volume output of order two, by the shape functions of its cells)."""

import argparse
import os

os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkEGLRenderWindow")

import h5py
import numpy as np
import vtkmodules.vtkRenderingFreeType  # noqa: F401
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401
from matplotlib import colormaps
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkFiltersCore import vtkContourFilter, vtkPolyDataNormals
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkLight,
    vtkPolyDataMapper,
    vtkRenderer,
    vtkRenderWindow,
    vtkWindowToImageFilter,
)

import inputs
import model as m
import style  # noqa: F401
from probe import Volume


def sheet(u, v):
    """The quadrangles of a grid of len(v) x len(u) points."""
    nu, nv = len(u), len(v)
    i = np.arange(nu * nv).reshape(nv, nu)
    return np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)


def polydata(points, cells, colors=None):
    data = vtkPolyData()
    p = vtkPoints()
    p.SetData(numpy_to_vtk(np.asarray(points, np.float64).reshape(-1, 3).copy(), deep=True))
    data.SetPoints(p)
    n = cells.shape[1]
    c = vtkCellArray()
    c.SetData(
        numpy_to_vtkIdTypeArray(np.arange(0, n * len(cells) + 1, n, dtype=np.int64), deep=True),
        numpy_to_vtkIdTypeArray(cells.reshape(-1).astype(np.int64).copy(), deep=True),
    )
    data.SetPolys(c)
    if colors is not None:
        a = numpy_to_vtk(
            (np.clip(colors, 0, 1) * 255).astype(np.uint8).reshape(-1, colors.shape[-1]).copy(),
            deep=True,
        )
        a.SetName("colors")
        data.GetPointData().SetScalars(a)
    return data


def lines(paths):
    points, ids, offsets = [], [], [0]
    for path in paths:
        ids.append(np.arange(len(path)) + sum(len(p) for p in points))
        points.append(path)
        offsets.append(offsets[-1] + len(path))
    data = vtkPolyData()
    p = vtkPoints()
    p.SetData(numpy_to_vtk(np.concatenate(points).astype(np.float64), deep=True))
    data.SetPoints(p)
    c = vtkCellArray()
    c.SetData(
        numpy_to_vtkIdTypeArray(np.array(offsets, np.int64), deep=True),
        numpy_to_vtkIdTypeArray(np.concatenate(ids).astype(np.int64), deep=True),
    )
    data.SetLines(c)
    return data


class Picture:
    def __init__(self, width, height, samples=8):
        self.renderer = vtkRenderer()
        self.renderer.SetBackground(1, 1, 1)
        self.window = vtkRenderWindow()
        self.window.SetOffScreenRendering(1)
        self.window.SetMultiSamples(samples)
        self.window.SetSize(width, height)
        self.window.AddRenderer(self.renderer)
        self.renderer.SetUseDepthPeeling(1)
        self.renderer.SetMaximumNumberOfPeels(8)
        self.renderer.AutomaticLightCreationOff()

    def light(self, position, focus, intensity):
        light = vtkLight()
        light.SetLightTypeToSceneLight()
        light.SetPositional(False)
        light.SetPosition(*position)
        light.SetFocalPoint(*focus)
        light.SetIntensity(intensity)
        self.renderer.AddLight(light)

    def add(
        self,
        data,
        color=None,
        ambient=0.35,
        diffuse=0.75,
        opacity=1.0,
        normals=True,
        width=1.0,
        offset=0.0,
    ):
        if normals and data.GetNumberOfPolys():
            n = vtkPolyDataNormals()
            n.SetInputData(data)
            n.SplittingOff()
            n.ConsistencyOn()
            n.Update()
            data = n.GetOutput()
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
        p.SetAmbient(ambient)
        p.SetDiffuse(diffuse)
        p.SetSpecular(0.0)
        p.SetOpacity(opacity)
        p.SetLineWidth(width)
        self.renderer.AddActor(actor)
        return actor

    def camera(self, azimuth, elevation, distance, focus, angle):
        c = self.renderer.GetActiveCamera()
        a, e = np.radians(azimuth), np.radians(elevation)
        c.SetFocalPoint(*focus)
        c.SetPosition(
            *(
                np.array(focus)
                + distance * np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
            )
        )
        c.SetViewUp(0, 0, 1)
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


def signed_root(v, limit):
    """[0, 1] for a color map of a sign, by the square root of the size."""
    v = np.nan_to_num(v)
    return 0.5 + 0.5 * np.clip(np.sign(v) * np.sqrt(np.abs(v) / limit), -1, 1)


class Block:
    """The surfaces of the picture. The piece that is cut out lies between the azimuths first and last (degrees)."""

    def __init__(self, first, last, radius=7000.0, fine=1.0):
        self.first, self.last, self.radius = np.radians(first), np.radians(last), radius
        k = lambda n: int(n * fine) + 1
        r = np.linspace(0, radius, k(420))
        s = np.linspace(0, 1, k(300))
        self.surfaces = {}
        low = -7000.0  # what lies deeper is not drawn
        for name, a in (("first", self.first), ("last", self.last)):
            x, y = r * np.cos(a), r * np.sin(a)
            floor = m.FLOOR + m.relief(x, y)
            z = low + s[:, None] * (floor - 1.0 - low)
            self.surfaces[name] = (
                np.stack([np.broadcast_to(x, z.shape), np.broadcast_to(y, z.shape), z], -1),
                sheet(r, s),
            )
        turn = np.linspace(self.last, self.first + 2 * np.pi, k(700))
        x, y = radius * np.cos(turn), radius * np.sin(turn)
        floor = m.FLOOR + m.relief(x, y)
        z = low + s[:, None] * (floor - 1.0 - low)
        self.surfaces["side"] = (
            np.stack([np.broadcast_to(x, z.shape), np.broadcast_to(y, z.shape), z], -1),
            sheet(turn, s),
        )
        # the sea floor, inside of the ring (all of it) and outside
        rim = lambda a: float(m.ring_radius(m.FLOOR)) / m.round_radius(np.cos(a), np.sin(a))
        for name, a, low, high in (
            (
                "inside",
                np.linspace(0, 2 * np.pi, k(720)),
                lambda a: 0 * a,
                lambda a: 0.9995 * rim(a),
            ),
            ("outside", turn, lambda a: 1.0005 * rim(a), lambda a: 0 * a + radius),
        ):
            share = np.linspace(0, 1, k(260))[:, None]
            q = low(a) + share * (high(a) - low(a))
            x, y = q * np.cos(a), q * np.sin(a)
            self.surfaces[name] = (
                np.stack([x, y, m.FLOOR + m.relief(x, y)], -1),
                sheet(a, share[:, 0]),
            )
        gap = np.linspace(self.first, self.last, k(260))
        # the chamber in that piece
        bow = np.linspace(-np.pi / 2, np.pi / 2, k(60))
        flat = np.linspace(0, m.CHAMBER_RADIUS, k(40))[:-1]
        rr = np.concatenate([flat, m.CHAMBER_RADIUS + m.CHAMBER_HALF * np.cos(bow), flat[::-1]])
        zz = m.CHAMBER_CENTER + np.concatenate(
            [0 * flat - m.CHAMBER_HALF, m.CHAMBER_HALF * np.sin(bow), 0 * flat + m.CHAMBER_HALF]
        )
        # the azimuths of the round space
        a = np.arctan2(np.sin(gap) / m.SCALE_Y, np.cos(gap) / m.SCALE_X)
        a = np.unwrap(a)
        p = np.stack(
            [
                rr[:, None] * np.cos(a) * m.SCALE_X,
                rr[:, None] * np.sin(a) * m.SCALE_Y,
                np.broadcast_to(zz[:, None], (len(zz), len(a))),
            ],
            -1,
        )
        self.surfaces["chamber"] = (m.to_space(p), sheet(a, rr))

    def edges(self):
        """Lines: the outlines of the block, of the ring and of the chamber."""
        paths = []
        for a in (self.first, self.last):
            r = np.linspace(0, self.radius, 400)
            x, y = r * np.cos(a), r * np.sin(a)
            out = m.round_radius(x, y) >= m.ring_radius(
                m.FLOOR
            )  # the floor of the caldera is not cut
            paths.append(np.stack([x, y, m.FLOOR + m.relief(x, y) + 4.0], -1)[out])
            z = np.linspace(m.ROOF, m.FLOOR, 30)
            per = 1.0 / m.round_radius(np.cos(a), np.sin(a))
            q = m.ring_radius(z) * per
            paths.append(m.to_space(np.stack([q * np.cos(a), q * np.sin(a), z], -1)))
            bow = np.linspace(-np.pi / 2, np.pi / 2, 60)
            flat = np.linspace(0, m.CHAMBER_RADIUS, 60)[:-1]
            q = (
                np.concatenate([flat, m.CHAMBER_RADIUS + m.CHAMBER_HALF * np.cos(bow), flat[::-1]])
                * per
            )
            z = m.CHAMBER_CENTER + np.concatenate(
                [0 * flat - m.CHAMBER_HALF, m.CHAMBER_HALF * np.sin(bow), 0 * flat + m.CHAMBER_HALF]
            )
            paths.append(m.to_space(np.stack([q * np.cos(a), q * np.sin(a), z], -1)))
        turn = np.linspace(0, 2 * np.pi, 400)
        rim = m.ring_radius(m.FLOOR)
        x, y = rim * np.cos(turn) * m.SCALE_X, rim * np.sin(turn) * m.SCALE_Y
        paths.append(np.stack([x, y, m.FLOOR + m.relief(x, y) + 4.0], -1))
        return paths

    def cut(self, azimuth):
        """Whether azimuths lie in the piece that is cut out."""
        return np.mod(azimuth - self.first, 2 * np.pi) < np.mod(self.last - self.first, 2 * np.pi)


class Fault:
    def __init__(self, source):
        f = h5py.File(source, "r")["VTKHDF"]
        self.f, self.n = f, int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        self.points = f["Points"][:].astype(float)
        faces = np.arange(self.n).reshape(-1, 6)
        self.triangles = faces[:, [[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]]].reshape(-1, 3)

    def values(self, name, time):
        i = int(np.argmin(np.abs(self.times - time)))
        return self.f["PointData"][name][i * self.n : (i + 1) * self.n].astype(float)


class Net:
    """Values of the surface output at points (x, y), from the triangles between the points of the chosen faces."""

    def __init__(self, points, chosen, x, y):
        from scipy.spatial import Delaunay

        # every point once: neighboring faces hold their own
        _, first = np.unique(np.round(points[chosen, :2], 1), axis=0, return_index=True)
        self.chosen = chosen[first]
        net = Delaunay(points[self.chosen, :2])
        at = np.stack([x, y], -1).reshape(-1, 2)
        t = net.find_simplex(at)
        lost = t < 0
        b = np.einsum("nij,nj->ni", net.transform[t, :2], at - net.transform[t, 2])
        self.corners, self.weights = net.simplices[t], np.concatenate(
            [b, 1 - b.sum(1, keepdims=True)], 1
        )
        if lost.any():  # just outside of the hull: the nearest point
            from scipy.spatial import cKDTree

            near = cKDTree(points[self.chosen, :2]).query(at[lost])[1]
            self.corners[lost], self.weights[lost] = near[:, None], np.array([1.0, 0.0, 0.0])
        self.shape = np.shape(x)

    def __call__(self, v):
        return (v[self.chosen][self.corners] * self.weights).sum(1).reshape(self.shape)


class Surface:
    """The surface output: the sea surface and the sea floor (its side of the rock)."""

    def __init__(self, source, block):
        f = h5py.File(source, "r")["VTKHDF"]
        self.f, self.n = f, int(f["NumberOfPoints"][0])
        self.times = f["Steps/Values"][:]
        points = f["Points"][:].astype(float)
        cells = f["Connectivity"][:].reshape(-1, 6)
        flag = f["CellData/locationFlag"][:]
        center = m.to_reference(points[cells].mean(1))
        inside = m.round_radius(center[:, 0], center[:, 1]) < m.ring_radius(m.FLOOR)
        floor = (flag == 0) & (center[:, 2] > m.FLOOR - 60)
        self.nets = {}
        for name, which in (("inside", inside), ("outside", ~inside)):
            p = block.surfaces[name][0]
            self.nets[name] = Net(points, np.unique(cells[floor & which]), p[..., 0], p[..., 1])
        self.turn = np.linspace(block.last, block.first + 2 * np.pi, 361)
        self.r = np.linspace(0, block.radius, 181)
        self.x, self.y = self.r[:, None] * np.cos(self.turn), self.r[:, None] * np.sin(self.turn)
        self.nets["sea"] = Net(points, np.unique(cells[flag == 3]), self.x, self.y)

    def values(self, where, name, time):
        i = int(np.argmin(np.abs(self.times - time)))
        return self.nets[where](
            self.f["PointData"][name][i * self.n : (i + 1) * self.n].astype(float)
        )


START = float(np.degrees(np.arctan2(*inputs.start_point()[[1, 0]])))


def contours(points, cells, values, step):
    """Lines of equal values on a surface, every step, without the one of zero."""
    data = polydata(points, cells)
    a = numpy_to_vtk(np.asarray(values, float).reshape(-1).copy(), deep=True)
    a.SetName("values")
    data.GetPointData().SetScalars(a)
    f = vtkContourFilter()
    f.SetInputData(data)
    levels = [
        k * step
        for k in range(int(np.floor(values.min() / step)), int(np.ceil(values.max() / step)) + 1)
        if k
    ]
    for i, level in enumerate(levels):
        f.SetValue(i, level)
    f.Update()
    out = f.GetOutput()
    out.GetPointData().SetScalars(None)
    return out


CHAMBER = (0.60, 0.56, 0.54)


def draw(scene, time, args, walls="waves"):
    """One picture. The walls show the vertical velocity (waves), or the damage, and with it the floor its
    displacement and the fault its slip."""
    block, fault, surface = scene["block"], scene["fault"], scene["surface"]
    picture = Picture(args.width, args.height)
    focus = (0.0, 0.0, args.focus)
    a = np.radians(START + args.turn)
    picture.light(
        (focus[0] + 9e3 * np.cos(a - 0.9), focus[1] + 9e3 * np.sin(a - 0.9), 9e3), focus, 0.85
    )
    picture.light(
        (focus[0] + 9e3 * np.cos(a + 0.7), focus[1] + 9e3 * np.sin(a + 0.7), 3e3), focus, 0.35
    )
    waves = walls == "waves"
    for name, (points, cells) in block.surfaces.items():
        if name == "chamber":
            picture.add(polydata(points, cells), color=CHAMBER, ambient=0.4, diffuse=0.7)
            continue
        if name in ("inside", "outside"):
            v = surface.values(name, "v3" if waves else "u3", time)
            colors = colormaps["sign"](signed_root(v, args.limit if waves else args.sink))
            light = dict(ambient=0.45, diffuse=0.62)
        else:
            v = scene["probed"][name][f"{time}"]
            if waves:
                colors = colormaps["sign"](signed_root(v, args.limit))
            else:
                rock = np.array([0.90, 0.89, 0.88, 1.0])
                share = np.nan_to_num(np.clip(v / args.damage, 0, 1))
                # nothing where the rock is intact: its own color
                colors = np.where((share > 0.02)[..., None], colormaps["size-orange"](share), rock)
            light = (
                dict(ambient=0.95, diffuse=0.05)
                if name in ("first", "last")
                else dict(ambient=0.45, diffuse=0.62)
            )
        picture.add(polydata(points, cells, colors[..., :3]), **light)
    # the fault, where the rock is cut away
    p = fault.points
    middle = p[fault.triangles].mean(1)
    seen = block.cut(np.arctan2(middle[:, 1], middle[:, 0]))
    size = fault.values("SR" if waves else "Sl", time) / (args.rate if waves else args.slip)
    colors = colormaps["size-orange" if waves else "size-blue"](np.clip(size, 0, 1))[:, :3]
    picture.add(polydata(p, fault.triangles[seen], colors), ambient=0.6, diffuse=0.45)
    picture.add(
        lines(block.edges()),
        color=(0.12, 0.12, 0.12),
        ambient=1.0,
        diffuse=0.0,
        width=args.width / 700,
        offset=-4,
    )
    if args.lift > 0:
        height = surface.values("sea", "u3", time)
        points = np.stack([surface.x, surface.y, args.lift * height], -1)
        cells = sheet(surface.turn, surface.r)
        water = picture.add(
            polydata(points, cells),
            color=(0.62, 0.79, 0.95),
            ambient=0.3,
            diffuse=0.75,
            opacity=args.opacity,
        )
        water.GetProperty().SetSpecular(0.35)
        water.GetProperty().SetSpecularPower(25)
        blue = (0.20, 0.36, 0.55)
        picture.add(
            contours(points, cells, height, args.lines),
            color=blue,
            ambient=1.0,
            diffuse=0.0,
            normals=False,
            width=args.width / 1400,
            offset=-4,
        )
        edge = [points[-1], points[:, 0], points[:, -1]]
        # the corners of the water that is cut
        for i in (0, -1):
            edge.append(
                np.array(
                    [
                        points[-1, i],
                        [
                            surface.x[-1, i],
                            surface.y[-1, i],
                            m.FLOOR + float(m.relief(surface.x[-1, i], surface.y[-1, i])),
                        ],
                    ]
                )
            )
        picture.add(lines(edge), color=blue, ambient=1.0, diffuse=0.0, width=args.width / 900)
    picture.camera(START + args.turn, args.elevation, 30000.0, focus, args.angle)
    return picture.image()


def options(parser):
    add = parser.add_argument
    add("volume")
    add("fault")
    add("surface")
    add("out")
    add("times", type=float, nargs="+")
    add(
        "--limit", type=float, default=1.0, help="the vertical velocity of the strongest color, m/s"
    )
    add("--rate", type=float, default=3.0, help="the slip rate of the strongest color, m/s")
    add("--slip", type=float, default=3.0, help="the slip of the strongest color, m")
    add(
        "--sink",
        type=float,
        default=2.0,
        help="the displacement of the sea floor of the strongest color, m",
    )
    add("--damage", type=float, default=0.5, help="the damage of the strongest color")
    add("--gap", type=float, default=100.0, help="the angle of the piece that is cut out")
    add("--turn", type=float, default=0.0, help="of the camera from where the rupture starts")
    add("--elevation", type=float, default=28.0)
    add("--angle", type=float, default=27.0)
    add("--width", type=int, default=1400)
    add("--height", type=int, default=1000)
    add("--fine", type=float, default=1.0)
    add("--focus", type=float, default=-3000.0, help="height of the point that the camera looks at")
    add(
        "--lift",
        type=float,
        default=500.0,
        help="how much higher than it is the sea surface is drawn; 0: no sea surface",
    )
    add("--lines", type=float, default=0.1, help="the lines of equal height on the sea surface, m")
    add("--opacity", type=float, default=0.6)
    return parser


def load(args, quantities):
    """The surfaces and the values on the walls: of a quantity of the volume output at every time."""
    volume, fault = Volume(args.volume), Fault(args.fault)
    block = Block(START - args.gap / 2, START + args.gap / 2, fine=args.fine)
    times = [float(volume.times[volume.step(t)]) for t in args.times]
    scene = {"block": block, "fault": fault, "surface": Surface(args.surface, block)}
    for quantity in quantities:
        arrays = {f"{t}": volume.values(quantity, t) for t in times}
        scene[quantity] = {
            name: volume.probe(block.surfaces[name][0], arrays)
            for name in ("first", "last", "side")
        }
    return scene, times


def main():
    parser = options(argparse.ArgumentParser())
    parser.add_argument("--walls", choices=("waves", "damage"), default="waves")
    args = parser.parse_args()
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    quantity = "v3" if args.walls == "waves" else "alpha"
    scene, times = load(args, [quantity])
    scene["probed"] = scene[quantity]
    for k, t in enumerate(times):
        image = draw(scene, t, args, args.walls)
        out = args.out if len(times) == 1 else args.out.replace(".png", f"-{k:03d}.png")
        plt.imsave(out, image)
        print(out, t)


if __name__ == "__main__":
    main()
