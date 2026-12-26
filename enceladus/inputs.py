#!/usr/bin/env python3
"""inputs.py [DIR] [options]: what SeisSol reads for a run of Enceladus besides its mesh: the parameter file, the materials,
the friction, the receivers. The shape comes from model.py."""

import argparse
from pathlib import Path

import numpy as np

import model as m

WATER, ICE = 1020.0, 925.0  # densities, for the pressures
# Qp = LOSS (vp / vs)^2 Qs: at 0.75, a pure compression would lose nothing, and the fit over the band could make it gain
# energy; slightly below, it loses a little, for all Qs from 50 on
LOSS = 0.72


def waves(seed, shortest, longest, count=36):
    """Plane waves with random directions and phases, which perturb the speeds with a standard deviation of one."""
    rng = np.random.default_rng(seed)
    length = np.exp(rng.uniform(np.log(shortest), np.log(longest), count))
    direction = rng.normal(size=(count, 3))
    k = 2 * np.pi / length[:, None] * direction / np.linalg.norm(direction, axis=1)[:, None]
    size = length**0.35
    size /= np.sqrt((size**2).sum() / 2)
    rows = np.concatenate([k, rng.uniform(0, 2 * np.pi, (count, 1)), size[:, None]], axis=1)
    return ",\n".join("  {%.8e, %.8e, %.8e, %.5f, %.5f}" % tuple(row) for row in rows)


def noise_lua(*arguments):
    return f"""
local waves = {{
{waves(*arguments)}
}}
local function noise(x, y, z)
  local s = 0.0
  for i = 1, #waves do
    local w = waves[i]
    s = s + w[5] * math.cos(w[1] * x + w[2] * y + w[3] * z + w[4])
  end
  return math.max(-2.2, math.min(2.2, s))
end
"""


def radius_lua(name, shape):
    """The distance of an ellipsoid from the center in a direction."""
    a, b, c = shape.axes.tolist()
    z = float(shape.center[2])
    return f"""
local function {name}(dx, dy, dz)
  local p = (dx / {a}) ^ 2 + (dy / {b}) ^ 2 + (dz / {c}) ^ 2
  local q = dz * ({z / c**2!r})
  return (q + math.sqrt(q * q - p * ({(z / c) ** 2 - 1.0!r}))) / p
end
"""


def ice_lua(args):
    """The speeds of the ice and its density, from its temperature. Heat is conducted through it, better where it is cold."""
    return (
        radius_lua("surface", m.SURFACE)
        + radius_lua("base", m.ICE_BASE)
        + noise_lua(2005, 9.0e3, 60.0e3)
        + f"""
local function ice(x, y, z)
  local r = math.sqrt(x * x + y * y + z * z)
  local top, low = surface(x / r, y / r, z / r), base(x / r, y / r, z / r)
  local thick = top - low
  local depth = math.max(0.0, math.min(thick, top - r))
  local t = {args.cold} * ({args.warm / args.cold!r}) ^ (depth / thick)
  -- Kohnen (1974); loose and cracked at the surface
  local loose = math.exp(-depth / 1000.0)
  local share = (1.0 - 0.25 * loose) * (1.0 + {args.ice_noise} * noise(x, y, z))
  local vp = (3795.0 - 2.30 * (t - 273.15)) * share
  local vs = (1915.0 - 1.20 * (t - 273.15)) * share
  local rho = 917.0 * (1.0 - 1.0e-4 * (t - 273.15)) * (1.0 - 0.1 * loose)
  local qs = math.min(1500.0, {args.warm_q} * math.exp(3.2 * ({args.warm} / t - 1.0)))
  return depth, thick, t, vp, vs, rho, qs
end
"""
    )


def stripes_lua():
    """The nearest stripe of a point: how far it is, its number, and where along it (cf. model.Stripe)."""
    rows = []
    for stripe in m.STRIPES:
        a = np.radians(stripe.angle)
        rows.append(
            [*stripe.center, float(np.cos(a)), float(np.sin(a)), stripe.half, *stripe.shape]
        )
    text = ",\n".join("  {" + ", ".join(repr(float(v)) for v in row) + "}" for row in rows)
    return f"""
local stripes = {{
{text}
}}
local function nearest(x, y, z)
  local scale = {m.PLANE} / math.max(1.0, -z)
  local best, which, along = 1.0e9, 0, 0.0
  for i = 1, #stripes do
    local q = stripes[i]
    local dx, dy = x * scale - q[1], y * scale - q[2]
    local s, n = dx * q[3] + dy * q[4], dy * q[3] - dx * q[4]
    local t = math.max(-1.0, math.min(1.0, s / q[5]))
    local off = q[6] + t * (q[7] + t * (q[8] + t * q[9]))
    local slope = (q[7] + t * (2.0 * q[8] + 3.0 * t * q[9])) / q[5]
    local d = math.sqrt((n - off) ^ 2 / (1.0 + slope * slope) + (s - t * q[5]) ^ 2)
    if d < best then best, which, along = d, i, s end
  end
  return best, which, along
end
"""


