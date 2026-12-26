# An ice quake on Enceladus

One of the four "tiger stripes" at the south pole of Saturn's moon Enceladus slips by a quarter of a meter, and its waves
run through the ice and the ocean below it, around the whole moon and back. This example shows what one run of SeisSol can
put together: solids, an ocean between them, and a porous sea floor, in four configurations with their own orders and
precisions, curved cells all around the moon, materials that vary inside of the cells, a dynamic rupture on curved faults
with thermal pressurization, and ice that breaks next to them.

The shape and the materials follow what is known from Cassini. The quake does not: at a magnitude of 5.9, it is some
ten thousand times as large as what the tides are thought to do there today.

![The moon and its materials](pictures/model.jpg)

| Part | Group | Material | Order, precision |
|---|---|---|---|
| ocean, 39 km deep on average | 1 | acoustic | 6, single |
| ice, 21 km thick on average | 2 | viscoelastic, 3 mechanisms | 5, single |
| ice within 2 km of the stripes | 3 | damage model | 4, double |
| rocky core | 4 | viscoelastic, 3 mechanisms | 5, single |
| porous top of the core below the stripes | 5 | poroelastic | 4, double |
| the four tiger stripes | | rate and state friction with fast velocity weakening, thermal pressurization | |

The ice is 6 km thick at the south pole, 14 km at the north pole and 26 to 28 km at the equator. Its speeds follow from its
temperature, which rises from 90 K at the surface to 272 K at the ocean, and random perturbations come on top. The surface of
the moon, both ends of the ocean and the stripes are curved, and so are the cells there (second order). The time steps are
local.

## What you need

- SeisSol from the branch `davschneller/visco-update2`, until its materials are in `master`, with easi and Lua. It has to be
  built with all of these configurations, and with their companions for varying materials and curved cells:

  ```
  cmake .. -DMATERIAL_NODAL=ON -DCURVILINEAR=ON \
    "-DCONFIGS=viscoelastic-m3-o5-f32;acoustic-o6-f32;damage-o4-f64;poroelastic-o4-f64"
  ```

- Python with `numpy`, `gmsh` and `h5py` for the mesh and the input files; `matplotlib`, `scipy` and `vtk` for the
  pictures; `ffmpeg` for the movie. `check.py` needs `PyYAML` and the program `lua`.

## Running it

```
python3 mesh.py              # mesh.puml.h5: 361 000 cells, 1 km at the stripes
python3 inputs.py            # parameters.par, material.yaml, fault.yaml and the receivers
python3 check.py             # optional: speeds, stresses, and how far the ice is from damage
mkdir -p output
mpirun -n 5 ./seissol parameters.par
```

The run covers ten minutes, in which the fastest waves go around the moon almost one and a half times. It took 6½ hours on 80
cores (AMD EPYC 7702), and it writes 18 GB.

For a first try, `mesh.py --coarse` makes 149 000 cells with 1.6 km at the stripes. With `inputs.py --end 45`, the whole
rupture takes 15 minutes on 32 cores.

`mesh.py --help` and `inputs.py --help` list what can be changed.

## The pictures

The velocity upwards, seen from the south until 120 s, and from the north after that. What lies in front is taken away, so that
the waves in the ice, in the ocean and on the core show, too:

![The waves](pictures/waves.jpg)

The rupture, on the stripes unrolled, and the damage of the ice next to them, right after it and at the end:

![The rupture](pictures/rupture.jpg)

The velocity upwards along a great circle from pole to pole, over time:

![The waves along a great circle](pictures/section.jpg)

The largest velocity of the ground. The straight edges on the left, just south of the equator, are the front of the waves that
come back from the north pole when the run ends:

![The largest velocity of the ground](pictures/map.jpg)

The ice floats, and that shows once the waves have left: where the quake has pressed the ice together, it bulges outwards, and
where it has stretched the ice, the ground sinks, by up to 23 cm and over minutes, as nothing but the water below holds it:

