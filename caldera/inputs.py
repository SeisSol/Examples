#!/usr/bin/env python3
"""inputs.py [DIR] [options]: what SeisSol reads for a run of the caldera besides its mesh: the parameter file, the
materials, the friction, the receivers. The shape comes from model.py."""

import argparse
from pathlib import Path

import numpy as np

import model as m

# waves that perturb the speeds of the rock, by a few percent on scales of half a kilometer to three
rng = np.random.default_rng(2015)
WAVES = []
for _ in range(36):
    length = float(np.exp(rng.uniform(np.log(550.0), np.log(3200.0))))
    direction = rng.normal(size=3) * (1.0, 1.0, 1.6)  # flatter than wide
    direction /= np.linalg.norm(direction)
    WAVES.append(
        (*(2 * np.pi / length * direction), float(rng.uniform(0, 2 * np.pi)), length**0.35)
    )
NORM = np.sqrt(sum(w[4] ** 2 for w in WAVES) / 2)

# where the rupture starts: on the south-eastern side of the ring, in the middle of its height
START_ANGLE = float(np.radians(-60.0))
START_HEIGHT = -2500.0


def start_point():
    r = float(m.ring_radius(START_HEIGHT))
    p = np.array(
        [r * np.cos(START_ANGLE) * m.SCALE_X, r * np.sin(START_ANGLE) * m.SCALE_Y, START_HEIGHT]
    )
    return m.to_space(p)


def shape_lua():
    """The sea floor and the axes of the ring, as model.py has them."""
    cones = "\n".join(
        f"  t = t + {h} * math.exp(-((x - {cx}) ^ 2 + (y - {cy}) ^ 2) / {w} ^ 2)".replace(
            "- -", "+ "
        )
        for cx, cy, h, w in m.CONES
    )
    return f"""
local function radius(x, y)
  return math.sqrt((x / {m.SCALE_X!r}) ^ 2 + (y / {m.SCALE_Y!r}) ^ 2)
end
local function tanh(a)
  if a > 20.0 then return 1.0 end
  if a < -20.0 then return -1.0 end
  local e = math.exp(2.0 * a)
  return (e - 1.0) / (e + 1.0)
end
local function seafloor(x, y)
  local r2 = x * x + y * y
  local t = 800.0 * math.exp(-r2 / 4500.0 ^ 2) - 350.0
  t = t - 65.0 * (1.0 - tanh((radius(x, y) - {m.RING_BASE}) / 120.0))
  t = t + 130.0 * math.exp(-((x + 0.12 * y) / 800.0) ^ 2) * (1.0 - math.exp(-((y / 3600.0) ^ 4)))
{cones}
  return {m.FLOOR} + t
end
"""


def rock_lua():
    """The speeds of the rock and its density, below the sea floor."""
    waves = ",\n".join(
        f"  {{{a:.8e}, {b:.8e}, {c:.8e}, {d:.5f}, {e / NORM:.5f}}}" for a, b, c, d, e in WAVES
    )
    return shape_lua() + f"""
local waves = {{
{waves}
}}
local function rock(x, y, z)
  local depth = math.max(0.0, seafloor(x, y) - z)
  local s = 0.0
  for i = 1, #waves do
    local w = waves[i]
    s = s + w[5] * math.cos(w[1] * x + w[2] * y + w[3] * z + w[4])
  end
  -- lava and dikes, then gabbro; slower inside the caldera, where young lava and debris fill it
  local vp = 2700.0 + 3700.0 * (1.0 - math.exp(-depth / 1100.0))
  local fill = 0.5 * (1.0 - tanh((radius(x, y) - {m.RING_BASE}) / 250.0)) * math.exp(-(depth / 350.0) ^ 2)
  vp = vp * (1.0 - 0.12 * fill) * (1.0 + PERTURBATION * math.max(-2.2, math.min(2.2, s)))
  local vs = vp / (1.75 + 0.1 * math.exp(-depth / 800.0))
  local rho = 310.0 * vp ^ 0.25
  return depth, vp, vs, rho
end
"""


