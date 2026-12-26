#!/usr/bin/env python3
"""fig_model.py VOLUME FAULT OUT.png [options]: the materials and the cells: a block of the model with a piece cut out,
and the faces of the ring fault in it."""

import argparse
import os
import re

os.environ.setdefault("VTK_DEFAULT_OPENGL_WINDOW", "vtkEGLRenderWindow")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.patches import Rectangle
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkRenderingCore import vtkCoordinate, vtkTexture

import inputs
import model as m
import style
from probe import Volume
from scene import START, Fault, Picture, lines, polydata, sheet

parser = argparse.ArgumentParser()
parser.add_argument("volume")
parser.add_argument("fault")
parser.add_argument("out")
parser.add_argument(
    "--parameters",
    default="parameters.par",
    help="the parameter file of the run, for the ConfigMap",
)
parser.add_argument("--gap", type=float, default=100.0)
parser.add_argument("--radius", type=float, default=7000.0)
parser.add_argument("--low", type=float, default=-7000.0)
parser.add_argument("--elevation", type=float, default=24.0)
parser.add_argument("--fine", type=int, default=2400, help="points along the radius")
args = parser.parse_args()

# what computes in the materials, and their colors
ABOUT = {
    m.WATER: ("Sea water", "acoustic", "6", "single", "#a9d2f7"),
    m.EDIFICE: ("Edifice", "viscoelastic", "5", "single", "#bfe3d0"),
    m.DAMAGE: ("Fault zone", "damage model", "4", "double", "#f8d06b"),
    m.CRUST: ("Crust", "anisotropic", "6", "single", "#d7d1ee"),
    m.MAGMA: ("Magma chamber", "viscoacoustic", "4", "single", "#ee6f5b"),
    m.VENTS: ("Hydrothermal field", "poroelastic", "4", "double", "#ea8bc0"),
}
TINT = {g: np.array(to_rgb(v[4])) for g, v in ABOUT.items()}

volume = Volume(args.volume)
first, last = np.radians(START - args.gap / 2), np.radians(START + args.gap / 2)
n = args.fine
R, low = args.radius, args.low


