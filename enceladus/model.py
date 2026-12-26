"""Enceladus: its shape, the tiger stripes and its numbers, for the mesh, the input files and the pictures.

All lengths are in m. The origin is the center of the moon, x points to Saturn, z to the north pole. The stripes lie around
the south pole.
"""

from typing import NamedTuple

import numpy as np


class Ellipsoid:
    """The surface sum(((x - center) / axes)^2) = 1, whose center may lie off the moon's one along z."""

    def __init__(self, axes, center=0.0):
        self.axes = np.array(axes, float)
        self.center = np.array([0.0, 0.0, center])

    def radius(self, points):
        """How far the surface is from the center of the moon in the directions of the points."""
        points = np.asarray(points, float)
        d = points / np.linalg.norm(points, axis=-1, keepdims=True)
        a = ((d / self.axes) ** 2).sum(-1)
        b = (d * self.center / self.axes**2).sum(-1)
        c = ((self.center / self.axes) ** 2).sum() - 1.0
        return (b + np.sqrt(b * b - a * c)) / a

    def onto(self, points):
        """The points moved to the surface, towards the center of the moon or away from it."""
        points = np.asarray(points, float)
        length = np.linalg.norm(points, axis=-1)
        return points * (self.radius(points) / length)[..., None]


# The shape of the surface is that of Cassini's pictures. The ice is 6 km thick at the south pole, 14 km at the north pole
# and 26 to 28 km at the equator, 21 km on average, the ocean 39 km deep.
SURFACE = Ellipsoid((256.2e3, 251.4e3, 248.6e3))
ICE_BASE = Ellipsoid((228.5e3, 225.5e3, 238.6e3), center=-4.0e3)
CORE = Ellipsoid((194.0e3, 191.3e3, 189.7e3))
GRAVITY = 0.113

# the porous top of the core below the stripes: down to this depth, and this far from the axis
POROUS_DEPTH = 6.0e3
POROUS_RADIUS = 70.0e3


# A tiger stripe is a cone over a curve, so that it cuts the ice vertically everywhere. The curve lies in the plane PLANE
# below the center, where a point (x, y, z) of the moon shows at (x, y) * PLANE / -z, as a cubic: it runs along `angle`
# (degrees from x) from -half to half around the center, and lies sum(shape[k] * (s / half)^k) to the left of that line.
PLANE = 250.0e3


class Stripe(NamedTuple):
    name: str
    center: tuple
    angle: float
    half: float
    shape: tuple

    def axes(self):
        a = np.radians(self.angle)
        return np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])

    def off(self, s):
        """How far the curve is from its line at s."""
        return np.polynomial.polynomial.polyval(np.asarray(s) / self.half, self.shape)

    def slope(self, s):
        d = np.polynomial.polynomial.polyder(self.shape)
        return np.polynomial.polynomial.polyval(np.asarray(s) / self.half, d) / self.half

    def curve(self, s):
        """The points of the curve in the plane."""
        s = np.asarray(s, float)
        e, n = self.axes()
        return np.array(self.center) + s[..., None] * e + self.off(s)[..., None] * n

    def along(self, xy):
        """(s, distance to the left of the curve at that s) of points of the plane."""
        e, n = self.axes()
        d = np.asarray(xy, float) - np.array(self.center)
        s = d @ e
        inside = np.clip(s, -self.half, self.half)
        return s, d @ n - self.off(inside)

    def distance(self, xy):
        """About the distance of points of the plane from the curve."""
        s, left = self.along(xy)
        inside = np.clip(s, -self.half, self.half)
        return np.hypot(np.abs(left) / np.hypot(1.0, self.slope(inside)), s - inside)

    def length(self):
        s = np.linspace(-self.half, self.half, 2001)
        return float(np.hypot(*np.diff(self.curve(s), axis=0).T).sum())


# cubics through the jets that Porco et al. (2014) found on each stripe (jets.csv), without the side branches
STRIPES = (
    Stripe("Damascus", (14.3e3, 42.1e3), -31.0, 54.8e3, (-1.14e3, 5.04e3, 2.71e3, -7.74e3)),
    Stripe("Baghdad", (4.0e3, 6.4e3), -39.1, 85.0e3, (-1.51e3, 1.59e3, 4.30e3, -2.33e3)),
    Stripe("Cairo", (-25.6e3, -16.9e3), -35.0, 69.9e3, (-4.27e3, 5.16e3, 11.14e3, -8.98e3)),
    Stripe("Alexandria", (-53.5e3, -42.7e3), -33.9, 41.2e3, (4.47e3, -1.72e3, -8.42e3, 1.87e3)),
)
# the direction of the shear stress around the south pole: along the stripes, on average
SHEAR_ANGLE = -35.5