def background_lua(args):
    """The effective stress before the eruption: a pressure from the weight of the rock in water, less close to the
    chamber, and a shear that holds up the block inside of the ring, as a share of that pressure."""
    return f"""
local function background(x, y, z)
  local lift = seafloor(x, y) - ({m.FLOOR})
  local depth = math.max(0.0, {m.FLOOR} + lift - z)
  -- close to the roof of the chamber, the pores and cracks hold melt at nearly the weight of the rock: how far above
  -- the roof, in the space of the mesh
  local above = (z + lift * {m.BOTTOM / (m.FLOOR - m.BOTTOM)!r}) / (1.0 + lift / {m.FLOOR - m.BOTTOM}) - ({m.ROOF})
  local c = math.min(1.0, math.max(0.0, above / {args.roof_fade}))
  local held = {args.roof_share} + {1.0 - args.roof_share!r} * c * c * (3.0 - 2.0 * c)
  local pressure = ({args.cohesive_pressure} + {args.gradient} * depth) * held
  local nx, ny = x / {m.SCALE_X!r} ^ 2, y / {m.SCALE_Y!r} ^ 2
  local n = math.max(1.0e-9, math.sqrt(nx * nx + ny * ny))
  nx, ny = nx / n, ny / n
  -- math.atan2 is gone from Lua 5.3 on
  local angle = (math.atan2 or math.atan)(y / {m.SCALE_Y!r}, x / {m.SCALE_X!r})
  local ratio = {args.ratio} + {args.ratio_change} * math.cos(angle - {START_ANGLE!r})
  -- the shear holds at the ring and fades away from it, nothing in the middle
  local away = (radius(x, y) - {m.RING_BASE * (1 + m.WIDENING / 2)!r}) / {args.shear_width}
  local shear = ratio * pressure * math.exp(-away * away)
  -- the reference height of the point, and how far it is from the ring there
  local height = {m.ROOF} + math.min({m.FLOOR - m.ROOF}, math.max(0.0, above))
  local off = radius(x, y) - {m.RING_BASE} * (1.0 + {m.WIDENING} * ({m.FLOOR} - height) / {m.FLOOR - m.ROOF})
  return pressure, shear, nx, ny, above, off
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
    rock = rock_lua().replace("PERTURBATION", str(args.perturbation))
    parts = {}
    parts[m.WATER] = "!ConstantMap\nmap:\n  rho: 1030.0\n  lambda: 2.25e9\n  mu: 0.0\n"
    # melt with a few percent of gas: slow, and it damps
    parts[m.MAGMA] = (
        f"!ConstantMap\nmap:\n  rho: 2500.0\n  lambda: {2500.0 * args.magma_speed**2!r}\n  mu: 0.0\n  Qp: 40.0\n  Qs: 0.0\n"
    )
    parts[m.EDIFICE] = lua_map(
        ["rho", "mu", "lambda", "Qp", "Qs"],
        rock,
        """
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
local qs = 35.0 + 0.05 * depth
return {rho = rho, mu = mu, lambda = rho * vp * vp - 2.0 * mu, Qp = 2.0 * qs, Qs = qs}
""",
    )
    # sheeted dikes along the rift (north to south): waves that cross them are slower. Hexagonal around x.
    c = [f"c{i}{j}" for i in range(1, 7) for j in range(i, 7)]
    if args.crust == "anisotropic":
        parts[m.CRUST] = lua_map(
            ["rho"] + c,
            rock,
            f"""
local depth, vp, vs, rho = rock(x, y, z)
local fast, slow = 1.0 + {args.anisotropy / 2}, 1.0 - {args.anisotropy / 2}
local pp, px = rho * (vp * fast) ^ 2, rho * (vp * slow) ^ 2
local ss, sx = rho * (vs * fast) ^ 2, rho * (vs * slow) ^ 2
local cross = px - 2.0 * sx
return {{rho = rho,
  c11 = px, c12 = cross, c13 = cross, c14 = 0.0, c15 = 0.0, c16 = 0.0,
  c22 = pp, c23 = pp - 2.0 * ss, c24 = 0.0, c25 = 0.0, c26 = 0.0,
  c33 = pp, c34 = 0.0, c35 = 0.0, c36 = 0.0,
  c44 = ss, c45 = 0.0, c46 = 0.0,
  c55 = sx, c56 = 0.0, c66 = sx}}
