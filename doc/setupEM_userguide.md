# setupEM and setupThermal User's Guide

Document version: 2027-01-01, setupEM 0.28.1

## Contents
[What's New](#whats-new)  
[About setupEM and setupThermal](#about-setupem-and-setupthermal)  
[Installation](#installation)  
&ensp;[Checking the solver installation](#checking-the-solver-installation)  
[Starting the applications](#starting-the-applications)  
[User interface overview](#user-interface-overview)  
[Input Files tab](#input-files-tab)  
&ensp;[Show Stackup](#show-stackup)  
&ensp;[The stackups that come with setupEM](#the-stackups-that-come-with-setupem)  
&ensp;[File description and overriding stackup Variables](#file-description-and-overriding-stackup-variables)  
[Frequencies tab](#frequencies-tab)  
[Ports tab](#ports-tab)  
[Mesh and Boundaries tab](#mesh-and-boundaries-tab)  
[Create Model tab](#create-model-tab)  
[Code tab](#code-tab)  
[Result Viewer and Model Fit](#result-viewer-and-model-fit)  
[Result Viewer](#result-viewer)  
[Model Fit](#model-fit)  
[3D Field Viewer](#3d-field-viewer)  
[File menu](#file-menu)  
&ensp;[Edit \*.py model in place](#edit-py-model-in-place)  
[Help menu and update](#help-menu-and-update)  
[KLayout integration](#klayout-integration)  
[setupThermal](#setupthermal)  
&ensp;[Starting setupThermal](#starting-setupthermal)  
&ensp;[Differences from setupEM](#differences-from-setupem)  
&ensp;[Thermal Sources + Boundaries tab](#thermal-sources--boundaries-tab)  
&ensp;[Mesh tab](#mesh-tab-setupthermal)  
&ensp;[Heat flow per boundary](#heat-flow-per-boundary-setupthermal)  
&ensp;[Temperature per device](#temperature-per-device-setupthermal)  
[The Stackup Editor](#the-stackup-editor)  
&ensp;[Launching the editor](#launching-the-editor)  
&ensp;[Variables tab](#variables-tab)  
&ensp;[Materials tab](#materials-tab)  
&ensp;[Dielectric Stack tab](#dielectric-stack-tab)  
&ensp;[Layers tab](#layers-tab)  
&ensp;[Derived Layers tab](#derived-layers-tab)  
&ensp;[Thermal Tables tab](#thermal-tables-tab)  
&ensp;[File Description tab](#file-description-tab)  
&ensp;[XML Preview tab](#xml-preview-tab)  
&ensp;[Converting between position formats](#converting-between-position-formats)  
&ensp;[Undo and Recent Files](#undo-and-recent-files)  
[See also](#see-also)  

## What's New

This chapter gives a brief overview of the major features of the last months. For the complete, dated change log, see [`CHANGES.md`](CHANGES.md).

- **Update with one click**: Help > Version information shows the newest versions and installs them — see "[Help menu and update](#help-menu-and-update)".
- **Stackups for sky130A and gf180mcuD** — see "[The stackups that come with setupEM](#the-stackups-that-come-with-setupem)".
- **Stackup format 4.0 in the Stackup Editor**: layers for thermal models only, temperature coefficients, the kinds of simulation a stackup is for, thermal tables in °C — see chapter "[The Stackup Editor](#the-stackup-editor)".
- **Temperatures in °C** in setupThermal and the field viewer, kelvin as a preference (File > Preferences > Units); settings and result files stay in kelvin — see chapter "[setupThermal](#setupthermal)".
- **Stackups for IHP's default chip height of 300 µm**: one file per technology and passivation, other heights with a stackup override — see "[The stackups that come with setupEM](#the-stackups-that-come-with-setupem)".
- **Assemblies of dies**: chiplet_xml_composer's **Split at the bumps** writes the interposer and each die as pieces of one set, which setupEM runs and joins like a split region — see "[A split region (pieces)](#a-split-region-pieces)" and the composer's [Split the EM model at the bumps](https://github.com/volkermuehlhaus-claude/chiplet_xml_composer/blob/master/doc/GUI.md#split-the-em-model-at-the-bumps).
- **setupThermal: coarse device models**: a whole chip meshed coarsely, with the temperature of each transistor from a correction — see "[Mesh tab (setupThermal)](#mesh-tab-setupthermal)".
- **Feed lines at port walls**: the Result Viewer plots line impedance, effective permittivity and loss of the feed line at each port wall — see "[Feed lines at port walls](#feed-lines-at-port-walls)".
- **Check Solver Installation**: solves a small test model and says whether Palace or Elmer is ready, or what failed — see "[Checking the solver installation](#checking-the-solver-installation)".
- **Stackup Editor**: overlapping materials (Priority), thermal conductivity lateral and vertical, limits for stackup variables, datatype per layer — see chapter "[The Stackup Editor](#the-stackup-editor)".
- **setupThermal with the KLayout plug-in's thermal export**: powers by instance name, temperature per device, heat flux and heat flow per boundary — see "[Temperature per device](#temperature-per-device-setupthermal)" and "[Heat flow per boundary](#heat-flow-per-boundary-setupthermal)".
- **Port walls**: a box side can be a **Port wall**, and the ports on it are calibrated with standards instead of the estimated port inductance — see "[Port walls](#port-walls-calibrated-ports-at-the-layout-edge)".
- **Split regions**: a large region from the KLayout plug-in, simulated in pieces and joined — see "[A split region (pieces)](#a-split-region-pieces)".
- **Edit \*.py model in place**: edit any gds2palace model script in the GUI, also with parameter sweeps — see "[Edit \*.py model in place](#edit-py-model-in-place)".
- **Conductor model (Palace only)**: **Surface impedance**, **Hybrid (by trace width, experimental)**, **Solve inside (volume mesh)** or **Solve inside + skin layers**, for accurate Q and conductor loss — see "[Mesh and Boundaries tab](#mesh-and-boundaries-tab)".
- **A built-in 3D field viewer** with clip plane and arrows — see chapter "[3D Field Viewer](#3d-field-viewer)".
- **setupThermal** and the **Stackup Editor** for thermal models with Elmer, and stackup files without hand-editing XML — see chapters "[setupThermal](#setupthermal)" and "[The Stackup Editor](#the-stackup-editor)".

## About setupEM and setupThermal

[gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2) enables an **RFIC FEM simulation** workflow where GDSII layout files are simulated using the [Palace FEM solver by AWS](https://awslabs.github.io/palace/stable/) or, as an alternative, [Elmer FEM](https://www.elmerfem.org/). **setupEM** provides a Python-based graphical user interface to configure and run this workflow, instead of writing the simulation model script by hand — and it can also start the simulation once the model is built.

**setupThermal** is the same kind of guided, tabbed interface as setupEM, but for building **steady-state thermal simulation** models with Elmer instead of S-parameter models. Both apps are installed together and share the same gds2palace workflow underneath, so a stackup XML file, once created, works with either if it has both electric and thermal materials parameters fully defined.

Installing setupEM/setupThermal installs the gds2palace workflow automatically. It does **not** install the actual solvers (AWS Palace, Elmer FEM) - those are separate installs, see [Installation](#installation).

For the underlying workflow concepts (settings dictionary, port semantics, mesh strategy, adaptive frequency sweep, XML stackup format) in more depth than this GUI-focused guide covers, see the [gds2palace workflow user's guide](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/userguide_md_format/gds2palace_workflow_userguide.md) - setupEM/setupThermal generate exactly the kind of Python model script that guide documents by hand.

## Installation

How to install setupEM and the solvers is described in the **[Installation](../README.md#installation)** chapter of the README: the installation script that installs setupEM, gds2palace and the AWS Palace solver in one step (recommended), adding Palace to a setupEM installed with pip, installing by hand, Elmer FEM for setupThermal, and missing libraries on Linux.

### Checking the solver installation

**Simulator > Check Solver Installation...** tests the solver selected in the Simulator menu, the way **Start Simulation** uses it, and compares the result with stored values. It ends with "Palace is ready" or "Elmer is ready", or says what failed.

- **Palace:** it solves a small test model with `run_palace` and `combine_snp`, in WSL on Windows. If it finds no Palace on Linux, a button installs Palace without sudo, from the pip package palace-solver, into setupEM's Python environment. On Windows, it points to the Windows installer, which installs Palace in WSL.
- **Elmer FEM:** it solves a small thermal model and a small EM model. Elmer EM models need an Elmer build with the direct solver MUMPS; the check says so if yours has none. If no Elmer is found, it says how to install it.

In setupThermal, the entry is **Tools > Check Elmer Installation...**, and it solves only the thermal model.

## Starting the applications

With the venv activated, simply type `setupEM` to start the S-parameter GUI:

<img src="./png/start.png" alt="start" width="700">

Type `setupThermal` to start the thermal GUI instead - see chapter "[setupThermal](#setupthermal)".

## User interface overview

Both apps organize the workflow into tabs, guiding you through model setup and simulation. Behind the scenes, the GUI builds a Python model script for gds2palace, viewable and (auto-refreshing) editable on the **Code** tab.

Colors in the user interface: **yellow** input fields always require your attention; **white** fields can usually be left at their default values. To keep these colors readable, setupEM and setupThermal always use a light look, also when your system uses a dark theme.

setupEM can build models for **either** solver: the **Simulator** menu (**Simulator > Palace FEM** / **Elmer FEM**) switches between them, changing the window title and showing/hiding solver-specific settings on the Mesh and Boundaries tab (adaptive mesh refinement settings for Palace; solver/MPI settings for Elmer). setupThermal always targets Elmer's thermal solver and has no Simulator menu.

## Input Files tab

On this tab, you configure the two input files every model needs:

- **GDSII layout file** - the geometry.
- **XML stackup file** - materials, dielectric stack, drawn (and derived) metal/via layers.

Both fields support drag & drop or the **Browse...** button.

Some layout pre-processing is defined here too: **Merge via arrays with spacing** merges nearby vias on `Type="via"` layers into one larger via box (speeds up meshing; default 2 µm, set your own default in **Preferences**, 0 = off). Merging fills the gaps between the vias with via material, so the merged box conducts better than the real via array; with **Correction for via array cross section** enabled (the default), the conductivity of each merged via box (heat conductivity in setupThermal) is multiplied by its fill factor (original via area / merged box area). Layouts with **polygons with holes/cutouts** need no preprocessing: gds2palace handles them natively.

**Show layout** (also **Tools > Layout Preview...**) opens a 2D view of the GDSII layers colored by the stackup, with ports and other markers. The mouse wheel zooms and dragging pans; the cursor position (X/Y in um, GDS orientation) is shown in the bottom bar. Press **M** to measure a distance: click the start point, click the end point, and the distance with its dx and dy components is shown on the line and in the bottom bar. A further click starts a new measurement; **M** or **Esc** leaves measure mode. **Ctrl+C** copies the view as an image.

<img src="./png/inputfiles1.png" alt="input files" width="700">


### Show Stackup

The **Show stackup** button visualizes the chosen stackup and its material properties. Dielectric materials are color coded to show permittivity at a glance; metal layers show sheet resistance, thickness, and spacing to neighboring layers. Click any shape for its name, material, and z-position/thickness in a flyout.

<img src="./png/showstackup1.png" alt="stackup" width="750">

<img src="./png/showstackup3.png" alt="stackup" width="750">

Note that stackup XML files for Palace/Elmer FEM simulation differ in some details (e.g. MIM modeling) from the XML used for the openEMS flow - each is optimized for its own solver. Using an openEMS stackup here can cause meshing errors; using this FEM stackup for openEMS can slow simulation down. A stackup can name the simulators it is made for (`Simulators` in stackup format 4.0); if it doesn't name the one you chose, a note under the stackup file says so. The sky130A and gf180mcuD stackups that come with setupEM are made for both solvers.

### The stackups that come with setupEM

**Browse...** starts in the folder with the stackups that come with setupEM:

| File | Technology |
|---|---|
| `SG13G2_FEM_300um.xml` | SG13G2, planar passivation |
| `SG13G2_FEM_300um_passi3D.xml` | SG13G2, conformal passivation around TopMetal2 |
| `SG13CMOS5L_300um.xml` | SG13CMOS5L |
| `IntM4TM2_FEM_300um.xml` | IntM4TM2 interposer |
| `sky130A.xml` | SkyWater sky130A, LI to Metal5, planar passivation |
| `sky130A_passi3D.xml` | SkyWater sky130A, conformal passivation around Metal5 |
| `gf180mcuD.xml` | GlobalFoundries gf180mcuD (11 kÅ top metal), Metal1 to Metal5, planar passivation |

The IHP stackups are for a total chip height of 300 µm, IHP's default. **For another height**, e.g. chips ordered at 200 µm, use the same file and enter 200 as override value of `total_thickness` (next section). The layers above the substrate stay the same, only the substrate thickness changes.

The stackups for the open PDKs sky130A and gf180mcuD are for openEMS and for Palace or Elmer as EM solver, not for thermal models. The two planar ones are also marked for planar MoM solvers of other tools; setupEM makes no MoM models. Their `total_thickness` of 200 µm (also incl. the layers above the silicon) and the substrate resistivity of 10 Ω·cm are assumptions: set the values of your chips. The files have the native GDSII layers and datatypes of the PDKs. [Stackups for sky130A and gf180mcuD](stackups_sky130A_gf180mcuD.md) has the source of every value and the limits.

These stackups have no MIM capacitors. **Remove MIM capacitors from a sky130A or gf180mcuD layout, or at least the vias on their top plate**: in the model, these vias would short the metals below and above the capacitor, without a warning.

The subfolder `previous` has the stackups of earlier setupEM versions. Saved projects that use one of them keep working; don't use them for new models.

### File description and overriding stackup Variables

If the chosen XML file has a `<!-- File description: ... -->` comment, it's shown as italic text right below the file path - a quick way to see what a stackup file is for without opening it. It ends with the date of the file's last save in the Stackup Editor ("Last changed: YYYY-MM-DD").

If the file also declares `<Variable>`s with plain (non-computed) values - e.g. `total_thickness`, `air_thickness` - an editable **Override stackup Variables** grid appears right below the description, listing each Variable's name, its value as declared in the XML, and an editable Override value column. Change a value there to override it for this model, without hand-editing the XML file. Variables computed from other variables (`="=expression"` values, e.g. a `bulk_thickness` derived from `total_thickness`) are not listed, since they're meant to follow whatever they're computed from, not be pinned directly. If a Variable declares allowed values, the **Allowed values** column shows them, e.g. `25 .. 750, step 5`, and a list of values becomes a dropdown; its description appears as tooltip. An override outside the allowed values is reported right away, with the error message of the stackup reader.

Overridden values flow into the generated model script as a `variable_overrides` dict passed to `stackup_reader.read_substrate()` - see the [XML stackup format doc](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md) for the underlying `<Variables>` mechanism. The grid (and the description above it) stays hidden entirely for a file that doesn't declare any Variables.

## Frequencies tab

Configure the frequency range for simulation. Palace uses an **adaptive frequency sweep** by default, so a dense output sweep is built from a limited number of actual EM simulations; more frequency points still generally means more simulation time.

For **specific fixed frequencies**, use the "fpoint" field. To additionally **store the resulting fields to disk for Paraview visualization** at specific frequencies, use "fdump" instead. Both lists combine with the fstart/fstop/fstep sweep before simulation.

<img src="./png/frequencies1.png" alt="frequencies" width="750">

FEM simulation can't run at 0 Hz DC. If you set start frequency to 0, gds2palace handles this behind the scenes: two low frequency points are simulated instead, normally 10 MHz and 20 MHz, and the `_dc` result file adds a 0 Hz point extrapolated from them, in front of the simulated data. With a mesh finer than 0.5 µm (refined cellsize or a per-layer override), gds2palace moves the two points up, because Palace can't solve reliably at very low frequency on such a fine mesh: the first point is 5 MHz·µm divided by the smallest cell size, e.g. 25 MHz and 50 MHz for 0.2 µm.

## Ports tab

Ports are created by drawing rectangles on special GDSII layers (see the [gds2palace documentation](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/gds2palace_workflow_userguide.pdf) for the exact layer/shape rules - in-plane ports use rectangles, via ports use zero-size lines). A via port shape drawn with an area becomes a tube port: its four side walls form one port, for a port that stands for a real conductor such as a copper pillar between two chips simulated separately. The layout preview shows it as four walls. Each port needs its own source layer. On this tab, you map each source layer to a port number, direction, and target layer(s) - direction matters for polarity when multiple ports share a ground.

Make your settings in the upper part of the tab, then **Apply** to add/update the row in the port list below.

<img src="./png/ports1.png" alt="ports" width="700">

Palace doesn't use the port **voltage** parameter physically - setupEM repurposes it to mark whether a port is "active" during simulation. For the full S-matrix, every port needs non-zero voltage (all ports get excited in turn). Setting a port's voltage to zero skips its excitation, for faster total simulation time; the corresponding rows/columns in the output file are then padded with zeros instead of simulated.

<img src="./png/ports2.png" alt="ports" width="700">

### Port walls (calibrated ports at the layout edge)

A port at the edge of the layout can be calibrated instead of getting the estimated port inductance. Make that side a **Port wall** in **Mesh and Boundaries > Advanced...**: a PEC wall right at the layout edge, where the lines leave the layout. Draw the lines to the edge, the port polygon on the edge over the end of each line (its depth is the gap that gds2palace cuts out of the line), and let ground metal reach the edge next to the lines. See "Calibrated de-embedding at port walls" in the gds2palace user guide for why and how.

When a side is a port wall:

- **Port overview** shows in the column **De-embedding** what happens at each port: "port wall xmin, calibrated", "estimated port inductance" for other ports, or in amber a port that lies on an edge which is not a port wall.
- The **Direction** of a port on a port wall is set by the side (into the layout) and can't be changed.
- A **via port** on a port wall, e.g. from the KLayout plug-in's export, stays in the list as you defined it; the De-embedding column says "via port used as a gap port on TopMetal2", and gds2palace makes it one when the model is written. This needs one end of the via port to be the line and the other a ground plane (or no metal); otherwise the check shows an error for that port wall.
- The group **Port walls** lists each port wall after **Check port walls**: its ports, the ground metal found at the cut, D, the lengths of the two calibration standards, the frequency up to which the calibration is valid, and warnings or the error. **Reference plane shift (µm)** moves the reference plane into the layout along the feed. **Extension (µm)** (blank, a length or `auto`) moves the port wall outward for a device close to the wall: the feed is extended by the cross-section at the wall and the reference plane shifted back to the layout edge, so a reference plane shift still counts from the layout edge; the layout preview shades the extension and draws the ports on the moved wall (the drawn ones at the layout edge dimmed). It is exact for lines over a plane, not for ground strips that end open before the device, see "Moving the port wall outward" in the gds2palace user guide.

**Check port walls** reads the layout, without meshing. When a port lies on an edge that is not a port wall, it asks whether to make that side a port wall (once per side and session). **Create Model** runs the same check when a port wall is set, and stops when a port wall can't be calibrated, e.g. without ground metal at the cut.

## Mesh and Boundaries tab

Controls the mesh used for simulation, trading off accuracy against simulation time.

**Mesh refinement at the edges** (`refined_cellsize`) sets the mesh size along polygon edges. This is not a global lower bound on mesh size (unlike the IHP openEMS flow) - smaller geometry just gets a locally smaller mesh. 2-5 µm is a good starting point for most IHP SG13G2 models.

**Conductor model** (Palace only) chooses how conductors are modeled. In a model script, this is `settings['conductor_model']`:

- **Surface impedance** (default, `'surface'`): a surface impedance on all conductor faces, so the mesh doesn't need to resolve the skin effect, unlike the openEMS flow (`gds2openEMS`). The fastest choice, and accurate for inductance, coupling, resonances, match and balance. Its loss is less accurate: the peak Q of coils on TopMetal1/TopMetal2 is 18-30 % too high, and thin layers that carry current on one face (ground planes, MIM plates) get up to twice their loss.
- **Hybrid (by trace width, experimental)** (`'hybrid'`, needs Palace 0.18 or newer): like **Surface impedance**, but each trace of thick metal gets the impedance that fits its width and thickness, so its loss is right without a mesh inside. Thin layers and layers with a ground plane close above or below are meshed inside, with skin layers where needed. Use it for Q and loss at about the run time of the surface model; a model where much of the metal is meshed inside takes as long as **Solve inside + skin layers**. Experimental: check a result that matters against **Solve inside + skin layers**.
- **Solve inside (volume mesh)** (`'solve_inside'`): conductors are meshed as volumes. Use it for Q and loss while designing: a few percent pessimistic at a 2 µm mesh, at 1.25-1.7 times the run time of the surface model.
- **Solve inside + skin layers** (`'solve_inside_skin'`): like **Solve inside**, plus thin layers along all conductor faces that resolve the skin effect. Use it for final Q and loss numbers: within about 3 % in Q and 0.05 dB in insertion loss, at 1.5-3.5 times the run time of the surface model. The skin layer depths follow from the highest simulation frequency; nothing to set.

Details and measured errors: "Choosing the conductor model" in the gds2palace user's guide. Older projects and model scripts with `settings['filled_metals']` load as **Solve inside** (`True`) or **Surface impedance** (`False`).

<img src="./png/mesh1.png" alt="mesh" width="700">

**Mesh cell maximum size absolute** works together with cells/wavelength - the smaller of the two wins. **Mesh basis function** offers three levels: "faster, less accurate" (order 1), "recommended" (order 2, the default), and "slower, most accurate" (order 3, Palace only - Elmer has no cubic-order solver, so this option is disabled in Elmer mode). **Adaptive mesh iterations** (AMR) is usually unnecessary if you're already using the recommended order 2 with a ~2 µm initial mesh - a fine initial mesh without AMR is typically faster than a coarse mesh plus AMR. These settings are in the **Solver & Adaptive Mesh Refinement (AMR)** group. When AMR iterations is non-zero, **AMR goal** (relative error tolerance) and **AMR maximum DOF** control when Palace stops refining - whichever of the two is hit first. Next to **AMR maximum DOF**, setupEM shows the peak RAM that Palace needs at that size, for the selected order: typical for Palace 0.20, and up to the value for Palace 0.19, which needs about 1.6 times as much (the pip package palace-solver is 0.19). It turns into a warning when the upper value exceeds **Stop Palace if memory exceeds**. Both have sensible defaults and rarely need changing, so they are only shown when **Show advanced configuration** is set to **Yes**. By default, Palace refines the mesh nonconformally (with hanging nodes). **Conformal AMR (experimental)**, also an advanced setting, switches to conformal refinement instead (default **No**, changeable in **Preferences > Palace**). In the test cases so far it converged in fewer AMR iterations, but the mesh cell count grows faster per iteration. For the D-band balun, 2 conformal iterations gave about the same result as 4 nonconformal ones, in half the time.

The same group holds Palace's linear solver setting. It is also only shown with **Show advanced configuration** set to **Yes**. Keep **Complex coarse solve** at **Yes** (the default, changeable in **Preferences > Palace**). **No** saves RAM, but some models then don't converge at some frequencies and get **wrong S-parameters** there, which can't be predicted from the settings. Choose **No** only if a model doesn't fit into memory, and watch the log: setupEM marks every frequency where Palace didn't converge, and lists them again at the end of the run. The RAM estimate next to **AMR maximum DOF** assumes **Yes**. **Maximum solver iterations** (default 400) and **Solver tolerance** (default 1e-6) rarely need changing, so they are set in **Preferences > Palace** only and apply to every project. A smaller **Solver tolerance** such as 1e-8 makes the result more exact and the run longer. It is worth it only for the small loss of short lines with a coarse skin-layer mesh, and when the Palace log says that the adaptive sweep did not reproduce the lowest frequency point (`still does not`), see [the gds2palace FAQ](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/FAQ.md#when-should-i-make-settingssolver_tol-smaller-than-its-default-1e-6). Because it applies to every project, set it back to 1e-6 afterwards. These settings require gds2palace v0.8.0 or later; with an older version they are hidden.

The **Boundary settings** group sets the boundary condition on the outside of the simulation box: **Absorbing**, **PEC** or **PMC**. The oversize of dielectrics from the drawn geometry, and the additional air layer around everything, are also set here. Both can be 0, but **the air layer can't be 0 on all six sides**: no air volume is left then, and the model stops with an error.

**Advanced...** next to **Boundary conditions** sets the boundary condition, the dielectric oversize and the air layer thickness for single sides of the simulation box: xmin, xmax, ymin, ymax, zmin (bottom) and zmax (top). The oversize has no z sides, because the stackup sets the z range of the dielectrics. A blank entry uses the value from the tab. The button shows how many sides have their own setting, and its tooltip lists them. A typical use is a backside ground plane: **PEC** at zmin with 0 µm air puts the boundary right at the bottom of the substrate, instead of an air layer below it. With 0 µm oversize and 0 µm air on a side, metal at the edge of the drawing ends directly at the boundary. An **Absorbing** boundary right at a conductor or sheet resistor changes its result, and the log shows a warning, so keep some air there unless you have checked this; see "Conductors at the simulation boundary" in the gds2palace user guide.

**Port wall** (xmin, xmax, ymin and ymax, Palace only) is a PEC wall at the layout edge for calibrated ports, see "[Port walls](#port-walls-calibrated-ports-at-the-layout-edge)" in the Ports tab chapter. Choosing it sets the oversize and the air of that side to 0 and locks them. The layout preview draws the simulation box around the layout: one frame per side, not to scale, with the side's boundary, oversize and air as a label, and a port wall as a white line on the layout edge. A click on a label opens this dialog.

<img src="./png/mesh2.png" alt="box sides" width="460">

When **Simulator > Elmer FEM** is selected (setupEM only), this tab additionally shows Elmer-specific settings (direct vs. iterative solver, optional MPI thread count) in place of the Palace-only **Solver & Adaptive Mesh Refinement (AMR)** group.

## Create Model tab

Specify the target directory for the generated Python model and simulation results, and a model name (defaults to the GDSII file's name, editable).

The buttons work top-down: **preview** the model geometry first, then **create the mesh** (and inspect it in the gmsh viewer if you like) - close the gmsh window after each step.

<img src="./png/createmodel1.png" alt="create" width="700">

<img src="./png/createmodel2.png" alt="create" width="700">

**Start Simulation** runs the solver: on Linux this starts Palace via script `run_sim` directly; on Windows it runs the same `run_sim` script inside the Windows Subsystem for Linux (WSL), automatically - no terminal window opens, and Palace's console output streams live into the Log panel below, the same as on Linux. This works for simulation directories on a LOCAL drive only - WSL cannot reach a network drive. **Terminate** stops a running simulation, including one running inside WSL on Windows.

If the output directory already holds results from a previous run, **Start Simulation** asks first whether to delete them or keep them (default: delete), so stale results don't linger alongside a rerun with different settings. Only the solver's own output is a deletion candidate - the mesh, `config.json`, and the run script that Create Mesh just wrote are never touched.

<img src="./png/createmodel3.png" alt="create" width="700">

This needs a `run_sim` script configured as described in the [gds2palace documentation](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/gds2palace_workflow_userguide.pdf) (template in that repository's `scripts` directory); on Windows, the same requirement applies inside your WSL environment, e.g. `run_palace` needs to be reachable there via `PATH` (usually set up in `~/.profile`).

When a Palace simulation finishes, a **results summary** is appended to the Log panel automatically: degrees of freedom, mesh elements, simulation time, peak RAM, and the mesh-adaptation error indicators (Norm/Max/Mean), read from Palace's own `palace.json`/`error-indicators.csv` output. For a run using adaptive mesh refinement, this is a table with one row per refinement iteration.

If Palace's linear solver reaches **Maximum solver iterations** without converging, Palace still carries on and writes S-parameters for that frequency, but they are unreliable. setupEM watches for this: each such frequency gets a ⚠ warning in the Log panel as soon as it happens, and all of them are listed again after the results summary, with a hint on what to change.

To convert simulation results to Touchstone SnP format, use script `combine_snp` (see the `scripts` directory) - it scans your working directory and below, and supports both Palace and Elmer S-parameter output. This already runs automatically as the last step of `run_sim`.

### A split region (pieces)

The KLayout plug-in klayout_em_export can split a large region into pieces (Split Region). Each piece is simulated as its own model, and setupEM joins the results into one result of the whole region. Open the export's `<name>.simcfg` as usual:

- **Pieces** (the list above the log) shows p1, p2, ... with their position and size, and an unticked **full (check)** row: the whole region as one model, to compare with the joined result.
- **One set of settings for the whole region.** Frequencies, mesh, solver and boundaries are the same for all pieces: whichever piece is selected, a change in the tabs applies to all of them ("Changed for all pieces: ..." in the log). The boundaries are those of the whole region. The sides of a piece follow from them: a cut is a port wall in both pieces. A port wall of the region is a port wall for the pieces with a port on that edge; where a piece has none of its ports, that stretch is PEC, moved outward by the same length as the port wall (its extension, when that is a length and not Auto), as in the full model. These sides are locked in **Advanced...** ("split"); the bar at the top of the Mesh and Boundaries tab lists them.
- **An own mesh for one piece.** Tick **Own mesh settings for p2** in that bar, e.g. for a finer mesh in one difficult piece; the mesh settings of the tab are then p2's own, everything else stays shared. The Pieces list shows "own mesh" in its row. Untick it to go back to the region's mesh.
- **Start Simulation** runs the ticked pieces one after another, without a gmsh window, so it needs nobody at the screen: Create Mesh (skipped when the piece was meshed with the same settings before), then the simulation. Then it joins their results at the cuts and writes `<name>_deembedded.sNp` where a single model of the whole region would have it (`palace_model/<name>_data/output/<name>/`). Its ports are the outer ports of the region; the header names each port's piece. **View S-Parameters** shows the joined result first ("Joined result of <name>"), the pieces' results below it. **Model Fit** fits the joined result (`<name>_dc_deembedded.sNp` if the sweep did not start at 0 Hz, else `<name>_deembedded.sNp`), whichever piece is selected.
- **Unchanged pieces are reused.** A piece whose layout, settings and gds2palace version are the same as at its last run is not simulated again ("unchanged, reused"). After a Palace update, tick **Run unchanged pieces too**.
- **Join Pieces** joins again, e.g. after you ran the pieces elsewhere. Command line: `python -m setupEM.join_pieces <name>.simcfg`.

Why the join is exact: where two pieces meet, each has a port wall port on the line crossing the cut, calibrated with its reference plane on the cut. The two ports meet at the same plane, so their results connect directly. What the joined result does not contain: coupling between the pieces other than through those lines (the cut is a metal wall in both pieces). The wall runs through the whole stack, the substrate included: the join was checked with ground metal along the cut lines; where a line's return current flows in the substrate instead (no ground metal near it), check the joined result against the full model.

The pieces live in `<name>_pieces/` next to the export: `p1.simcfg`, `p1.py` (once created), `palace_model/p1_data`, ...

## Code tab

The generated Python model script - what the GUI would otherwise ask you to write by hand. It refreshes automatically every time you switch to this tab, so it always reflects the current state of every other tab (including any Variable overrides on the Input Files tab). This does mean any manual edit made directly in this text box is lost the next time you leave and return to the tab, so treat it as a live preview, not a place to hand-patch the script.

<img src="./png/code1.png" alt="code" width="700">

Use **File > Export to \*.py model** to save the current code to disk without running it (only available while this tab is active). The Create Model tab's Preview/Create Mesh/Start Simulation buttons also save the script to the target directory before running it.

## Result Viewer and Model Fit

setupEM includes two built-in tools for working with simulation results directly, without external scripts:

- **Result Viewer** (Create Model tab > **View Results...**) plots Touchstone S-parameter results — dB/phase, Smith chart, zoomed Smith chart — for one or many result files at once, right inside setupEM. See chapter "[Result Viewer](#result-viewer)".
- **Model Fit** (Create Model tab > **Model Fit...**) launches [snp2le](https://github.com/iic-jku/snp2le), an external open-source tool that extracts a lumped-element SPICE/Spectre netlist from S-parameter results — offering to install it via pip automatically if it isn't already present. See chapter "[Model Fit](#model-fit)".

## Result Viewer

Once you have Touchstone SnP results, click **View Results...** on the Create Model tab to open the built-in **Result Viewer** - no need to run the standalone `plot_snp.py` script by hand.

<img src="./png/resultviewer_button.png" alt="view results button" width="700">

The Result Viewer recursively scans the target directory for `.sNp` Touchstone files and lists them in a tree, grouped by the folder each file came from - useful once a target directory accumulates results from several simulation runs. Check individual files to overlay them, or check/uncheck a whole run's group entry to select or deselect every file below it at once. **Include _dc files** / **Include _deembedded files** filter the DC-extrapolated and de-embedded variants that `combine_extend_snp.py` creates alongside the raw result. The de-embedded files are listed from the start, and the viewer opens with the raw result and its `_deembedded` result shown together. With port walls or a moved reference plane the `_deembedded` result is the one that counts: its ports are calibrated, with the reference plane at the wall (or where you moved it), while the raw result still holds the uncalibrated gap ports. Untick **Include _deembedded files** to see the raw result alone.

<img src="./png/resultviewer1.png" alt="result viewer" width="750">

Pick which S-parameters to plot from the S-Parameters grid, sized to the lowest port count among the currently checked files. The top plot shows dB magnitude, the bottom shows phase, for every checked file overlaid with its own color and line style and one shared legend below - checking files across several runs, or a whole run group, overlays all of them at once:

<img src="./png/resultviewer2.png" alt="result viewer multi-file overlay" width="750">

For reflection parameters (S11, S22, ...), the Display panel can switch to a **Smith chart** or a **zoomed Smith chart** instead of dB+phase - this replaces the whole plot area, since a Smith chart isn't meaningful for non-reflection (transmission) parameters, which are listed as excluded from that view instead of shown empty:

<img src="./png/resultviewer3.png" alt="result viewer smith chart" width="750">

### Feed lines at port walls

For a model with port walls, the calibration also finds the properties of the feed line at each wall. Select **Feed lines** in the Display panel to plot them over frequency: line impedance Z0, effective permittivity and loss in dB/mm. Use this to check that a feed has the impedance you intended.

<img src="./png/resultviewer_feedlines.png" alt="result viewer feed lines" width="750">

- There is one curve per port wall. Port walls with the same line share one curve, for example "xmin, port 1 + xmax, port 2". A pair of coupled lines gives a common and a differential curve. With more than two coupled lines there is no line impedance, only effective permittivity and loss.
- The curves describe the straight line at the wall, the one the calibration lines are copies of. They say nothing about the device behind it.
- The marker works as in the other views. The S-Parameters grid is not used in this view.
- **Feed lines** is only available when a checked result has a calibration report: the file `<model>_deembedding.json` that `combine_snp` writes next to the `_deembedded` result.

If the calibration itself reports a problem, the viewer shows "Calibration doubtful" in red in the Display panel, in every view. Don't trust that `_deembedded` result before the cause is found. Implausible feed line values are a hint in the same direction.

The matplotlib toolbar above the plot (pan/zoom/save as PNG) works as usual. A file with only a single simulated frequency point is marked with a dot instead of a line, since there's nothing to draw a line between.

Result Viewer can also run standalone, without the full setupEM GUI: `python result_viewer.py [target_dir]`, or via the `resultViewer` console script installed with the package.

## Model Fit

Click **Model Fit...** on the Create Model tab (next to **View Results...**) to extract a lumped-element netlist from the current run's S-parameter result, using [snp2le](https://github.com/iic-jku/snp2le) - an external, open-source tool, not part of setupEM.

<img src="./png/resultviewer_button.png" alt="model fit button" width="700">

If snp2le isn't installed, setupEM offers to install it for you via pip:

<img src="./png/modelfit1.png" alt="snp2le not installed" width="350">

Choosing **Install** runs `pip install snp2le` in the Log panel and, once it succeeds, continues automatically - there's no need to click Model Fit a second time. Choosing **Cancel** instead logs the manual install command and the project link.

Once snp2le is available, Model Fit locates the raw (not `_dc`, not `_deembedded`) Touchstone result file for the current run (with port walls or a moved reference plane: the calibrated `_dc_deembedded` file, else `_deembedded`; the log says which) and starts the snp2le GUI with that file loaded, in that file's directory. The Log panel names the file:

<img src="./png/modelfit2.png" alt="snp2le starting" width="700">

If no raw result file exists yet (no simulation has been run), Model Fit shows a warning instead of starting snp2le - run a simulation first.

## 3D Field Viewer

Once field-dump results are available, click **View fields (...)...** on the Create Model tab to open them. The label shows which viewer it opens, Built-in or ParaView, matching the setting in Preferences > Viewer.

<img src="./png/fieldviewer2.png" alt="3D field viewer" width="750">

The built-in viewer clips the model along a single axis-aligned plane to reveal a cross-section. Find max. jumps the plane straight to the field's hotspot along the current axis, and the axis-view buttons snap the camera to standard CAD views. For Elmer thermal results on the Z axis, right-click the slider for the layers of the model (the bodies of the mesh, from the top down, with their z range). Bodies at the same height share one entry: the parts of a layer with different via fill factors under the layer's name, and the heat sources counted per device type, e.g. "Activ + heat sources: 24 × npn13G2". A layer moves the plane to its middle; the first two entries move it to the top or bottom of the layer the plane is in, 1 % of the layer thickness inside: exactly on the boundary, it would not be clear which layer's values the cut shows. The position line names the layer the plane is in, e.g. "241.500 um (Z) · in TopMetal1 (50 %)"; where a metal lies inside the oxide, the metal is named. The Field panel picks which array to color by and lets you override the color range manually. For Elmer thermal temperatures, **Unit** below the field chooses °C, K or ΔT (rise above the lowest temperature of the model, in K) for the color scale, the Min/Max fields and the markers; it starts with the unit of Preferences > Units, °C by default. The result files are in kelvin. With a log color scale, a Range dropdown (-10 to -70 dB below Max, default -70 dB) replaces the Min field. Switching to another result file or cycle keeps the selected field, and keeps the camera view, zoom and clip position if the new mesh has the same bounding box; otherwise they are reset. For a vector array, Show arrows overlays direction arrows, with the Arrow size slider controlling both their size and how densely they're packed in. The dropdown next to Show arrows sets their length:

- **Fixed** (default): all arrows the same length; they show direction only.
- **Scaled**: length and color follow the field value on the same color scale and range as the legend. Arrows below the lower limit are hidden, and the arrow color swatch is not used.
- **Log 2 decades**, **Log 3 decades**, **Log 4 decades**: length on a log scale over that many decades below the largest displayed value (a decade is 20 dB for E or B, 10 dB for power quantities). Weaker arrows are hidden, so Log 2 decades shows only where the field is strong.

The smallest drawn arrow is 15 % of the longest in every mode except Fixed.

**Value markers:** check Probe in the View box (key P) and click the model to place a numbered marker showing the field value at that point. This works from any angle, on the clipped solid, its cut face or the 2D plane; dragging still rotates. The Markers list beside the view shows the marker number, value and x / y / z in µm, with Remove, Clear and Copy (tab-separated, for spreadsheets). Temperatures are shown in the unit of the Field panel. Right-click the model for Jump to Maximum in Cut Plane (with the clip plane on), Jump to Maximum on Surface of Body N (the body you clicked, e.g. the chip), Add Marker Here, Remove Marker N and Clear Markers. Markers update when you change the field, result file or cycle.

**Keys** (click the 3D view first): R / F / Home reset camera, I isometric, X / Y / Z axis views (Shift: negative side), + / − zoom, arrow keys pan, O parallel projection, M find max., A arrows, P probe, PgUp / PgDn move the clip plane, Ctrl+C copy the view. Right-click opens the context menu; right-drag zooms.

**Color scheme:** right-click the 3D view and choose Color Scheme: the default of the field, Plasma (blue to yellow) or Hot (black, red, yellow, white). The choice stays for all fields until the viewer is closed.

Choose Built-in or ParaView as the default viewer in Preferences > Viewer. If ParaView is selected but not found on your system, setupEM falls back to the built-in viewer automatically.

The built-in viewer also runs on its own, without setupEM: `fieldViewer <result file>` (installed with setupEM; `--help` lists the options, `--screenshot out.png` writes a picture without opening a window, `--temp-unit K` shows temperatures in kelvin instead of °C).

## File menu

Save and load simulation configurations (JSON, extension `.simcfg` for setupEM / `.tsimcfg` for setupThermal). Create Model also writes the settings to `<model>.simcfg` / `<model>.tsimcfg` next to the model script, and **File > Save** keeps both files the same, so that a layout tool's next export keeps your settings and port changes and the KLayout plug-in finds the layout's stackup, datatypes and thermal objects; it overwrites only a settings file of the same application. Default values for new models are set in **Preferences ...** (see below). You can also drag & drop a `.simcfg`/`.tsimcfg` file onto the main window to load it, instead of using **Load Config ...**. A GDSII or stackup file named with a relative path (also `../../stackup.xml`, e.g. for several model folders that share one stackup) is taken from the settings file's folder, wherever setupEM was started; saving writes the path relative again.

**File > Save** (Ctrl+S) saves what you opened, under its name in the menu:
- a settings file (`.simcfg` / `.tsimcfg`), e.g. the export of the KLayout plug-in opened with **Open in setupEM**: the settings go back into that file, and its other entries (such as the plug-in's link to the model script) stay;
- a script edited in place: the changes go into the script (see below), and into the settings file that Create Model wrote with it;
- a piece of a split region: that piece's settings.

A new model (File > New) has no file yet: Ctrl+S asks for one, as **Save Config ...** does. Closing setupEM, opening another file or File > New asks whether to save changes made since the settings file was opened or saved.

**Open Recent** lists your last 10 files of each kind for quick reopening, in three sections: configs, imported \*.py models and \*.py models edited in place. Saving a config file adds it to the list too. A file reopens the same way it was opened before. "Clear Recent Files" empties all three sections.

setupEM warns when a \*.py script is a thermal model (use setupThermal for those), and setupThermal warns for EM models; a `*.simcfg` or `*.tsimcfg` file from the other app is refused with a note naming the right app.

**Import from \*.py model** loads settings from existing model code (e.g. the examples in the gds2palace repository). setupEM then writes its own script.

- For a gds2palace script, setupEM runs it, but without the slow parts: no GDSII file is read and no mesh is made. The run stops where the script would build the model, so a solver start after that never happens. This way the import gets exactly what gds2palace would get, also values and ports the script computes, for example ports made in a loop. A script that builds several models (a sweep) gives its first one.
- The script's own code before that point does run. A script that generates its GDSII file, for example, writes it.
- If the run fails (a missing input file, a module that isn't installed, more than 60 s), setupEM reads the known keywords from the script text instead, with or without the `settings[...]` dict syntax, and the bar below the menu says why. Values it can't read that way are listed in the Create Model log.

As before, Create Model writes the new script over the imported one (**Preferences > Files > When importing a \*.py model: ask before writing over it** asks first; answering No writes *script*`_new.py` instead). A script that setupEM didn't generate itself is copied to *script*`_backup_`*date*`_`*time*`.py` before it is overwritten the first time. An openEMS script is never overwritten, the new model goes to *script*`_new.py`. Importing also works for openEMS Python models (read from the script text, they are not run), though you'll likely need to adjust `refined_cellsize` afterward (openEMS models the MIM differently and typically needs a finer mesh).

### Edit \*.py model in place

**Edit \*.py model in place** keeps a gds2palace script as it is and edits it directly. This suits scripts that setupEM didn't write: a script from the gds2palace MCP server, an example, or your own code. Their loops, comments and custom code stay.

- Create Model and **File > Save** *script* write only the values you change, nothing else in the script changes. **File > Revert** *script* goes back to the saved file. The title bar shows the script's name, with a `*` while there are unsaved changes.
- Settings the script computes itself (e.g. from a loop variable or another name) are greyed out, the tooltip says why. Change them in the script.
- A script that builds several models of one kind, like a parameter sweep, lists them on the Create Model tab, and Start Simulation runs the ticked ones one after another.
- Only gds2palace (Palace / Elmer) scripts that build one kind of model can be edited this way. For any other script, setupEM offers to import its settings instead.

When you import a script that setupEM didn't write, a bar below the menu offers **Edit in place instead**, in case you want to keep the script's own code. Close it with × if importing was what you wanted.

#### After a new export from the layout tool

A layout tool such as the KLayout plug-in klayout_em_export writes the GDSII file and a `.simcfg` next to it, and writes both again when you change the layout: same file names, new ports. The ports are numbered 1, 2, 3, ... without gaps, so a new or removed port can shift the numbers of others. Your model script still has the old ports. The settings you made in setupEM (frequencies, mesh, ...) are in the script, and in the `.simcfg` that Create Model wrote with it.

setupEM therefore takes from the `.simcfg` only what belongs to the layout: the ports, GDSII file, stackup, cell and purpose. Everything else stays as in the script, including your own code. As always when editing in place, Create Model or **File > Save** writes the changes into the script, and also into the `.simcfg`: a port that you turned or removed in setupEM is still changed when you open the `.simcfg` again. The KLayout plug-in keeps these changes at its next export.

- **Opening the `.simcfg`** (Load Config, or Open in setupEM in the layout tool) when it is linked to a model script: setupEM continues with the script (edits it in place and takes the ports and layout settings from the `.simcfg`).
  - Create Model makes the link. It writes `<model>.simcfg` with the script; when you opened the model from a `.simcfg` of another name, such as the layout tool's `<layout>.simcfg`, it also writes the script's name into that file. The layout tool keeps the link when it exports again. That file also gets the ports and layout settings of your model when you save; the other settings are in `<model>.simcfg`.
  - setupEM asks only when the `.simcfg` has other settings than the script, for example other frequencies or another boundary, and lists them: **Continue with the script** or **Start from the config** (the `.simcfg`'s settings for a new model). It also asks when the script was changed outside setupEM after its settings were saved, since they can't be compared then.
  - A script that only reads the same GDSII file is not linked, so setupEM opens the `.simcfg` and names the script in the log. To continue with it, use **File > Edit \*.py model in place**; the next Create Model links it.
  - On the command line, `--continue-with-script` or `--start-from-config` (with `-simcfg`) gives the answer, so setupEM doesn't ask. `-simcfg model.py --continue-with-script` opens a model script to edit it in place.
- **Loading the `.simcfg` while editing a script in place:** setupEM lists the ports and layout settings that differ and asks whether to **Update the script from it** or **Open it as a new model**.
- **While editing a script in place**, when a `.simcfg` for the same GDSII file is newer than the script and has other ports or layout settings, the bar below the menu says so, with **Update from it**. If it is the `.simcfg` of this script, Save and Create Model ask before they overwrite it.

**Preferences ...** changes the built-in defaults that a brand-new/blank field starts out showing (e.g. fstart/fstop, mesh refinement, dielectric oversize margin, the Ports tab's auto-assign source layer range, the Palace tab's complex coarse solve, AMR goal/maximum DOF and conformal AMR) - saved per-user via Qt's settings mechanism, separate from any project's `.simcfg`/`.tsimcfg` file. The Palace tab's **Maximum solver iterations** and **Solver tolerance** are the exception: they are not just defaults but are used for every Palace run, since no project tab has a field for them.

The **Units** tab sets the temperature unit, °C (the default) or K. In setupThermal it is the unit of the temperatures you see and type: constant-temperature boundaries, the results in the log and the field viewer. In both programs, new thermal tables of the Stackup Editor get it. Settings files, model scripts and result files stay in kelvin, so files from either setting open the same way.

<img src="./png/preferences1.png" alt="preferences" width="500">

<img src="./png/filemenu1.png" alt="file" width="700">


## Help menu and update

Links to relevant documentation. **Help > Version information** shows the installed versions and looks for newer ones on PyPI, in setupEM and in setupThermal.

<img src="./png/version1.png" alt="Version information with a newer version" width="500">

If there is a newer version, **Update and restart** closes the program, installs the new version and starts the program again with the model that was open. It asks about unsaved changes first. On Windows, a window shows the progress. Close the other windows too, such as the Stackup Editor: the update waits for them. Let running simulations finish first.

Palace and Elmer stay as they are. If Palace is installed as the pip package palace-solver, the window shows its versions too. To get a newer one, run the installation script again.

The button is missing if a package was installed from a folder or repository, or if you can't change the installation, for example on a shared server. Without the button, close the program and use pip in its Python environment:

```
pip install --upgrade setupEM gds2palace gds_prepare_for_EM
```

## KLayout integration

<img src="./png/klayout1.png" alt="klayout" width="700">

setupEM can be launched directly from **KLayout** through a helper script:

<https://github.com/VolkerMuehlhaus/setupEM/blob/main/src/scripts/klayout_setupEM.py>

### Linux

Download `klayout_setupEM.py` somewhere, e.g. `~/scripts`, then start KLayout with:

```bash
#!/bin/bash
/usr/bin/klayout -e -rm ~/scripts/klayout_setupEM.py $1 $2 $3
```

A new menu item then appears: **Tools > setupEM**.

### Windows desktop shortcut

1. Right-click → **New → Shortcut**
2. Set target:

```text
"<Path to KLayout>\klayout_app.exe" -e -rm "<Path to script>\klayout_setupEM.py"
```

3. Name it, e.g., **setupEM via KLayout**.

## setupThermal

### Starting setupThermal

With the venv activated, type `setupThermal`. It uses the same gds2palace stackup workflow as setupEM, so layout and stackup files work identically - AWS Palace is not used/required for thermal models.

### Differences from setupEM

setupThermal reuses the same **Input Files**, **Mesh**, **Create Model**, **Code**, and **File** menu machinery as setupEM (everything described above applies unchanged - including the Variable overrides grid and Recent Files menus), with these differences:

- No **Frequencies** tab and no **Simulator** menu - a thermal model is a single steady-state solve, not a frequency sweep, and always targets Elmer.
- The **Ports** tab is replaced by **Thermal Sources + Boundaries** (see below).
- The Mesh tab omits the Palace-only adaptive mesh refinement group and any Palace/Elmer solver switch (always Elmer).
- The layer purposes (datatypes) are 0 and 20 by default, not only 0. IHP's npn cells draw the silicon around each emitter on Activ.mask (1/20), not on Activ. Without it, the heat sources sit in oxide, and the temperatures come out much too high. Datatypes saved in your Preferences take precedence.

### Thermal Sources + Boundaries tab

Instead of ports, a thermal model needs **heat sources** and **constant-temperature boundaries**, defined the same structural way ports are in setupEM: draw marker polygons on dedicated GDSII layers, then map each one here.

For each thermal object, specify:
- **Geometry on layer number** - the GDSII layer the marker polygon is drawn on.
- **Target layer for thermal object** - which stackup layer it applies to.
- **Thermal source or const temp?** - `source` (a heat-dissipating polygon, e.g. an active device) or `constanttemp` (a fixed-temperature boundary, e.g. a heatsink or chip edge).
- **Thermal power source (W)** - dissipated power, for `source` objects.
- **Constant temp. boundary (°C)** - fixed temperature, for `constanttemp` objects, in the unit of Preferences > Units: °C by default, or K. The settings file and the model script keep it in kelvin.

Apply each entry to the list below, the same way ports are added in setupEM's Ports tab.

<img src="./png/thermalobjects1.png" alt="thermalobjects" width="750">

A model needs **both** a source and a constant-temperature boundary to be solvable - heat has to enter somewhere and leave somewhere.

**Powers from a circuit simulation.** The thermal export of the [KLayout EM Export plug-in](https://github.com/VolkerMuehlhaus/klayout_em_export) makes one heat source per transistor and resistor and writes `<layout>_thermalmap.json` next to the GDSII file. It says which device each heat source layer belongs to and, from LVS, its schematic instance name. The list then shows that name next to each heat source, and **Load powers...** below the list sets the powers from a file of your circuit simulation: one line per device with the instance name (as in the LVS netlist, e.g. `Q1` or `Xcore.Q1`) and the power in W, separated by a comma, semicolon, tab or spaces (`Xcore.Q1, 2.5m`). Heat sources without a power keep theirs; names that match no heat source, or several, are listed and not used. Without setupThermal: `python -m gds2palace.util_thermal_map <layout>_thermalmap.json powers.csv <layout>.tsimcfg`.

**Boundary of a thermal export.** The export also writes the outline of the exported region on a layer of its own (201) and, as long as the model has no boundary yet, a constant-temperature row on it without a target layer. The list shows it as "region outline: choose the target layer": pick the stackup layer where the temperature is fixed (e.g. the substrate backside) and Apply. Create Model refuses a boundary without a target layer.

### Mesh tab (setupThermal)

**Mesh size at heat sources** sets the mesh in a box around each heat source: the source plus this distance on each side. Away from the sources, the mesh grows slowly to **Mesh cell maximum size**: the cell size grows by 0.3 µm per µm of distance. Unlike in setupEM, metal edges are not refined: a thermal model needs its fine mesh where the heat is generated.

Choose the value from the smallest heat source. An npn's heat areas are its emitter fingers, about 0.17 µm wide. The slow growth matters as much as the small value: the temperature falls steeply next to a small source, and a mesh that grows too fast there gives too low a temperature. For an npn13G2 with 8 fingers at 0.25 µm, the temperature rise came out about 20 % too low when the mesh grew to the maximum size within 30 times the mesh size.

**Advanced...** next to the mesh size sets a different value for single heat sources or metal layers. A heat source is listed as `source_<GDS layer>`. Use it when one source needs a much finer mesh than the others, e.g. an npn's emitter fingers next to large resistors: a fine mesh at every source makes the mesh large for nothing. A metal layer in the list gets a fine mesh along its edges, which is not done otherwise. Use it where a thin metal carries the heat away from a source.

**Device heat sources** chooses how the transistors of a thermal export are modelled. **detailed** (the default) uses each device's own heat shapes: they need a mesh fine enough for them, so check the result with a run at a finer mesh. It suits single devices and cells. **coarse** replaces each transistor by one rectangle, its footprint from the thermal map, so that a whole chip can be meshed coarsely; the device temperature then comes from a correction in the results (see "Temperature per device" below). The mesh size at the heat sources must be 2 µm or less: choosing coarse sets it to 2 µm. coarse is offered when the layout's thermal map has footprints (KLayout EM Export with footprints) and gds2palace has device data for its technology; the note next to the choice says what is missing. Devices without a footprint stay detailed. Resistors have no coarse model and stay detailed too; at 2 µm their temperature comes out much too low, so choosing coarse also gives each heated resistor of the thermal map a finer mesh: an eighth of its body width (e.g. 0.0625 µm for a 0.5 µm wide resistor), from a study whose result ships with gds2palace's device data. A resistor at 0 W gets none: its temperature is that of the chip around it, which the coarse mesh resolves. Set the powers before choosing coarse. These sizes are entered under **Advanced...** next to the mesh size, as `source_<layer>`; a value you already set there for a heat source is kept, and you can change them. The choice is saved as `settings['device_heat_sources']`.

**Advanced...** next to the dielectric oversize sets it for single sides: xmin, xmax, ymin and ymax. A blank entry uses the value from the tab.

**Solver** chooses Elmer's direct or iterative solver. There is no adaptive mesh refinement: a steady-state thermal solve doesn't sweep frequency, so there's nothing to adapt against. Also, no air material around the stackup.

**Result output: Heat flux and temperature gradient** also writes these two quantities to the result file (`settings['heat_flux_output']`). In the field viewer, choose `temperature flux` (W/m²) or `temperature grad` (K/m) in the Field panel; Show arrows draws their direction. They are computed per body: at an interface between two materials, the heat flux normal to the interface is continuous and the gradient jumps by the ratio of the thermal conductivities, and the result file keeps that jump. It costs a few seconds per run, and the result file gets about 50 % larger.

### Heat flow per boundary (setupThermal)

The results summary in the log lists the heat that leaves the model through each constant-temperature boundary, in W and as a share of the input power. With one heat sink, it takes all the power. With several, the list shows where the heat goes; a negative value means that heat flows into the model there, e.g. at a sink that is hotter than its surroundings. The total always equals the input power, on any mesh, so it is no check of the mesh: for that, run the model again with a smaller mesh size and compare the temperatures.

### Temperature per device (setupThermal)

After a run, the log lists the temperature of each heat source below the results summary, and setupThermal writes the same table to `<model>_temperatures.csv` next to the model script. For a thermal export from the KLayout plug-in, each row carries the device's schematic instance name, so the temperatures can go back to the circuit simulation.

When you open a model that was simulated earlier, the log is empty. **Show results** on the Create Model tab writes the results summary and this table into the log again, from the result files of the last run. It only reads: `<model>_temperatures.csv` stays as it is.

The temperatures in the log are in the unit of Preferences > Units (°C by default); the CSV file is in kelvin.

**T mean** is the average over the heat source volume. It is the device temperature to compare with a compact model's self-heating. **T max** is the hottest mesh node of the heat source; it depends more on the mesh. **dT** is the rise above the lowest constant temperature of the model, the value a circuit simulator takes as temperature rise per instance (`trise` in Spectre, `dtemp` in ngspice). A rise is the same in K and °C, so dT is given in K.

Heat sources of IHP devices belong in the stackup's heat target layers: `HEAT_TRANSISTOR` for transistors (the top 40 nm of the silicon) and `HEAT_RESISTOR` for resistors (the polysilicon body on the field oxide). The thermal export of the KLayout plug-in sets them. With `Activ` as the target layer, the devices come out too cool. Resistor temperatures are not validated yet: with the polysilicon heads that the plug-in's thermal export draws, the thermal resistance of resistors from 0.5 × 0.5 µm to 4 × 4 µm was 0.75 to 1.9 times the value of the PDK's resistor model. For the larger ones, most of the temperature rise is across the oxide below the resistor.

The temperatures include the heat of all devices in the model. For the self-heating of one device alone, run the model with only its power set.

**Coarse device models.** With Device heat sources set to coarse, T mean and T max are those of the footprint, which is cooler than the device. The table then also has **Device T mean** and **Device T max**: the footprint's temperature plus the device's own correction, from device data in gds2palace. A device without data, or outside their range, gets no device temperature, and the Note column says why. The CSV file has the same columns (`T_device_mean_K`, `T_device_max_K`, their `dT_device_*`, `R_corr_*`, `method`, `note`) after the ones above, and the messages of the run as comment lines. Metal connected to a transistor is not part of the correction: where it carries heat away, the device temperature is on the hot side.

The temperatures per heat source come from `thermal_sources.dat`, which Elmer writes for the whole model, also when it runs on several processes.

Without the GUI: `python -m setupEM.thermal_results <model>.tsimcfg` prints the table and writes the same file.

## The Stackup Editor

The Stackup Editor is a standalone graphical tool for creating and editing the XML stackup files used throughout this workflow - materials, the dielectric stack, drawn metal/via layers, derived layers, named Variables, and thermal conductivity tables. It replaces hand-editing this XML in a text editor.

Edits appear live in the cross-section preview. Clicking a shape there selects the matching row in the Dielectric Stack/Layers tables (and vice versa), and shows its properties in a flyout. While the stackup has errors, the preview can't be redrawn: it keeps the last valid drawing, dimmed and crossed by a thin red line, with a banner above it. **Show errors** in that banner opens the XML Preview tab, which lists the errors. The editor closes itself automatically if a different stackup file is chosen in the main app and there's nothing unsaved to lose.

### Launching the editor

From either app: **Tools > Edit Stackup XML...**. Standalone (no gds2palace model/simulation setup involved), run `stackupEditor` from a terminal with the venv activated, optionally with a filename: `stackupEditor mystackup.xml`.

### Variables tab

The first tab, appearing before Materials. A `<Variable>` has a **Name**, a **Value** (a plain literal, or an `=expression` referencing other variables), and an optional **Type** (number/string, usually left on "(auto)"). The **Resolved Value** column is read-only and computed live, showing what an expression actually evaluates to right now - a typo or a circular reference is obvious immediately, instead of only failing later at Save.

<img src="./png/variables1.png" alt="variables" width="750">

Typing `=` into any numeric-capable cell on the other tabs brings up an autocomplete list of declared Variables. This is the mechanism behind the Input Files tab's "Override stackup Variables" grid described earlier: a value like `total_thickness` used as `Thickness="=total_thickness"` elsewhere in the file can be overridden from the GUI without touching the XML, and every expression that depends on it follows automatically.

Two more columns are optional. **Allowed values (optional)** limits the values a Variable accepts: its **…** button opens a dialog with **Any value**, a **Range** (Min, Max and Step; Min and Max can be `=` expressions, e.g. a mold at least as thick as the die) or a **List** of values. A value in the file or an override outside them stops the model setup with an error that names the allowed values. **Description (optional)** holds a help text, e.g. the unit, shown as tooltip in the Override stackup Variables grid. See "Allowed values" in [`XML_stackup_format.md`](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md#allowed-values).

### Materials tab

Defines every material used by the stackup: name, type (conductor/dielectric/semiconductor/resistor), electrical properties (conductivity, permittivity, loss tangent), color (used by the cross-section preview and by `gds_viewer`), and - for thermal simulation - a **Thermal Cond.**: a constant in W/m/K, or the name of a table that gives it over temperature (see "[Thermal Tables tab](#thermal-tables-tab)" below). Type a table name into the cell, or pick it in the dialog of the **…** button; the cell then shows e.g. `table Si_vs_T_IHP`. Thermal conductivity is not used by EM-only simulation. To keep the tab narrow, headers are on two lines and some columns show a summary that a dialog edits.

<img src="./png/materials1.png" alt="materials" width="750">

Some materials conduct heat better along the wafer than through it, e.g. mold compound, laminates or a bump layer filled with underfill. The **…** button in the Thermal Cond. cell opens a dialog for values per direction: switch to **Lateral and vertical**, then give **Lateral (x, y)** and **Vertical (z)** a value each. A field takes a number, an `=` expression, or a table picked from its list (shown in blue). An empty field uses the **All directions** value, shown in grey in the field; that value is also the only one older gds2palace versions read. Such a material shows a summary in the Materials tab, e.g. `0.9 · z 0.3`; double-click it or use **…** to edit it. The file is then saved with `schemaVersion="3.2"`. In setupThermal's stackup preview, such a layer is labelled with both values and coloured by its vertical value.

<img src="./png/thermal_directions_dialog.png" alt="thermal conductivity per direction" width="400">

**Temp. Coeff.** holds the temperature coefficients of a Conductor or Resistor material, as in SPICE: R(T) = R(TNom) · (1 + TC1 · ΔT + TC2 · ΔT²), with ΔT = T − TNom. Its **…** button opens a dialog for **TC1** (1/K), **TC2** (1/K², optional), **TNom**, the temperature at which Conductivity and Rs are given, and **TMin** .. **TMax**, the valid range of the data (all in °C). With TC1 or TC2, the three temperatures are needed; the dialog says what is missing. The cell shows TC1 and TC2, e.g. `TC1 3.4e-3`; its tooltip shows the temperatures. An EM model set up at another temperature uses them and warns outside TMin..TMax. Use values from your process documentation. The file is then saved with `schemaVersion="4.0"`.

Cells that don't apply to a material's type are grey and can't be edited, e.g. Rs of a conductor, or the temperature coefficients of a dielectric. When you change the Type, the values that no longer apply are removed.

### Dielectric Stack tab

Defines the vertical dielectric layer stack. Either the legacy stacking order (each dielectric's Thickness stacks it on the previous one) or Reference-relative positioning (a Dielectric names another Dielectric's top/bottom edge to sit against, with an offset) - see "[Converting between position formats](#converting-between-position-formats)". Read-only "(resulting)" columns show the resolved absolute Zmin/Zmax either way.

The **Priority** column (here and on the Layers tab) decides which volume fills an overlap: the higher one, empty means 0, negative values are allowed. With it, dielectrics may overlap, e.g. mold compound around a die (give the mold a lower Priority than the die). It compares dielectrics among themselves and conductors and vias among themselves; conductors and vias always win over dielectrics. It has no effect on a sheet layer (gray there). See "Priority: overlapping volumes" in [`XML_stackup_format.md`](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md).

<img src="./png/dielectrics1.png" alt="dielectrics" width="750">

### Layers tab

Defines the drawn metal/via layers: GDSII layer number, material, and Zmin/Zmax (absolute, or Reference-relative the same way Dielectrics can be). This is what gives every layer its 3D position and material for meshing.

The optional **Datatype** column names the GDS datatype a layer is read from. Leave it empty for technologies with one layer number per layer, such as IHP SG13G2: the layer is then read from the datatype set on the Input Files tab, normally 0. With a Datatype, two layers can share one GDSII layer number, e.g. a metal and its keepout. The Input Files tab then says which layers take their datatype from the stackup.

The Type **thermal** is for a layer that only thermal models have (stackup format 4.0): setupThermal builds it as a body that can take a heat source, setupEM leaves it out. It can share its GDSII layer number with an EM layer, e.g. a thin film resistor that is a resistive sheet for EM and a body with a heat source for thermal simulations. The Stackup Preview of setupThermal and of the Stackup Editor marks such a layer "thermal only"; setupEM's preview doesn't show it, and setupEM doesn't offer it for ports. See "Thermal-only layers" in [`XML_stackup_format.md`](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md).

<img src="./png/layers1.png" alt="layers" width="750">

### Derived Layers tab

Some simulation layers don't exist as drawn GDSII geometry - they need to be computed from other layers, e.g. an on-chip resistor recognized as "poly AND implant AND NOT contact". This tab defines these as boolean operations (AND/OR/XOR/NOT/SIZE) on other GDSII or derived layer numbers. See [`derived_layers.md`](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/derived_layers.md) for the full operation reference. Using Derived Layers (like Reference-relative positioning) requires `schemaVersion="3.0"` or newer.

<img src="./png/derivedlayers1.png" alt="derivedlayers" width="750">

### Thermal Tables tab

For materials whose thermal conductivity changes meaningfully with temperature (e.g. silicon substrate), a fixed constant isn't accurate enough. This tab is a master/detail view: the top grid lists every named `<Table>` (with a live point count), and selecting one shows its individual Temperature / Value (W/(m·K)) points below. Each table has its own **Temperature unit**, °C or K, and the Temperature column shows it. New tables are in the unit of Preferences > Units (°C by default; opened on its own, the editor uses °C); tables from files written before stackup format 4.0 have no unit and are in K. When you change a table's unit, the editor asks whether to convert the point temperatures, so the table keeps its meaning (298.15 K = 25 °C), or to keep the numbers, for a table typed in the wrong unit. A table in °C needs gds2palace 0.18.0 to read it. A Material's **Thermal Cond.** cell (on the Materials tab) then references a table by name - it can also hold an `=variable` expression of a text Variable, e.g. to switch between a literature and a measured dataset by overriding one Variable, with no XML edit at all.

Points don't need to be entered in temperature order - they're sorted ascending automatically when the file is saved, since Elmer reads them as a piecewise-linear lookup curve.

<img src="./png/thermaltables1.png" alt="thermaltables" width="750">

### File Description tab

A free-text description stored as a `<!-- File description: ... -->` XML comment, shown on the Input Files tab of setupEM/setupThermal (see "[File description and overriding stackup Variables](#file-description-and-overriding-stackup-variables)") so a stackup file is self-documenting without opening it in the editor. On every save, the editor adds the date of the save as the last line of the description ("Last changed: YYYY-MM-DD"). The date is not part of the text you edit here; setupEM shows it with the description.

<img src="./png/filedescription1.png" alt="filedescription" width="750">

Below the description, **Made for simulators** ticks the kinds of simulation the stackup is made for (`Simulators` on `<Stackup>`, stackup format 4.0): **FDTD** (openEMS), **FEM (EM)** (Palace, Elmer EM models), **MoM** (planar method of moments solvers) and **FEM (thermal)** (setupThermal). Setting up a model of a kind that isn't ticked gives a warning; it still works. Leave all four empty if the file doesn't say.

### XML Preview tab

A read-only, syntax-highlighted view of the file exactly as it will be saved - including the automatic `schemaVersion` bump and comment stamping this format uses when a file starts using Reference-relative positioning, Derived Layers, or Variables/expressions for the first time. It refreshes when you switch to it, and also right after Undo, New, Open, Import, or a format conversion. While the stackup has errors, it lists them instead of the XML.

<img src="./png/xmlpreview1.png" alt="xmldpreview" width="750">

### Converting between position formats

**Tools > Convert to Reference position format** rewrites an absolute-position stackup (Zmin/Zmax everywhere) to Reference-relative positioning in place - physical layer positions are unchanged, only how they're expressed in the file. The reverse, **Tools > Convert to legacy format**, resolves everything back to absolute positions and strips Reference/Variables/Derived Layers/Thermal Tables content, thermal-only layers, temperature coefficients and Simulators that the legacy `schemaVersion="2.0"` format can't represent - you'll be asked to confirm, since this is lossy for those features.

Files using Reference-relative positioning or Derived Layers require `schemaVersion="3.0"` or newer; files using Variables/`"="`-expressions require `schemaVersion="3.1"`. The editor bumps this automatically and stamps a comment noting the minimum reader version needed, the first time you save a file that uses one of these features.

### Undo and Recent Files

**Edit > Undo** steps back through your edit history for the currently open file. **File > Open Recent** lists your last opened/saved stackup files for quick reopening, with a "Clear Recent Files" option - shared across setupEM, setupThermal, and standalone `stackupEditor` launches, since they all edit the same kind of file.

## See also

- [gds2palace workflow user's guide](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/userguide_md_format/gds2palace_workflow_userguide.md) - the underlying Python workflow this GUI generates code for, in full depth (settings reference, port semantics, mesh strategy, Elmer EM/thermal specifics, examples).
- [XML stackup format reference](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md) and [evolution of the stackup file format](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/evolution_of_stackup_file_format.md) - what every attribute means, and why the format grew the way it did.
- [`CHANGES.md`](CHANGES.md) - the dated change log for setupEM/setupThermal.
