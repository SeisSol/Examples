"""The caldera: its shape and its numbers, for the mesh, the input files and the pictures.

The mesh is made in a reference space, where the sea floor is a plane, the ring fault an elliptic cone and the magma
chamber a pill (a slab with a round rim), and moved to where it belongs by `to_space`: that adds the relief of the sea
floor, which fades towards the sea surface and towards the bottom. All lengths are in m, x points east, y north, z up,
and the sea surface is at z = 0.
"""

import numpy as np

# the box
HALF_WIDTH = 7500.0
BOTTOM = -9000.0
FLOOR = -1800.0  # the sea floor in the reference space

# the ring fault: at the sea floor an ellipse, at the roof of the chamber one that is wider by WIDENING, for the fault
# dips away from the center (as that of Axial Seamount)
RING_X, RING_Y = 1500.0, 2300.0
RING_BASE = 1900.0  # the radius in the space where the ring is round
WIDENING = 0.15
SCALE_X, SCALE_Y = RING_X / RING_BASE, RING_Y / RING_BASE

# the chamber: flat roof and floor up to the radius CHAMBER_RADIUS (round space), then a rim of the radius CHAMBER_HALF
CHAMBER_CENTER = -3300.0
CHAMBER_HALF = 250.0
CHAMBER_RADIUS = 2400.0
ROOF = CHAMBER_CENTER + CHAMBER_HALF


def round_radius(x, y):
    """The distance from the axis in the space where the ring is round."""
    return np.hypot(np.asarray(x) / SCALE_X, np.asarray(y) / SCALE_Y)


def ring_radius(z):
    """The radius of the ring fault in the round space at the reference height z."""
    return RING_BASE * (1.0 + WIDENING * (FLOOR - np.asarray(z)) / (FLOOR - ROOF))


def relief(x, y):
    """How far the sea floor lies above its plane of the reference space."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    r2 = x**2 + y**2
    shield = 800.0 * np.exp(-r2 / 4500.0**2) - 350.0
    ring = round_radius(x, y) / RING_BASE
    caldera = -130.0 * 0.5 * (1.0 - np.tanh((ring - 1.0) * RING_BASE / 120.0))
    # the rift zones that leave the summit to the north and to the south, and two cones on the flanks
    rift = 130.0 * np.exp(-(((x + 0.12 * y) / 800.0) ** 2)) * (1.0 - np.exp(-((y / 3600.0) ** 4)))
    cones = sum(
        height * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / width**2)
        for cx, cy, height, width in CONES
    )
    return shield + caldera + rift + cones


CONES = (
    (3900.0, -2300.0, 170.0, 520.0),
    (-3700.0, 3300.0, 140.0, 480.0),
    (-4300.0, -3600.0, 110.0, 420.0),
)


def fade(z):
    """The share of the relief that a point of the reference height z takes."""
    z = np.asarray(z, float)
    return np.where(z > FLOOR, z / FLOOR, (z - BOTTOM) / (FLOOR - BOTTOM))


def to_space(points):
    """From the reference space to where the points are."""
    points = np.asarray(points, float)
    moved = points.copy()
    moved[..., 2] += relief(points[..., 0], points[..., 1]) * fade(points[..., 2])
    return moved


def to_reference(points):
    """The inverse of to_space."""
    points = np.asarray(points, float)
    back = points.copy()
    lift = relief(points[..., 0], points[..., 1])
    floor = FLOOR + lift
    z = points[..., 2]
    back[..., 2] = np.where(
        z > floor,
        z / (1.0 + lift / FLOOR),
        (z + lift * BOTTOM / (FLOOR - BOTTOM)) / (1.0 + lift / (FLOOR - BOTTOM)),
    )
    return back


def distance_to_ring(x, y, z):
    """About the distance to the ring fault, in the reference space."""
    x, y, z = np.asarray(x, float), np.asarray(y, float), np.asarray(z, float)
    inside = np.clip(z, ROOF, FLOOR)
    r = round_radius(x, y)
    # the round space is stretched differently along x and y: the length of the gradient of the radius
    with np.errstate(invalid="ignore", divide="ignore"):
        gradient = np.hypot(x / SCALE_X**2, y / SCALE_Y**2) / np.where(r > 0, r, 1.0)
    gradient = np.where(r > 1.0, gradient, 1.0 / SCALE_Y)
    across = np.abs(r - ring_radius(inside)) / gradient
    return np.hypot(across, z - inside)


def distance_to_chamber(x, y, z):
    """About the distance to the surface of the chamber from outside (negative inside), in the reference space."""
    r = round_radius(x, y)
    beyond = np.maximum(r - CHAMBER_RADIUS, 0.0) * min(SCALE_X, SCALE_Y)
    return np.hypot(beyond, np.asarray(z) - CHAMBER_CENTER) - CHAMBER_HALF


def distance_to_rim(x, y, z):
    """About the distance to the round rim of the chamber, in the reference space."""
    scale = min(SCALE_X, SCALE_Y)
    dr = (round_radius(x, y) - CHAMBER_RADIUS) * scale
    dz = np.asarray(z) - CHAMBER_CENTER
    outside = np.abs(np.hypot(dr, dz) - CHAMBER_HALF)
    # above and below the flat parts, the rim begins where they end
    return np.where(dr > 0, outside, np.hypot(dr, np.abs(dz) - CHAMBER_HALF))


def onto_ring(points):
    """The points of the reference space moved to the ring fault, at their height."""
    points = np.asarray(points, float).copy()
    factor = ring_radius(points[..., 2]) / round_radius(points[..., 0], points[..., 1])
    points[..., 0] *= factor
    points[..., 1] *= factor
    return points


def onto_rim(points):
    """The points of the reference space moved to the round rim of the chamber (towards the circle in its middle)."""
    points = np.asarray(points, float).copy()
    r = round_radius(points[..., 0], points[..., 1])
    dr, dz = r - CHAMBER_RADIUS, points[..., 2] - CHAMBER_CENTER
    factor = CHAMBER_HALF / np.hypot(dr, dz)
    grown = CHAMBER_RADIUS + dr * factor
    points[..., 0] *= grown / r
    points[..., 1] *= grown / r
    points[..., 2] = CHAMBER_CENTER + dz * factor
    return points


# the groups of the mesh, and what computes in them
WATER, MAGMA, DAMAGE, EDIFICE, CRUST, VENTS = 1, 2, 3, 4, 5, 6
NAMES = {
    WATER: "water",
    MAGMA: "magma",
    DAMAGE: "fault zone",
    EDIFICE: "edifice",
    CRUST: "crust",
    VENTS: "hydrothermal field",
}