""",
        )
    else:
        parts[m.CRUST] = lua_map(
            ["rho", "mu", "lambda"],
            rock,
            """
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
return {rho = rho, mu = mu, lambda = rho * vp * vp - 2.0 * mu}
""",
        )
    # the solid that breaks: the modulus of the damage such that the solid loses its convexity for a damage of one at
    # the onset (Lyakhovsky et al., 1997), here for the ratio of the moduli at the point
    strain = ["eps_xx0", "eps_yy0", "eps_zz0", "eps_xy0", "eps_yz0", "eps_xz0"]
    parts[m.DAMAGE] = lua_map(
        ["rho", "lambda0", "mu0", "gammaR", "xi0", "Cd"] + strain,
        rock + background_lua(args),
        f"""
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
local lambda = rho * vp * vp - 2.0 * mu
local xi0 = {args.onset}
local l = lambda / mu
local a, b = 3.0 - xi0 * xi0, xi0 * (2.0 + 6.0 * l - l * xi0 * xi0)
local g = (math.sqrt(b * b + 4.0 * a * (4.0 + 6.0 * l)) - b) / (2.0 * a)
local pressure, shear, nx, ny, above, off = background(x, y, z)
local mean = -pressure / (3.0 * lambda + 2.0 * mu)
-- the hot rock above the chamber flows rather than breaks, what is loose at the sea floor breaks more slowly, and
-- what earlier collapses have left around the ring breaks first
local cold = math.min(1.0, math.max(0.0, above / {args.damage_fade}))
local firm = math.min(1.0, depth / {args.damage_depth})
firm = {args.damage_top} + {1.0 - args.damage_top!r} * firm * firm * (3.0 - 2.0 * firm)
return {{rho = rho, lambda0 = lambda, mu0 = mu, gammaR = {args.gamma} * g * mu, xi0 = xi0,
  Cd = {args.damage_rate} * firm * cold * cold * (3.0 - 2.0 * cold) * math.exp(-(off / {args.damage_width}) ^ 2),
  eps_xx0 = mean, eps_yy0 = mean, eps_zz0 = mean,
  eps_xy0 = 0.0, eps_yz0 = shear * ny / (2.0 * mu), eps_xz0 = shear * nx / (2.0 * mu)}}
""",
    )
    # the hydrothermal field: lava full of hot water
    parts[m.VENTS] = lua_map(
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
        rock,
        """
local depth, vp, vs, rho = rock(x, y, z)
local mu = rho * vs * vs
return {bulk_solid = 5.0e10, rho = 2900.0, lambda = rho * vp * vp - 2.0 * mu, mu = mu, porosity = 0.15,
  permeability = 1.0e-12, tortuosity = 2.0, bulk_fluid = 1.8e9, rho_fluid = 900.0, viscosity = 3.0e-4}
""",
    )
    text = "!Any\ncomponents:\n"
    for group in args.groups:
        text += f"  # {m.NAMES[group]}\n  - !GroupFilter\n    groups: [{group}]\n    components:\n"
        block = indent(parts[group], 8)
        text += "      - " + block[8:] + "\n"
    return text


def fault(args):
    s = start_point().tolist()
    code = shape_lua() + background_lua(args)
    names = ["s_xx", "s_yy", "s_zz", "s_xy", "s_yz", "s_xz"]
    nuc = ["nuc_xx", "nuc_yy", "nuc_zz", "nuc_xy", "nuc_yz", "nuc_xz"]
    rest = ["rs_a", "rs_sl0", "rs_srW", "tp_halfWidthShearZone", "tp_hydraulicDiffusivity"]
    return lua_map(
        names + nuc + rest,
        code,
        f"""