def background_lua(args):
    """The effective stress before the rupture: a pressure (the tides and the weight of the ice, less the water in the
    cracks, which stands as high as the ice floats) and a horizontal shear along the stripes, as a share of it.
    """
    angle = np.radians(m.SHEAR_ANGLE)
    return f"""
local function background(x, y, z, depth, thick)
  local dry = {1.0 - ICE / WATER!r} * thick
  local pressure = {args.pressure} + {ICE * m.GRAVITY!r} * depth - {WATER * m.GRAVITY!r} * math.max(0.0, depth - dry)
  local shear = {args.ratio} * pressure
  -- up, along the stripes, and to the left of them
  local r = math.sqrt(x * x + y * y + z * z)
  local ux, uy, uz = x / r, y / r, z / r
  local k = {float(np.cos(angle))!r} * ux + ({float(np.sin(angle))!r}) * uy
  local ex, ey, ez = {float(np.cos(angle))!r} - k * ux, {float(np.sin(angle))!r} - k * uy, -k * uz
  local n = math.sqrt(ex * ex + ey * ey + ez * ez)
  ex, ey, ez = ex / n, ey / n, ez / n
  local lx, ly, lz = uy * ez - uz * ey, uz * ex - ux * ez, ux * ey - uy * ex
  -- the directions of a right-lateral shear of size one
  return pressure, shear, 2.0 * ex * lx, 2.0 * ey * ly, 2.0 * ez * lz, ex * ly + ey * lx, ey * lz + ez * ly, ex * lz + ez * lx
end
"""


def indent(text, by):
    return "\n".join(" " * by + line if line else line for line in text.strip("\n").split("\n"))


def lua_map(returns, code, body):
    return f"""!LuaMap
returns: [{", ".join(returns)}]
function: |
{indent(code, 2)}
  function f (p)
    local x, y, z = p["x"], p["y"], p["z"]
{indent(body, 4)}
  end
"""


