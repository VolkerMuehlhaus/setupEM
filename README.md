# Python GUI for gds2palace 

![Intro](./doc/png/setupEM_banner.png)

## What's New

- **Update with one click**: Help > Version information shows the newest versions and installs them
- **Stackups for sky130A and gf180mcuD**
- **Stackup format 4.0 in the Stackup Editor**: layers for thermal models only, temperature coefficients, the kinds of simulation a stackup is for
- **Temperatures in °C** in setupThermal and the field viewer, kelvin as a preference
- **Stackups for IHP's default chip height of 300 µm**, other heights with a stackup override
- **Assemblies of dies**: interposer and dies from [chiplet_xml_composer](https://github.com/volkermuehlhaus-claude/chiplet_xml_composer), split at the bumps, simulated and joined
- **setupThermal: coarse device models**: a whole chip meshed coarsely, with the temperature of each transistor
- **Feed lines at port walls**: line impedance, effective permittivity and loss in the Result Viewer
- **Check Solver Installation**: solves a small test model and says whether Palace or Elmer is ready
- **Stackup Editor**: overlapping materials (Priority), thermal conductivity lateral and vertical, limits for stackup variables, datatype per layer
- **setupThermal**: powers and temperature per device from the KLayout plug-in's thermal export, heat flux and heat flow per boundary
- **Port walls**: calibrated ports at the layout edge, de-embedded results
- **Split regions** from the [KLayout plug-in](https://github.com/VolkerMuehlhaus/klayout_em_export): pieces simulated and joined
- **Edit \*.py model in place**, also with parameter sweeps
- **Conductor model** with skin layers, **boundary conditions per side**
- Layout Preview, Results viewer, Model Fit, 3D field viewer, GDSII simplification

See [CHANGES.md](doc/CHANGES.md) for details.

## Video Tutorial

https://www.youtube.com/playlist?list=PLQ6NbZzeLAVU

## SetupEM

[gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2) enables an **RFIC FEM simulation** workflow where GDSII layout files are simulated using the [Palace FEM solver by AWS](https://awslabs.github.io/palace/stable/). setupEM provides a Python-based **graphical user interface** to configure and run gds2palace, instead of creating the simulation model code manually, and also starts the simulation in Palace.

The setupEM package also includes **setupThermal**, the equivalent of setupEM for thermal models, solved with [Elmer FEM](https://www.elmerfem.org/blog/).

setupEM is one of several tools for EM simulation of IHP SG13G2 layouts. For an overview, see [Which tool for what](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/toolchain_overview.md).

## Installation

### What the simulation workflow needs

Two things: **setupEM**, where you set up the model and look at the results, and the **Palace** solver, which does the simulation. The installation script below installs both in one go.

```mermaid
flowchart LR
    A["Your layout<br/>(GDSII + stackup)"] --> B["setupEM<br/>set up the model"]
    B --> C["Palace<br/>simulates"]
    C --> D["Results<br/>S-parameters, fields"]
```

`pip install setupEM` alone gives you setupEM without Palace: you can set up models, but not simulate them. For thermal models in setupThermal you need Elmer FEM instead of Palace, see [below](#elmer-fem-for-setupthermal). [ParaView](https://www.paraview.org/) is optional; setupEM has its own [3D Field Viewer](doc/setupEM_userguide.md#3d-field-viewer).

### Installation script for entire flow including Palace solver (recommended)

One script installs setupEM, gds2palace, Palace, `run_palace` and `combine_snp` in one step. You only download the script, no clone of a repository:

- **Linux:** [Installing on Linux](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/tree/main/scripts/install_linux). Palace comes as a container image when you have sudo, and as the pip package palace-solver when you don't.
- **Windows:** [Installing on Windows + WSL](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/tree/main/scripts/install_windows). setupEM runs on Windows, Palace in WSL.

Then open a new terminal and type `setupEM`.

### Already installed setupEM with pip?

Then you might not have the Palace solver yet? There are two ways to add it:

- Run the installation script for the venv where you installed setupEM. Activate that venv first: then `$VIRTUAL_ENV` (Linux) or `%VIRTUAL_ENV%` (Windows) is its folder, and you can copy the lines below as they are, except the first one.

  On Linux:

  ```bash
  source ~/my_venv/bin/activate      # your venv; activate.csh in tcsh or csh
  curl -fsSLO https://raw.githubusercontent.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/main/scripts/install_linux/install_gds2palace.sh
  bash install_gds2palace.sh --venv-dir "$VIRTUAL_ENV"
  ```

  On Windows, in a Command Prompt (cmd):

  ```
  C:\Users\me\my_venv\Scripts\activate.bat
  curl -fsSLO https://raw.githubusercontent.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/main/scripts/install_windows/install_gds2palace.bat
  install_gds2palace.bat --venv-dir "%VIRTUAL_ENV%"
  ```

  The script keeps your venv, updates setupEM in it if needed, and adds Palace with `run_palace` and `combine_snp` (on Windows inside WSL). Without `--venv-dir`, it would make a second venv, `~/venv/palace`, with its own setupEM.
- On Linux: **Simulator > Check Solver Installation...** in setupEM. When it finds no Palace, a button installs the pip package palace-solver into setupEM's venv, without sudo.

### By hand

setupEM is a Python program with the Qt library and works on Linux, Windows and macOS. In a Python venv (Python 3.9 or newer):

```
pip install setupEM
```

This installs gds2palace too. Palace itself runs on Linux; on Windows it runs in WSL, on macOS it can be built with spack. Ways to install it:

- as an Apptainer container: [Installing Palace using Apptainer](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/building-palace-apptainer.md)
- as the pip package [palace-solver](https://github.com/benvial/palace-solver), on Linux without sudo: `python -m gds2palace.scripts.install_palace --install` in setupEM's venv
- from source with spack: [Installing Palace using spack](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/building-palace-spack.md)
- any way described in the [Palace documentation](https://awslabs.github.io/palace/stable/)

setupEM starts Palace through the script **run_palace**, which must be on your `PATH`. It points to your Palace installation, and can also copy the model to another machine and run it there. The installation scripts and `install_palace` write it for you; otherwise start from the templates in the [gds2palace scripts folder](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/tree/main/scripts). More in "Installing AWS Palace" in the [gds2palace user's guide](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/userguide_md_format/gds2palace_workflow_userguide.md).

### Elmer FEM for setupThermal

No script installs Elmer: download it from [elmerfem.org](https://www.elmerfem.org/). gds2palace finds it through the environment variable `ELMER_HOME` on Windows, and through `ElmerGrid` and `ElmerSolver` on the `PATH` on Linux and macOS. Elmer EM models need an Elmer build with the direct solver MUMPS. The public Windows download has none, so run Elmer EM models on Linux or in WSL; thermal models also work on Windows. For Elmer runs on several processes, you also need MPI: OpenMPI or MPICH on Linux and macOS, [Microsoft MPI](https://learn.microsoft.com/en-us/message-passing-interface/microsoft-mpi) on Windows (setupEM shows a download link if it is missing). Details: "Installing Elmer FEM" in the [gds2palace user's guide](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/userguide_md_format/gds2palace_workflow_userguide.md#installing-elmer-fem).

### Checking the installation

**Simulator > Check Solver Installation...** in setupEM checks the solver selected in the Simulator menu, Palace or Elmer: it solves a small test model the way Start Simulation does, on Windows in WSL for Palace, and compares the result with stored values. It ends with "Palace is ready" or "Elmer is ready", or says what failed. In setupThermal, the entry is **Tools > Check Elmer Installation...**. On the command line: `python -m gds2palace.scripts.check_palace` and `python -m gds2palace.scripts.check_elmer`.

### Updating

In setupEM or setupThermal, **Help > Version information** shows the installed and the newest versions. If there is a newer one, **Update and restart** installs it and opens your model again, see [Help menu and update](doc/setupEM_userguide.md#help-menu-and-update) in the User's Guide.

Versions up to 0.28.0 don't have this button. There, close setupEM and run the installation script again: it keeps what is installed and updates it. Or use pip:

```
pip install --upgrade setupEM gds2palace gds_prepare_for_EM
```

### Missing libraries on installation

If setupEM doesn't start on Linux, with this message:

```
qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin. qt.qpa.plugin: Could not load the Qt platform plugin "xcb" in "" even though it was found.
```

system libraries for the Qt window are missing. `python -m gds2palace.scripts.check_system_libs` lists the missing ones, with the install command for Debian/Ubuntu or RHEL; an administrator runs it. On Debian or Ubuntu:

```
sudo apt update
sudo apt install libxcb-cursor0 libxcb-xinerama0 libxcb-xkb1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-render0 libxcb-shape0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxcb-xinput0 libxcb-xv0 libxcb-util1 libxkbcommon-x11-0
```

If activating the venv fails with `Bad : modifier in $`, your shell is tcsh or csh (common on RHEL servers): use `source <venv>/bin/activate.csh` instead of `activate`.

---

# Using setupEM

Type `setupEM` in a terminal to start it. Its tabs lead you through the model: input files (GDSII layout and XML stackup), frequencies, ports, mesh and boundaries. On the **Create Model** tab you create the model and start the simulation; the results open in the built-in result viewer, model fit and 3D field viewer. The **Code** tab always shows the Python model script that setupEM writes for gds2palace.

`setupThermal` does the same for thermal models, with heat sources and constant-temperature boundaries instead of ports, solved with Elmer. The **Stackup Editor** (Tools menu) edits the XML stackup files.

All of this is described in the **[setupEM User's Guide](doc/setupEM_userguide.md)**, also the KLayout integration and a desktop shortcut on Windows. To see it in action, watch the [video tutorial](#video-tutorial).

# How to cite

If you use setupEM in a publication, please cite it. The **Cite this repository** button on the GitHub repository page gives APA and BibTeX entries, generated from [CITATION.cff](./CITATION.cff).

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23766714.svg)](https://doi.org/10.5281/zenodo.23766714)

Each release of setupEM is archived on Zenodo with its own DOI. The DOI above, 10.5281/zenodo.23766714, always resolves to the latest version; the record lists the DOIs of all versions, so you can cite the version you used.

Please also cite [gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2), which builds the model, and the [Palace](https://github.com/awslabs/palace) solver that computed your results.

# License

This project is licensed under the GNU General Public License v3.0 or later (GPL-3.0-or-later) - see [LICENSE](./LICENSE) for the full text.