local depth = math.max(0.0, seafloor(x, y) - z)
local pressure, shear, nx, ny = background(x, y, z)
-- the overstress that starts the rupture, in a round patch
local d = math.sqrt((x - {s[0]!r}) ^ 2 + (y - {s[1]!r}) ^ 2 + (z - {s[2]!r}) ^ 2) / {args.patch}
local over = 0.0
if d < 1.0 then over = {args.overstress} * pressure * math.exp(d * d / (d * d - 1.0)) end
-- close to the sea floor the fault strengthens with the slip rate
local shallow = 0.5 * (1.0 - tanh((depth - {args.shallow}) / 60.0))
return {{s_xx = 0.0, s_yy = 0.0, s_zz = 0.0, s_xy = 0.0, s_yz = 0.0, s_xz = 0.0,
  nuc_xx = 0.0, nuc_yy = 0.0, nuc_zz = 0.0, nuc_xy = 0.0, nuc_yz = over * ny, nuc_xz = over * nx,
  rs_a = 0.01 + 0.01 * shallow, rs_sl0 = {args.slip_distance}, rs_srW = 0.1 + 0.9 * shallow,
  tp_halfWidthShearZone = 0.02, tp_hydraulicDiffusivity = {args.hydraulic}}}
""",
    )


def parameters(args):
    crust = args.crust_config
    base = f"{m.EDIFICE}"
    pairs = {
        m.WATER: args.water_config,
        m.MAGMA: args.magma_config,
        m.DAMAGE: args.damage_config,
        m.CRUST: crust,
        m.VENTS: args.vents_config,
    }
    config_map = "; ".join(f"{g}:{c}" for g, c in pairs.items() if g in args.groups)
    return f"""&equations
Configuration = '{args.edifice_config}'                 ! group {base}
ConfigMap = '{config_map}'
MaterialFileName = 'material.yaml'
FreqCentral = 2.0
FreqRatio = 100
GravitationalAcceleration = 9.81
numflux = 'rusanov'
numfluxnearfault = 'rusanov'
! the solid that breaks
heldbackground = 1
damagestop = '{args.damage_stop}'
damagesaturation = 'convex'
breakagerate = {args.breakage * args.damage_rate!r}
healingrate = 0.0
betaalpha = 0.05
ab0 = 2.0e9
ab1 = 0.0
ab2 = 5.0e9
ab3 = 0.0
/

&IniCondition
cICType = 'Zero'
/

&DynamicRupture
FL = 103
ModelFileName = 'fault.yaml'
XRef = 0.0                      ! inside of the ring
YRef = 0.0
ZRef = -2500.0
refPointMethod = 0
RS_f0 = 0.6
RS_sr0 = 1.0e-6
RS_b = 0.014
RS_muW = {args.weak_friction}
RS_iniSlipRate1 = 1.0e-16
RS_iniSlipRate2 = 0.0
t_0 = {args.ramp}
thermalPress = 1
tp_iniTemp = 483.15
tp_iniPressure = 0.0
tp_thermalDiffusivity = 1.0e-6
tp_heatCapacity = 2.7e6
tp_undrainedTPResponse = {args.pressurization!r}
OutputPointType = 5
SlipRateOutputType = 1
/

&Elementwise
printtimeinterval_sec = {args.fault_interval}
OutputMask = 1 1 1 1 1 1 1 1 1 1 1 1
vtkorder = {args.output_order}
/

&Pickpoint
pickdt = 0.01
OutputMask = 1 1 1 1 1 1 1 1 1 1 1 1
PPFileName = 'faultreceivers.dat'
outputinterval = 1.0
/

&SourceType
/

&MeshNml
MeshFile = '{args.mesh}'
meshgenerator = 'PUML'
/

&AbsorbingLayer                 ! cells that SeisSol puts in front of the sides and the bottom; the waves decay in them
Thickness = {args.layer}
/

&Discretization
CFL = 0.5
ClusteredLTS = 2
/