def material(args):
    parts = {}
    # cold salty water; the pressure at the bottom of the ocean, 7 MPa, makes it 11 m/s faster
    parts[m.OCEAN] = lua_map(
        ["rho", "lambda", "mu"],
        radius_lua("surface", m.SURFACE),
        f"""
local r = math.sqrt(x * x + y * y + z * z)
local pressure = {WATER * m.GRAVITY!r} * (surface(x / r, y / r, z / r) - r)
local c = 1430.0 + 1.6e-6 * pressure
return {{rho = {WATER}, lambda = {WATER} * c * c, mu = 0.0}}
""",
    )
    parts[m.ICE] = lua_map(
        ["rho", "mu", "lambda", "Qp", "Qs"],
        ice_lua(args),
        f"""
local depth, thick, t, vp, vs, rho, qs = ice(x, y, z)
local mu = rho * vs * vs
return {{rho = rho, mu = mu, lambda = rho * vp * vp - 2.0 * mu, Qp = {LOSS} * (vp / vs) ^ 2 * qs, Qs = qs}}
""",
    )
    # the ice that breaks: the modulus of the damage is a share of the one for which the solid loses its convexity at a
    # damage of one at the onset (Lyakhovsky et al., 1997)
    parts[m.WEAK] = lua_map(
        ["rho", "lambda0", "mu0", "gammaR", "xi0", "Cd"]
        + ["eps_xx0", "eps_yy0", "eps_zz0", "eps_xy0", "eps_yz0", "eps_xz0"],
        ice_lua(args) + stripes_lua() + background_lua(args),
        f"""
local depth, thick, t, vp, vs, rho = ice(x, y, z)
local mu = rho * vs * vs
local lambda = rho * vp * vp - 2.0 * mu
local xi0 = {args.onset}
local l = lambda / mu
local a, b = 3.0 - xi0 * xi0, xi0 * (2.0 + 6.0 * l - l * xi0 * xi0)
local g = (math.sqrt(b * b + 4.0 * a * (4.0 + 6.0 * l)) - b) / (2.0 * a)
local pressure, shear, xx, yy, zz, xy, yz, xz = background(x, y, z, depth, thick)
local mean, by = -pressure / (3.0 * lambda + 2.0 * mu), shear / (2.0 * mu)
-- the ice breaks close to the stripes, and flows rather than breaks where it is warm
local away = nearest(x, y, z) / {args.damage_width}
local stiff = math.max(0.0, math.min(1.0, ({args.warm} - t) / 30.0))
return {{rho = rho, lambda0 = lambda, mu0 = mu, gammaR = {args.gamma} * g * mu, xi0 = xi0,
  Cd = {args.damage_rate} * stiff * math.exp(-away * away),
  eps_xx0 = mean + by * xx, eps_yy0 = mean + by * yy, eps_zz0 = mean + by * zz,
  eps_xy0 = by * xy, eps_yz0 = by * yz, eps_xz0 = by * xz}}
""",
    )
    # loose rock full of water, denser with the depth
    core = radius_lua("seafloor", m.CORE) + noise_lua(1789, 25.0e3, 120.0e3) + f"""
local function rock(x, y, z)
  local r = math.max(1.0, math.sqrt(x * x + y * y + z * z))
  local depth = math.max(0.0, seafloor(x / r, y / r, z / r) - r)
  local grown = 1.0 - math.exp(-depth / 60000.0)
  local vp = (3400.0 + 1400.0 * grown) * (1.0 + {args.core_noise} * noise(x, y, z))
  return depth, vp, vp / (1.9 - 0.1 * grown), 2400.0
end
"""
    parts[m.CORE_ROCK] = lua_map(
        ["rho", "mu", "lambda", "Qp", "Qs"],
        core,
        f"""
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
return {{rho = rho, mu = mu, lambda = rho * vp * vp - 2.0 * mu, Qp = {LOSS} * (vp / vs) ^ 2 * {args.core_q}, Qs = {args.core_q}}}
""",
    )
    # the same rock with its water: undrained, it has the speeds of the rock around it
    parts[m.POROUS] = lua_map(
        [
            "bulk_solid",
            "rho",
            "lambda",
            "mu",
            "porosity",
            "permeability",
            "tortuosity",
            "bulk_fluid",
            "rho_fluid",
            "viscosity",
        ],
        core,
        f"""
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
local undrained = rho * vp * vp - 4.0 / 3.0 * mu
local pores, solid, water = {args.porosity}, 5.0e10, 2.1e9
local frame = undrained
for i = 1, 30 do
  local a = 1.0 - frame / solid
  frame = undrained - a * a / (pores / water + (a - pores) / solid)
end
return {{bulk_solid = solid, rho = (rho - pores * {WATER}) / (1.0 - pores), lambda = frame - 2.0 / 3.0 * mu, mu = mu,
  porosity = pores, permeability = {args.permeability}, tortuosity = 2.0, bulk_fluid = water, rho_fluid = {WATER},
  viscosity = 1.0e-3}}
""",
    )
    text = "!Any\ncomponents:\n"
    for group in args.groups:
        text += f"  # {m.NAMES[group]}\n  - !GroupFilter\n    groups: [{group}]\n    components:\n"
        block = indent(parts[group], 8)
        text += "      - " + block[8:] + "\n"
    return text


def start_point(args):
    """Where the rupture starts: in the middle of the ice on Baghdad Sulcus."""
    stripe = next(s for s in m.STRIPES if s.name == args.start)
    p = m.from_plane(stripe.curve(np.array(args.start_at)), 1.0)
    return p * 0.5 * (m.SURFACE.radius(p) + m.ICE_BASE.radius(p))