def on_plane(points):
    """Where points of the southern half show in the plane of the stripes."""
    points = np.asarray(points, float)
    return points[..., :2] * (PLANE / -points[..., 2:])


def from_plane(xy, radius):
    """The points at the distance `radius` from the center that show at xy."""
    xy = np.asarray(xy, float)
    d = np.concatenate([xy, np.full(xy.shape[:-1] + (1,), -PLANE)], axis=-1)
    return d * (radius / np.linalg.norm(d, axis=-1))[..., None]


def onto_stripe(points, stripe):
    """The points moved sideways to the stripe, at their distance from the center."""
    points = np.asarray(points, float)
    s, _ = stripe.along(on_plane(points))
    return from_plane(stripe.curve(s), np.linalg.norm(points, axis=-1))


def distance_to_stripes(points):
    """About the distance to the nearest stripe along the surface; far away for points of the northern half."""
    points = np.asarray(points, float)
    south = points[..., 2] < -100.0e3
    result = np.full(points.shape[:-1], 1.0e6)
    if south.any():
        xy = on_plane(points[south])
        result[south] = np.min([stripe.distance(xy) for stripe in STRIPES], axis=0)
    return result


# The pictures show the moon without what lies at x > CUT and y > CUT, so that the ice, the ocean and the core show.
CUT = 48.0e3


# the groups of the mesh, and what computes in them
OCEAN, ICE, WEAK, CORE_ROCK, POROUS = 1, 2, 3, 4, 5
NAMES = {
    OCEAN: "ocean",
    ICE: "ice",
    WEAK: "ice that may break",
    CORE_ROCK: "core",
    POROUS: "porous top of the core",
}


def main():
    """Prints the thicknesses of the layers and what the moon weighs."""
    turn = np.linspace(0, 2 * np.pi, 361)[:-1]
    z = np.linspace(-1, 1, 181)
    z = 0.5 * (z[1:] + z[:-1])
    d = np.stack(
        [
            np.sqrt(1 - z[:, None] ** 2) * np.cos(turn),
            np.sqrt(1 - z[:, None] ** 2) * np.sin(turn),
            np.broadcast_to(z[:, None], (z.size, turn.size)),
        ],
        axis=-1,
    )
    rs, ri, rc = (e.radius(d) for e in (SURFACE, ICE_BASE, CORE))
    print(f"mean radius {rs.mean() / 1e3:.1f} km, core {rc.mean() / 1e3:.1f} km")
    print(
        f"ice {(rs - ri).mean() / 1e3:.1f} km thick, {(rs - ri).min() / 1e3:.1f} to {(rs - ri).max() / 1e3:.1f} km"
    )
    print(f"ocean {(ri - rc).mean() / 1e3:.1f} km deep")
    for name, at in (
        ("south", (0, 0, -1)),
        ("north", (0, 0, 1)),
        ("x", (1, 0, 0)),
        ("y", (0, 1, 0)),
    ):
        at = np.array(at, float)
        print(f"  {name:5s}: ice {(SURFACE.radius(at) - ICE_BASE.radius(at)) / 1e3:.2f} km")
    cube = lambda r: (r**3).mean()
    weight = 2400 * cube(rc) + 1020 * (cube(ri) - cube(rc)) + 925 * (cube(rs) - cube(ri))
    print(f"mean density {weight / cube(rs):.0f} kg/m3 (Enceladus: 1609)")
    for stripe in STRIPES:
        s = np.linspace(-stripe.half, stripe.half, 101)
        points = from_plane(stripe.curve(s), 1.0)
        thick = SURFACE.radius(points) - ICE_BASE.radius(points)
        print(
            f"{stripe.name:10s} {stripe.length() / 1e3:5.0f} km long, through {thick.min() / 1e3:.1f} to"
            f" {thick.max() / 1e3:.1f} km of ice"
        )


if __name__ == "__main__":
    main()