&Output
OutputFile = 'output/caldera'
wavefieldoutput = 1
iOutputMask = {args.mask}
TimeInterval = {args.interval}
wavefieldvtkorder = {args.volume_order or args.output_order}
SurfaceOutput = 1
SurfaceOutputInterval = {args.surface_interval}
surfacevtkorder = {args.output_order}
ReceiverOutput = 1
RFileName = 'receivers.dat'
pickdt = 0.01
ReceiverOutputInterval = 1.0
EnergyOutput = 1
EnergyTerminalOutput = 1
EnergyOutputInterval = {args.energy_interval}
/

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

    run = parser.add_argument_group("run and outputs")
    run.add_argument("--end", type=float, default=8.0, help="end of the run, s")
    run.add_argument(
        "--interval", type=float, default=0.05, help="between two outputs of the volume, s"
    )
    run.add_argument(
        "--layer",
        type=float,
        default=0.0,
        help="thickness of the layer in front of the absorbing boundaries, m; there is none by"
        " default, and 3000 is a good choice",
    )
    run.add_argument("--fault-interval", type=float, default=0.05)
    run.add_argument("--surface-interval", type=float, default=0.05)
    run.add_argument("--energy-interval", type=float, default=0.05)
    run.add_argument("--output-order", type=int, default=2)
    run.add_argument(
        "--volume-order",
        type=int,
        default=0,
        help="of the volume output; that of the others if zero",
    )
    run.add_argument(
        "--mask",
        default="0 0 0 1 0 0 0 0 1 1 0 0 0",
        help="of the volume output, by position in every material: here the vertical velocity (4th"
        " in the fluids, 9th in the solids) and the damage (10th)",
    )

    parts = parser.add_argument_group("what computes where (names of configurations)")
    parts.add_argument(
        "--groups",
        type=lambda t: [int(g) for g in t.split(",")],
        default=[1, 2, 3, 4, 5, 6],
        help="the groups that the mesh has (see model.py)",
    )
    parts.add_argument("--water-config", default="acoustic-o6-f32")
    parts.add_argument("--magma-config", default="viscoacoustic-m3-o4-f32")
    parts.add_argument("--damage-config", default="damage-o4-f64")
    parts.add_argument("--edifice-config", default="viscoelastic-m3-o5-f32")
    parts.add_argument("--crust-config", default="", help="by default --crust, order 6, single")
    parts.add_argument("--vents-config", default="poroelastic-o4-f64")

    rock = parser.add_argument_group("rock and magma")
    rock.add_argument("--crust", choices=("anisotropic", "elastic"), default="anisotropic")
    rock.add_argument("--anisotropy", type=float, default=0.08, help="of the crust")
    rock.add_argument(
        "--perturbation",
        type=float,
        default=0.05,
        help="standard deviation of the speeds of the rock",
    )
    rock.add_argument("--magma-speed", type=float, default=1200.0, help="m/s")

    stress = parser.add_argument_group("stress before the eruption")
    stress.add_argument(
        "--gradient",
        type=float,
        default=13500.0,
        help="growth of the effective pressure with the depth, Pa/m",
    )
    stress.add_argument(
        "--cohesive-pressure",
        type=float,
        default=1.5e6,
        help="effective pressure at the sea floor, Pa",
    )
    stress.add_argument(
        "--ratio",
        type=float,
        default=0.42,
        help="shear stress of the ring over the effective pressure",
    )
    stress.add_argument(
        "--ratio-change",
        type=float,
        default=0.03,
        help="how much more it is where the rupture starts than on average",
    )
    stress.add_argument(
        "--shear-width",
        type=float,
        default=700.0,
        help="of the shear around the ring (round space), m",
    )
    stress.add_argument(
        "--roof-fade",
        type=float,
        default=400.0,
        help="height above the roof of the chamber from which the effective pressure falls, m",
    )
    stress.add_argument(
        "--roof-share",
        type=float,
        default=0.3,
        help="what is left of the effective pressure at the roof",
    )

    rupture = parser.add_argument_group("rupture")
    rupture.add_argument(
        "--overstress",
        type=float,
        default=0.45,
        help="of the patch where the rupture starts, over the pressure",
    )
    rupture.add_argument("--patch", type=float, default=450.0, help="radius of the patch, m")
    rupture.add_argument(
        "--ramp", type=float, default=0.4, help="over which the overstress grows, s"
    )
    rupture.add_argument(
        "--shallow",
        type=float,
        default=200.0,
        help="depth below the sea floor down to which the fault strengthens with the slip rate, m",
    )
    rupture.add_argument("--slip-distance", type=float, default=0.02, help="of the state, m")
    rupture.add_argument(
        "--weak-friction", type=float, default=0.2, help="coefficient at high slip rates"
    )
    rupture.add_argument(
        "--hydraulic", type=float, default=4.0e-4, help="hydraulic diffusivity, m2/s"
    )
    rupture.add_argument(
        "--pressurization", type=float, default=1.0e5, help="undrained response, Pa/K"
    )

    damage = parser.add_argument_group("damage around the fault")
    damage.add_argument(
        "--onset", type=float, default=1.15, help="strain invariant ratio at which damage starts"
    )
    damage.add_argument(
        "--gamma",
        type=float,
        default=0.4,
        help="the modulus of the damage over the one of Lyakhovsky et al. (1997)",
    )
    damage.add_argument("--damage-rate", type=float, default=6.0e-3, help="1/(Pa s)")
    damage.add_argument(
        "--breakage",
        type=float,
        default=10.0,
        help="rate of the breakage over the one of the damage",
    )
    damage.add_argument(
        "--damage-fade",
        type=float,
        default=500.0,
        help="height above the roof of the chamber up to which the rock is too hot to break as"
        " quickly, m",
    )
    damage.add_argument(
        "--damage-depth",
        type=float,
        default=500.0,
        help="depth below the sea floor from which on the rate of the damage is the whole one, m",
    )
    damage.add_argument(
        "--damage-top",
        type=float,
        default=0.2,
        help="what the rate is at the sea floor, over the whole one",
    )
    damage.add_argument(
        "--damage-width",
        type=float,
        default=250.0,
        help="how far from the ring the rate of the damage falls to 1/e, m",
    )
    damage.add_argument(
        "--damage-stop",
        choices=("cell", "limiter", "point"),
        default="point",
        help="what stops growing where the damage is complete",
    )

    args = parser.parse_args()
    args.crust_config = args.crust_config or f"{args.crust}-o6-f32"
    if m.EDIFICE not in args.groups:
        parser.error("the edifice is the configuration of the run")
    return args