def fault(args):
    s = start_point(args).tolist()
    names = ["s_xx", "s_yy", "s_zz", "s_xy", "s_yz", "s_xz"]
    nuc = ["nuc_xx", "nuc_yy", "nuc_zz", "nuc_xy", "nuc_yz", "nuc_xz"]
    rest = ["rs_a", "rs_sl0", "rs_srW", "tp_halfWidthShearZone", "tp_hydraulicDiffusivity"]
    return lua_map(
        names + nuc + rest,
        radius_lua("surface", m.SURFACE) + radius_lua("base", m.ICE_BASE) + background_lua(args),
        f"""
local r = math.sqrt(x * x + y * y + z * z)
local top, low = surface(x / r, y / r, z / r), base(x / r, y / r, z / r)
local depth, thick = math.max(0.0, top - r), top - low
local pressure, shear, xx, yy, zz, xy, yz, xz = background(x, y, z, depth, thick)
-- the overstress that starts the rupture, in a round patch
local d = math.sqrt((x - ({s[0]!r})) ^ 2 + (y - ({s[1]!r})) ^ 2 + (z - ({s[2]!r})) ^ 2) / {args.patch}
local over = 0.0
if d < 1.0 then over = {args.overstress} * pressure * math.exp(d * d / (d * d - 1.0)) end
return {{s_xx = 0.0, s_yy = 0.0, s_zz = 0.0, s_xy = 0.0, s_yz = 0.0, s_xz = 0.0,
  nuc_xx = over * xx, nuc_yy = over * yy, nuc_zz = over * zz, nuc_xy = over * xy, nuc_yz = over * yz, nuc_xz = over * xz,
  rs_a = {args.direct}, rs_sl0 = {args.slip_distance}, rs_srW = {args.weakening_rate},
  tp_halfWidthShearZone = {args.shear_zone}, tp_hydraulicDiffusivity = {args.hydraulic}}}
""",
    )


def checkpoints(args):
    return (
        f"Checkpoint = 1\ncheckPointInterval = {args.checkpoint}\n" if args.checkpoint > 0 else ""
    )


def times(args, often, until, rarely):
    """An output that writes often at first, and then rarely: the fields of its section."""
    until = min(until, args.end)
    extra = [
        t
        for t in (often * k for k in range(1, int(until / often + 1.0e-6) + 1))
        if abs(t / rarely - round(t / rarely)) > 1.0e-6
    ]
    return f"{rarely}", " ".join(f"{t:g}" for t in extra)


def walls(args):
    """The outputs of the ocean and of the ice around the planes x = CUT and y = CUT."""
    end = 300.0e3
    interval, extra = times(args, args.interval, args.waves_leave, args.late_interval)
    text = ""
    parts = (
        ("ocean", f"{m.OCEAN}", "0 1 1 1 0 0 0 0 0"),
        ("ice", f"{m.ICE} {m.WEAK}", "0 0 0 0 0 0 1 1 1"),
    )
    for i, (name, groups, mask) in enumerate(parts):
        for k, plane in enumerate("xy"):
            near = f"{m.CUT - args.wall} {m.CUT + args.wall}"
            along = f"{m.CUT - args.wall} {end}"
            across = f"{near} {along}" if plane == "x" else f"{along} {near}"
            text += f"""&OutputVolume{2 + 2 * i + k}
name = '{name}-{plane}'
groups = {groups}
bounds = {across} {-end} {end}
mask = {mask}
interval = {interval}
extratimes = {extra}
vtkorder = {args.output_order}
/
"""
    return text.rstrip()


