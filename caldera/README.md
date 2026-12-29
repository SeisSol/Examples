# A caldera under the sea

The block of rock inside of a ring fault drops into an emptied magma chamber, below 1.5 km of sea water. This example shows
what one run of SeisSol can put together: six materials with their own orders and precisions, curved cells, materials that
vary inside of the cells, a dynamic rupture with thermal pressurization, and rock that breaks around the fault.

Shape and size follow Axial Seamount in the Pacific. The numbers are plausible, but not fitted: this is no reconstruction
of one of its eruptions.

![The materials and the cells](pictures/model.png)

| Part | Group | Material | Order, precision |
|---|---|---|---|
| sea water, with gravity at its surface | 1 | acoustic | 6, single |
| magma chamber (melt with gas) | 2 | viscoacoustic, 3 mechanisms | 4, single |
| rock within 450 m of the ring fault | 3 | damage model | 4, double |
| edifice (lava and dikes) | 4 | viscoelastic, 3 mechanisms | 5, single |
| crust (sheeted dikes along the rift) | 5 | anisotropic | 6, single |
| hydrothermal field below the caldera | 6 | poroelastic | 4, double |
| ring fault | | rate and state friction with fast velocity weakening, thermal pressurization | |

The speeds in the rock grow with the depth, and random perturbations of 5 % come on top. The cells at the sea floor, at the
ring fault and at the magma chamber are curved (second order). The time steps are local.

## What you need

- SeisSol from the branch `davschneller/visco-update2`, until its materials are in `master`, with easi and Lua. It has to be
  built with all of these configurations, and with their companions for varying materials and curved cells:

  ```
  cmake .. -DMATERIAL_NODAL=ON -DCURVILINEAR=ON \
    "-DCONFIGS=viscoelastic-m3-o5-f32;acoustic-o6-f32;viscoacoustic-m3-o4-f32;damage-o4-f64;anisotropic-o6-f32;poroelastic-o4-f64"
  ```

- Python with `numpy`, `gmsh` and `h5py` for the mesh and the input files; `scipy`, `matplotlib` and `vtk` for the pictures;
  `ffmpeg` for the movie. `check.py` needs `PyYAML` and the program `lua`.

## Running it

```
python3 mesh.py              # mesh.puml.h5: 252 000 cells, 100 m at the fault
python3 inputs.py            # parameters.par, material.yaml, fault.yaml and the receivers
python3 check.py             # optional: speeds, stresses, and how far the rock is from damage
mkdir -p output
mpirun -n 4 ./seissol parameters.par
```

The run covers 8 s and took 1¼ hours on 64 cores (AMD EPYC 7702). It writes 17 GB, for the movie; with
`inputs.py --interval 0.5`, it is a tenth of that.

For a first try, `mesh.py --coarse` makes 68 000 cells with 200 m at the fault. With `inputs.py --end 4 --interval 0.5`, that
takes 10 minutes on 32 cores.

The sides and the bottom of the box send a part of the waves back. `inputs.py --layer 3000` puts a layer of 3 km in front of
them, in which the waves decay; SeisSol makes its cells itself. In the coarse run, half of the receivers then differ by less
than 5 % from what they record in a much larger box, instead of 18 %. That takes 40 % more cells, but only 6 % more time on a
GPU, as they are large.

`mesh.py --help` and `inputs.py --help` list what can be changed.

## The pictures

The waves around the ring fault, with a quarter of the model and the water taken away:

![The waves](pictures/waves.jpg)

The ring fault, rolled out:

![The rupture](pictures/rupture.jpg)

The damage of the rock next to it:

![The damage](pictures/damage.jpg)

ParaView reads the VTKHDF outputs of the run. The scripts here make the pictures from them. First, `pick.py` takes out what
they need; it can do so while the run still goes on. Start them where `parameters.par` is.

```
python3 pick.py output/caldera-fault.vtkhdf fault.vtkhdf SR,Sl,RT,P_f
python3 pick.py output/caldera-surface.vtkhdf surface.vtkhdf v3,u3
python3 pick.py output/caldera-volume.vtkhdf walls.vtkhdf v3,alpha --walls        # the cells that the scene cuts
python3 pick.py output/caldera-volume.vtkhdf damage.vtkhdf alpha --steps ::20     # every second

python3 fig_model.py damage.vtkhdf fault.vtkhdf model.png                         # the materials and the cells
python3 fig_waves.py walls.vtkhdf fault.vtkhdf surface.vtkhdf waves.png 1 2 3 4   # the waves around the ring
python3 fig_rupture.py fault.vtkhdf rupture.png 1 2 3 4                           # the ring fault, rolled out
python3 fig_damage.py damage.vtkhdf fault.vtkhdf damage.png 2 4 8                 # the damage next to it
python3 movie.py walls.vtkhdf fault.vtkhdf surface.vtkhdf movie.mp4 0 8 0.05 --both --energy output/caldera-energy.csv
```

## Choices that matter

- **Start of the rupture.** The shear stress is 0.42 times the effective pressure. At the southeastern side of the ring, it
  is 3 % of the pressure higher, and a round patch there gets additional shear stress within 0.4 s.
- **Sea floor.** In the upper 200 m, the fault gets stronger with the slip rate, so the rupture ends there on its own.
- **Damage.** The rock starts with the strain of the stress before the eruption (`heldbackground`), which is just below what
  makes damage grow. The modulus of the damage is 0.4 times the one of Lyakhovsky et al. (1997). With the whole one, the
  solid loses its convexity in some directions at a damage of 0.5 already, and the run ends with NaN when the strain next
  to the fault turns.
- **How fast the damage grows** is a choice as well (`--damage-rate`). With 6e-3 1/(Pa s), rock that is loaded well beyond the
  onset breaks within some tenths of a second. That is a hundred times the largest rate that Niu et al. (2025) use for
  earthquakes, at stresses several times as large; with their rates, hardly any damage would show here within 8 s.
- **Where the damage stops.** `damagestop = 'point'` lets every node of a cell stop on its own when its damage is complete.
  By default, the whole cell stops with its first node. The damage then stays below one where the rock is destroyed, jumps
  from cell to cell, and its level depends on the size of the cells.
- **What SeisSol does not support** decided some of the geometry: a fault needs rock on both of its sides, so the ring
  ends at the sea floor and at the roof of the chamber.