def main():
    args = arguments()
    args.dir.mkdir(parents=True, exist_ok=True)
    (args.dir / "material.yaml").write_text(material(args))
    (args.dir / "fault.yaml").write_text(fault(args))
    (args.dir / "parameters.par").write_text(parameters(args))

    # ocean bottom instruments in the caldera, on its rim and on the flanks, a hydrophone above it, one in the magma
    stations = [
        (0, 0),
        (900, 1200),
        (-900, -1300),
        (1750, 0),
        (-1750, 200),
        (0, 2650),
        (0, -2650),
        (3500, 3500),
        (-3800, -1500),
        (0, 6000),
    ]
    lines = []
    for x, y in stations:
        floor = m.FLOOR + float(m.relief(x, y))
        lines.append((x, y, floor - 5.0))
        lines.append((x, y, floor + 5.0))
    lines += [(0, 0, -10.0), (0, 0, -800.0), (5000, 0, -800.0)]
    lines.append(tuple(m.to_space(np.array([300.0, 300.0, m.CHAMBER_CENTER]))))
    (args.dir / "receivers.dat").write_text("".join("%.3f %.3f %.3f\n" % tuple(p) for p in lines))
    points = []
    for angle in np.radians(-60.0 + 45.0 * np.arange(8)):
        for z in (-2050.0, -2500.0, -2900.0):
            r = float(m.ring_radius(z))
            points.append(
                m.to_space(
                    np.array([r * np.cos(angle) * m.SCALE_X, r * np.sin(angle) * m.SCALE_Y, z])
                )
            )
    (args.dir / "faultreceivers.dat").write_text(
        "".join("%.3f %.3f %.3f\n" % tuple(p) for p in points)
    )


if __name__ == "__main__":
    main()