def parameters(args):
    pairs = {
        m.OCEAN: args.ocean_config,
        m.WEAK: args.weak_config,
        m.CORE_ROCK: args.core_config,
        m.POROUS: args.porous_config,
    }
    config_map = "; ".join(f"{g}:{c}" for g, c in pairs.items() if g in args.groups)
    angle = np.radians(m.SHEAR_ANGLE + 90.0)
    waves = times(args, args.interval, args.waves_leave, args.late_interval)
    rupture = times(args, args.fault_interval, args.rupture_ends, 10.0)
    damage = times(args, args.damage_interval, args.rupture_ends, 100.0)
    return f"""&equations
Configuration = '{args.ice_config}'                 ! group {m.ICE}
ConfigMap = '{config_map}'
MaterialFileName = 'material.yaml'
FreqCentral = {args.frequency}
FreqRatio = 100
numflux = 'godunov'
numfluxnearfault = 'rusanov'
! the ice that breaks
heldbackground = 1
damagestop = '{args.damage_stop}'
damagesaturation = 'convex'
breakagerate = {args.breakage * args.damage_rate!r}
healingrate = 0.0
betaalpha = 0.05
ab0 = {args.granular!r}
ab1 = 0.0
ab2 = {2.5 * args.granular!r}
ab3 = 0.0
/

&IniCondition
cICType = 'Zero'
/

&DynamicRupture
FL = 103
ModelFileName = 'fault.yaml'
XRef = {float(np.cos(angle))!r}      ! across the stripes, to their left
YRef = {float(np.sin(angle))!r}
ZRef = 0.0
refPointMethod = 1
RS_f0 = {args.friction}
RS_sr0 = 1.0e-6
RS_b = {args.evolution}
RS_muW = {args.weak_friction}
RS_iniSlipRate1 = {args.creep!r}
RS_iniSlipRate2 = 0.0
t_0 = {args.ramp}
thermalPress = 1
tp_iniTemp = 250.0
tp_iniPressure = 0.0
tp_thermalDiffusivity = 1.1e-6
tp_heatCapacity = 1.9e6
tp_undrainedTPResponse = {args.pressurization!r}
OutputPointType = 4
SlipRateOutputType = 1
/

&Elementwise
printtimeinterval_sec = {rupture[0]}
extratimes = {rupture[1]}
! slip rate, traction, slip, its largest rate, time of the rupture, pressure and temperature of the brine
OutputMask = 1 1 0 0 0 1 0 0 1 1 0 1
vtkorder = {args.output_order}
/

&SourceType
/

&MeshNml
MeshFile = '{args.mesh}'
meshgenerator = 'PUML'
/

&Discretization
CFL = 0.5
ClusteredLTS = 2
/

&Output
OutputFile = 'output/enceladus'
wavefieldoutput = 0
iOutputMask = 0 0 0 0 0 0 0 0 0
SurfaceOutput = 1
SurfaceOutputMask = 0 0 0 0 0 0 1 1 1
SurfaceOutputInterval = {waves[0]}
surfaceextratimes = {waves[1]}
surfacevtkorder = {args.output_order}
ReceiverOutput = 1
RFileName = 'receivers.dat'
pickdt = 0.1
ReceiverOutputInterval = 20.0
EnergyOutput = 1
EnergyTerminalOutput = 1
EnergyOutputInterval = {args.energy_interval}
{checkpoints(args)}/

! the damage of the ice around the stripes, and the velocity in the planes that the pictures cut
&OutputVolume
name = 'damage'
groups = {m.WEAK}
mask = 0 0 0 0 0 0 0 0 0 1 1
interval = {damage[0]}
extratimes = {damage[1]}
vtkorder = {args.output_order}
/
{walls(args)}

&AbortCriteria
EndTime = {args.end}
/

&Analysis
/

&Debugging
/
"""