def group_of(points, config, cells):
    """The group of the cells: from the configuration, and which material that is, from the number of base ones."""
    base = volume.base
    c = np.nan_to_num(config, nan=0).astype(int)
    return np.where(c < len(base), c, (c - len(base)) // 2)


# the order in which the run numbers the configurations: the edifice has the default one, then come those of the ConfigMap
with open(args.parameters, encoding="utf-8") as file:
    config_map = re.search(r"ConfigMap\s*=\s*'([^']*)'", file.read())[1]
volume.base = [m.EDIFICE] + [int(entry.split(":")[0]) for entry in config_map.split(";")]
COLORS = np.stack([TINT[g] for g in volume.base])


def painted(points):
    """The colors of a raster of points: the material, and lines between the cells."""
    v = volume.probe(points, {})
    kind = group_of(points, v["#config"], None)
    color = COLORS[np.clip(kind, 0, len(COLORS) - 1)]
    cell = np.nan_to_num(v["#cell"], nan=-1)
    edge = np.zeros(cell.shape, bool)
    edge[:, 1:] |= cell[:, 1:] != cell[:, :-1]
    edge[1:] |= cell[1:] != cell[:-1]
    material = np.zeros(cell.shape, bool)
    material[:, 1:] |= kind[:, 1:] != kind[:, :-1]
    material[1:] |= kind[1:] != kind[:-1]
    wide = lambda e: e | np.roll(e, 1, 0) | np.roll(e, 1, 1)
    edge, material = wide(edge), wide(wide(material))
    color = np.where(edge[..., None], 0.62 * color, color)
    return np.where(material[..., None], np.array(to_rgb("#3a3a3a")), color)


def textured(picture, corners, image, shade=1.0):
    """A sheet of len(v) x len(u) points with an image on it."""
    nv, nu = corners.shape[:2]
    data = polydata(corners, sheet(np.arange(nu), np.arange(nv)))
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
    actor = picture.add(data, color=(1, 1, 1), ambient=1.0, diffuse=0.0, normals=False)
    actor.SetTexture(texture)


# the number of a cell, for the lines between them
volume.cell["cell"] = np.arange(len(volume.cells))
picture = Picture(1800, 1500)
focus = (0.0, 0.0, -3150.0)
picture.light((0, -1e4, 1e4), focus, 1.0)
r = np.linspace(0, R, n)
z = np.linspace(low, -1.0, int(n * -low / R))
for name, a, shade in (("first", first, 0.97), ("last", last, 1.0)):
    X, Z = np.meshgrid(r, z)
    points = np.stack([X * np.cos(a), X * np.sin(a), Z], -1)
    textured(picture, points[:: len(z) - 1, :: n - 1], painted(points), shade)
turn = np.linspace(last, first + 2 * np.pi, 2 * n)
T, Z = np.meshgrid(turn, z[::2])
points = np.stack([R * np.cos(T), R * np.sin(T), Z], -1)
image = painted(points)
# darker where it turns away from the viewer
away = np.cos(turn - np.radians(START))
image *= np.clip(0.80 + 0.16 * away, 0, 1)[None, :, None]
nz = np.array([0, len(z[::2]) - 1])
around = np.linspace(0, 2 * n - 1, 401).round().astype(int)
textured(picture, points[nz][:, around], image)
# the sea surface, seen from above
q = np.linspace(1.0, R, n)
T, Q = np.meshgrid(turn, q)
points = np.stack([Q * np.cos(T), Q * np.sin(T), np.full(T.shape, -2.0)], -1)
image = painted(points)
textured(
    picture, points[np.linspace(0, n - 1, 61).round().astype(int)][:, around], 0.35 + 0.65 * image
)

# the faces of the ring fault in the piece that is cut out, with their curved edges
fault = Fault(args.fault)
nodes = fault.points.reshape(-1, 6, 3)
seen = np.mod(np.arctan2(nodes[..., 1], nodes[..., 0]) - first, 2 * np.pi) < last - first
s = np.linspace(0, 1, 7)[:, None]
paths = []
for face in nodes[seen.any(1)]:
    for a, b, c in ((0, 1, 3), (1, 2, 4), (2, 0, 5)):
        paths.append(
            face[a] * (1 - s) * (1 - 2 * s) + face[c] * 4 * s * (1 - s) + face[b] * s * (2 * s - 1)
        )
skin = polydata(fault.points, fault.triangles[np.repeat(seen.any(1), 4)])
picture.add(skin, color=to_rgb("#f47230"), ambient=0.9, diffuse=0.2, opacity=0.35)
picture.add(lines(paths), color=to_rgb("#bf4a13"), ambient=1.0, diffuse=0.0, width=1.6)

# edges of the block
frame = []
for a in (first, last):
    frame.append(
        np.array(
            [
                [0, 0, 0],
                [R * np.cos(a), R * np.sin(a), 0],
                [R * np.cos(a), R * np.sin(a), low],
                [0, 0, low],
            ]
        )
    )
frame.append(np.array([[0, 0, 0.0], [0, 0, low]]))
frame.append(np.stack([R * np.cos(turn), R * np.sin(turn), 0 * turn], -1))
picture.add(lines(frame), color=to_rgb("#3a3a3a"), ambient=1.0, diffuse=0.0, width=2.0, offset=-4)
picture.camera(START, args.elevation, 30000.0, focus, 28.5)
image = picture.image()

plt.rcParams.update(style.RC)
fig = plt.figure(figsize=(12.0, 7.4))
ax = fig.add_axes([0.0, 0.0, 0.74, 1.0])
ax.imshow(image)
ax.axis("off")
side = fig.add_axes([0.72, 0.0, 0.28, 1.0])
side.axis("off")
side.set_xlim(0, 1)
side.set_ylim(0, 1)
shown = [g for g in (m.WATER, m.VENTS, m.EDIFICE, m.DAMAGE, m.MAGMA, m.CRUST) if g in volume.base]
config = volume.cell["config"].astype(int)
base = len(volume.base)
kind = np.where(config < base, config, (config - base) // 2)
y = 0.86
side.text(0.0, 0.93, "Materials and cells", fontsize=13, color=style.INK)
for g in shown:
    name, law, order, precision, color = ABOUT[g]
    here = kind == volume.base.index(g)
    curved = here & (config >= base) & ((config - base) % 2 == 1)
    side.add_patch(
        Rectangle((0.0, y - 0.052), 0.07, 0.056, facecolor=color, edgecolor="#8a8a8a", lw=0.6)
    )
    side.text(0.11, y, name, fontsize=11, va="top", color=style.INK)
    side.text(
        0.11,
        y - 0.032,
        f"{law}, order {order}, {precision} precision",
        fontsize=9,
        va="top",
        color=style.SOFT,
    )
    count = f"{here.sum():,}".replace(",", " ")
    bent = f"{curved.sum():,}".replace(",", " ")
    side.text(
        0.11,
        y - 0.058,
        f"{count} cells, {bent} curved" if curved.any() else f"{count} cells",
        fontsize=9,
        va="top",
        color=style.SOFT,
    )
    y -= 0.115
side.add_patch(
    Rectangle((0.0, y - 0.052), 0.07, 0.056, facecolor="#f8c9ad", edgecolor="#bf4a13", lw=1.0)
)
side.text(0.11, y, "Ring fault", fontsize=11, va="top", color=style.INK)
side.text(
    0.11,
    y - 0.032,
    "rate and state, thermal pressurization",
    fontsize=9,
    va="top",
    color=style.SOFT,
)
side.text(
    0.11,
    y - 0.058,
    f"{len(nodes):,} curved triangles".replace(",", " "),
    fontsize=9,
    va="top",
    color=style.SOFT,
)
fig.savefig(args.out, dpi=150)
print(args.out)
