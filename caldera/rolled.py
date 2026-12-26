"""The ring fault rolled out: the length along the ring, counterclockwise from above, from where the rupture starts."""

import numpy as np
from matplotlib.tri import Triangulation
from scipy.interpolate import NearestNDInterpolator
from scipy.ndimage import gaussian_filter

import model as m

START = np.radians(-60.0)  # where the rupture starts
TURN = np.linspace(0, 2 * np.pi, 2001)
RING = np.stack([m.RING_BASE * np.cos(TURN) * m.SCALE_X, m.RING_BASE * np.sin(TURN) * m.SCALE_Y], 1)
LENGTH = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(RING, axis=0).T))])
TOTAL = LENGTH[-1]


def along(angle):
    """The length in m at an angle of the round space; the seam lies opposite of the start."""
    at = lambda a: np.interp(np.mod(a, 2 * np.pi), TURN, LENGTH)
    return (at(angle) - at(START) + TOTAL / 2) % TOTAL - TOTAL / 2


def angle_of(points):
    """The angle in the round space of points (relief or not: it moves only the height)."""
    return np.arctan2(points[..., 1] / m.SCALE_Y, points[..., 0] / m.SCALE_X)


def angle_at(length):
    """The inverse of along."""
    start = np.interp(np.mod(START, 2 * np.pi), TURN, LENGTH)
    return np.interp(np.mod(np.asarray(length) + start, TOTAL), LENGTH, TURN)


def beside(angle, height, distance):
    """The points at the angles, the heights of the reference space and the distances from the ring, positive outside
    (along the horizontal normal of the ring), where the points of the mesh are."""
    angle, height, distance = np.broadcast_arrays(angle, height, distance)
    r = m.ring_radius(height)
    nx, ny = np.cos(angle) / m.SCALE_X, np.sin(angle) / m.SCALE_Y
    n = np.hypot(nx, ny)
    x = r * np.cos(angle) * m.SCALE_X + distance * nx / n
    y = r * np.sin(angle) * m.SCALE_Y + distance * ny / n
    return m.to_space(np.stack([x, y, height], -1))


def triangles(points):
    """The triangles of order two of a fault output, rolled out, in km: each as four plane ones. Also the numbers of the
    points at their corners, since a triangle across the seam is there twice."""
    faces = np.arange(len(points)).reshape(-1, 6)
    s = along(angle_of(points.astype(float)))[faces]
    wide = np.ptp(s, axis=1) > TOTAL / 2
    s[wide] = np.where(s[wide] < 0, s[wide] + TOTAL, s[wide])
    s = np.concatenate([s, s[wide] - TOTAL]).ravel()
    nodes = np.concatenate([faces, faces[wide]]).ravel()
    small = np.array([[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]])
    corners = np.arange(len(nodes)).reshape(-1, 6)[:, small].reshape(-1, 3)
    return Triangulation(s / 1e3, points[nodes, 2].astype(float) / 1e3, corners), nodes


def grid(columns=521, rows=71):
    """(lengths, heights of the reference space, heights of the points) of a grid over the rolled-out ring."""
    s, h = np.meshgrid(
        np.linspace(-TOTAL / 2, TOTAL / 2, columns),
        np.linspace(m.ROOF + 5, m.FLOOR - 5, rows),
        indexing="ij",
    )
    return s, h, beside(angle_at(s), h, 0.0)[..., 2]


def fronts(points, rupture, late):
    """When the rupture arrived, at the points of `grid`, smoothed: the faces of the output do not share their points.
    `late`: the time to give to what has not ruptured."""
    q = points.astype(float)
    s, z = along(angle_of(q)), m.to_reference(q)[:, 2]
    time = np.where(rupture > 0, rupture, late).astype(float)
    around = np.concatenate([np.stack([s + k * TOTAL, z], -1) for k in (-1, 0, 1)])
    lengths, heights, _ = grid()
    return gaussian_filter(
        NearestNDInterpolator(around, np.tile(time, 3))(lengths, heights), 2.0, mode="nearest"
    )