def arguments():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("dir", type=Path, nargs="?", default=Path("."))
    parser.add_argument("--mesh", default="mesh.puml.h5", help="as the parameter file names it")

    run = parser.add_argument_group("run and outputs").add_argument
    run("--end", type=float, default=600.0, help="end of the run, s")
    run(
        "--interval",
        type=float,
        default=1.0,
        help="between two outputs of the surface and of the planes that the pictures cut, s",
    )
    run(
        "--waves-leave",
        type=float,
        default=120.0,
        help="from this time on, these outputs come every --late-interval, s",
    )
    run("--late-interval", type=float, default=2.0)
    run(
        "--rupture-ends",
        type=float,
        default=80.0,
        help="from this time on, the fault comes every 10 s and the damage every 100 s",
    )
    run(
        "--wall",
        type=float,
        default=14.0e3,
        help="the cells with a corner this close to such a plane are written, m",
    )
    run("--damage-interval", type=float, default=10.0)
    run("--fault-interval", type=float, default=0.5)
    run("--energy-interval", type=float, default=1.0)
    run("--output-order", type=int, default=2)
    run("--checkpoint", type=float, default=0.0, help="between two checkpoints, s; none if zero")

    parts = parser.add_argument_group("what computes where (names of configurations)").add_argument
    parts(
        "--groups",
        type=lambda t: [int(g) for g in t.split(",")],
        default=[1, 2, 3, 4, 5],
        help="the groups that the mesh has (see model.py)",
    )
    parts("--ocean-config", default="acoustic-o6-f32")
    parts("--ice-config", default="viscoelastic-m3-o5-f32")
    parts("--weak-config", default="damage-o4-f64")
    parts("--core-config", default="viscoelastic-m3-o5-f32")
    parts("--porous-config", default="poroelastic-o4-f64")

    layers = parser.add_argument_group("ice, ocean and core").add_argument
    layers("--cold", type=float, default=90.0, help="temperature at the surface, K")
    layers("--warm", type=float, default=272.0, help="temperature at the lower side of the ice, K")
    layers(
        "--warm-q", type=float, default=60.0, help="quality factor of the S waves in the warm ice"
    )
    layers(
        "--ice-noise", type=float, default=0.02, help="standard deviation of the speeds of the ice"
    )
    layers(
        "--core-noise",
        type=float,
        default=0.03,
        help="standard deviation of the speeds of the core",
    )
    layers("--core-q", type=float, default=120.0, help="quality factor of the S waves in the core")
    layers("--porosity", type=float, default=0.25, help="of the top of the core")
    layers("--permeability", type=float, default=1.0e-12, help="of the top of the core, m2")
    layers(
        "--frequency",
        type=float,
        default=0.1,
        help="in the middle of the band of constant attenuation, Hz",
    )

    stress = parser.add_argument_group("stress before the rupture").add_argument
    stress(
        "--pressure",
        type=float,
        default=1.0e5,
        help="of the tides, which presses the stripes together, Pa",
    )
    stress("--ratio", type=float, default=0.45, help="shear stress over the effective pressure")

    rupture = parser.add_argument_group("rupture").add_argument
    rupture(
        "--start",
        default="Baghdad",
        choices=[s.name for s in m.STRIPES],
        help="the stripe that breaks first",
    )
    rupture("--start-at", type=float, default=-30.0e3, help="where on it, m from its middle")
    rupture(
        "--overstress",
        type=float,
        default=0.5,
        help="of the patch where the rupture starts, over the pressure",
    )
    rupture("--patch", type=float, default=6.0e3, help="radius of the patch, m")
    rupture("--ramp", type=float, default=3.0, help="over which the overstress grows, s")
    rupture("--creep", type=float, default=1.0e-9, help="slip rate before the rupture, m/s")
    rupture("--friction", type=float, default=0.55, help="coefficient at a slip rate of 1e-6 m/s")
    rupture("--weak-friction", type=float, default=0.12, help="coefficient at high slip rates")
    rupture(
        "--weakening-rate",
        type=float,
        default=0.01,
        help="slip rate at which the fault weakens, m/s",
    )
    rupture("--direct", type=float, default=0.01, help="direct effect a")
    rupture("--evolution", type=float, default=0.014, help="evolution effect b")
    rupture("--slip-distance", type=float, default=0.02, help="of the state, m")
    rupture(
        "--shear-zone", type=float, default=0.02, help="half the width of the zone that slips, m"
    )
    rupture("--hydraulic", type=float, default=1.0e-4, help="hydraulic diffusivity, m2/s")
    rupture(
        "--pressurization", type=float, default=3.4e4, help="undrained response of the brine, Pa/K"
    )

    damage = parser.add_argument_group("damage around the stripes").add_argument
    damage(
        "--onset", type=float, default=0.85, help="strain invariant ratio at which damage starts"
    )
    damage(
        "--gamma",
        type=float,
        default=0.4,
        help="the modulus of the damage over the one of Lyakhovsky et al. (1997)",
    )
    damage("--damage-rate", type=float, default=2.0, help="1/(Pa s)")
    damage(
        "--breakage",
        type=float,
        default=10.0,
        help="rate of the breakage over the one of the damage",
    )
    damage("--granular", type=float, default=3.5e8, help="modulus of the broken ice, Pa")
    damage(
        "--damage-width",
        type=float,
        default=1.3e3,
        help="how far from a stripe the rate falls to 1/e, m",
    )
    damage("--damage-stop", choices=("cell", "limiter", "point"), default="point")
    return parser.parse_args()


def stations():
    """Every five degrees along two great circles through the south pole: across the stripes and along them."""
    points = []
    for azimuth in (m.SHEAR_ANGLE + 90.0, m.SHEAR_ANGLE):
        a = np.radians(azimuth)
        for angle in np.radians(np.arange(0.0, 360.0, 5.0)):
            d = np.array([np.sin(angle) * np.cos(a), np.sin(angle) * np.sin(a), -np.cos(angle)])
            points.append(d * (m.SURFACE.radius(d) - 50.0))
    return points


def main():
    args = arguments()
    args.dir.mkdir(parents=True, exist_ok=True)
    (args.dir / "material.yaml").write_text(material(args))
    (args.dir / "fault.yaml").write_text(fault(args))
    (args.dir / "parameters.par").write_text(parameters(args))
    points = stations()
    # in the ocean and at the center of the core
    south = np.array([0.0, 0.0, -1.0])
    points += [
        south * (m.CORE.radius(south) + 500.0),
        -south * (m.CORE.radius(south) + 500.0),
        south * 100.0,
    ]
    (args.dir / "receivers.dat").write_text("".join("%.3f %.3f %.3f\n" % tuple(p) for p in points))


if __name__ == "__main__":
    main()