![The ground around the south pole after the quake](pictures/after.jpg)

ParaView reads the VTKHDF outputs of the run. The scripts here make the pictures from them:

```
python3 fig_model.py mesh.puml.h5 model.png          # the materials and the cells
python3 fig_waves.py output waves.png 10 30 60 120x5 240nx5 480nx5   # at these times; n: from the north, x5: stronger colors
python3 fig_rupture.py output rupture.png            # the slip and its rate on the stripes
python3 fig_section.py output section.png            # the waves along a great circle over time
python3 fig_map.py output map.png                    # the largest velocity of the ground
python3 fig_after.py output after.png                # how far the ground rises and sinks after the quake
python3 movie.py output movie.mp4                    # all of the run, with stronger colors from 60 s on
```

## Choices that matter

- **Start of the rupture.** The shear stress is 0.45 times the effective pressure on all stripes, along them. A round patch on
  Baghdad Sulcus gets half the pressure on top of it within 3 s.
- **Friction.** Rate and state friction with fast velocity weakening falls from 0.55 to 0.12, and thermal pressurization
  weakens the stripes further. With the state evolving over 2 cm, the front of the rupture is half a kilometer wide or more,
  which the cells resolve. Over 5 mm, it is too narrow for them, and the waves get noisy.
- **Pressure.** The weight of the ice presses the stripes together, and the water in their cracks, which stands as high as the
  ice floats, pushes them apart. 100 kPa of the tides come on top.
- **Damage.** The ice starts with the strain of the stress before the quake (`heldbackground`), and every node of a cell stops
  on its own when its damage is complete (`damagestop = 'point'`). After the quake, the ice next to Baghdad Sulcus goes on
  breaking, starting from the places that the quake has destroyed: 80 s after the start of the run, the damage is above one
  half in 9 % of the ice within 2 km of the stripe, after 400 s in 15 %, and at the end in 27 %. How fast that goes is a
  choice (`--damage-rate`), as nobody has measured it for this ice. It also depends on the mesh: with `--coarse`, the damage
  is the same within 3 % while the stripe slips, and then grows twice as fast. Single nodes of the cells move there by up to
  43 cm on their own, which cells of a kilometer do not resolve.
- **What the mesh holds.** Away from the stripes, the cells are up to 10 km (ice), 12 km (ocean) and 20 km (core) long. With
  `--coarse`, where they are half as long again, the waves of the first five minutes stay the same within 5 % for periods from
  16 s on, at nine of ten receivers. On the finer mesh, they should therefore be right from about 11 s on.
- **What is left out.** The moon does not turn, and its gravity only acts on the stress before the rupture. It would hold back
  the slow bulging of the ice, by about a tenth of what the ice itself does. The stripes are cracks without any width, and the
  plumes above them are missing.

## Where the numbers come from

- Shape, ice, ocean and core: [Hemingway and Mittal (2019)](https://douglashemingway.com/publications/HemingwayMittal2019.pdf),
  [Čadek et al. (2016)](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1002/2016GL068634),
  [Park et al. (2024)](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2023JE008054).
- Course of the stripes: the jets of [Porco et al. (2014)](https://iopscience.iop.org/article/10.1088/0004-6256/148/3/45)
  (`jets.csv`), from the table in [arXiv:2004.02663](https://arxiv.org/html/2004.02663).
- Stress and friction on them:
  [Smith-Konter and Pappalardo (2008)](https://www.sciencedirect.com/science/article/abs/pii/S0019103508002704),
  [Berne et al. (2024)](https://web.gps.caltech.edu/~simons/publications/pdfs/Berne_etal_2024.pdf); the largest quakes that
  the tides may cause: [Olsen et al. (2021)](https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2021JE006862).
- Speeds of the waves in ice: [Kohnen (1974)](https://www.cambridge.org/core/journals/journal-of-glaciology/article/temperature-dependence-of-seismic-waves-in-ice/0DAA1D118D8BC16DA025F8B300C442EA).
