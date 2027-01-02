# Highlights

The main new features of the last months, with the version that brought them:

- **Update with one click**: Help > Check for updates shows the newest versions and installs them (0.28.1)
- **Stackups for sky130A and gf180mcuD** (0.28.1)
- **Stackup format 4.0 in the Stackup Editor**: layers for thermal models only, temperature coefficients, the kinds of simulation a stackup is for, thermal tables in °C (0.28.0)
- **Temperatures in °C** in setupThermal and the field viewer, kelvin as a preference (0.28.0)
- **Stackups for IHP's default chip height of 300 µm**, one file per technology and passivation: set another height with a stackup override (0.27.0)
- **Assemblies split at the bumps**: chiplet_xml_composer's pieces of an assembly, one Start Simulation runs and joins them (0.25.0)
- **setupThermal: coarse device models**: a whole chip meshed coarsely, with the temperature of each transistor (0.23.0)
- **Result Viewer: feed lines at port walls**: line impedance, effective permittivity and loss from the port calibration (0.22.0)
- **Check Solver Installation**: a small test model says whether Palace or Elmer is ready, or what failed (0.21.1)
- **Stackup Editor: overlapping materials (Priority), thermal conductivity lateral and vertical, limits for stackup variables, datatype per layer** (0.21.0)
- **setupThermal: heat flux, temperature gradient and heat flow per boundary** (0.20.0)
- **Port walls**: calibrated ports at the layout edge (0.18.0)
- **Split regions**: a large layout simulated in pieces and joined (0.18.0)
- **setupThermal with the KLayout plug-in's thermal export**: powers by instance name, temperature per device (0.17.0)
- **Edit \*.py model in place**: edit any gds2palace model script in the GUI (October 29)

Each dated section below lists the new features first, then changed behaviour, then fixes.

# What's New - January 2, 2027 (setupEM 0.28.2)

## Fixes

**Stackup `sky130A_passi3D.xml`: nitride around Metal5.** Two thicknesses were exchanged: the nitride is 0.4223 µm thick at the sides of Metal5 and 0.3777 µm where there is no Metal5. Models made with the file of 0.28.1 have slightly too much capacitance between neighbouring Metal5 lines. `sky130A.xml` is not affected. See [sky130A](stackups_sky130A_gf180mcuD.md#sky130a).

# What's New - January 1, 2027 (setupEM 0.28.1)

Needs gds2palace 0.18.1 or newer (new models take the corrected `combine_extend_snp.py` from it).

## New

**Update with one click.** **Help > Check for updates**, until now called Version information, shows the installed and the newest versions of setupEM, gds2palace and gds_prepare_for_EM. If there is a newer one, **Update and restart** installs it and starts setupEM or setupThermal again with your model. Palace and Elmer stay as they are. See [Help menu and update](setupEM_userguide.md#help-menu-and-update).

**Stackups for sky130A and gf180mcuD.** setupEM now also comes with stackups for these open PDKs: `sky130A.xml`, `sky130A_passi3D.xml` (conformal passivation around Metal5) and `gf180mcuD.xml`, for openEMS and for Palace or Elmer as EM solver. MIM capacitors are not included: remove them from the layout, their vias would short the two metals. See [The stackups that come with setupEM](setupEM_userguide.md#the-stackups-that-come-with-setupem) and the [source of every value](stackups_sky130A_gf180mcuD.md).

**Stackup files can name MoM solvers.** The Stackup Editor has a fourth check box **MoM** under **Made for simulators**, for a stackup that also fits planar method of moments solvers of other tools. `sky130A.xml` and `gf180mcuD.xml` are marked for them; setupEM itself makes no MoM models. See [File Description tab](setupEM_userguide.md#file-description-tab).

**Model scripts on the command line.** `setupEM -simcfg model.py --continue-with-script` opens a model script to edit it in place, also in setupThermal.

## Changed

**Save also writes the settings file.** After Create Model, **File > Save** wrote your changes only into the model script. Now it writes them into the `.simcfg` / `.tsimcfg` of the model too. If you turn or remove a port in setupEM and save, the KLayout plug-in finds the change there, and opening the `.simcfg` again shows your latest settings. See [File menu](setupEM_userguide.md#file-menu).

**A settings file with a port on several layers is not opened.** A `.simcfg` can have the same port number twice, for example for the two halves of a GSG pad. setupEM kept only one of them, without a message; now it says that it doesn't support such ports. Several shapes on **one** port layer work as before.

**A new export while the model is open.** If you export the layout again while setupEM has the model script open, Save and Create Model now ask whether to take the new ports or keep those of the window. Until now, only the bar below the menu said that the export has other ports.

## Fixes

**Too much inductance removed at wide ports** (`scripts/combine_extend_snp.py`). The `_deembedded` files were wrong for ports much wider than long: the formula for the port inductance was made for narrow strips, 3 times too large for a port 10 times wider than long, 80 times at 50. The result then had a negative inductance at the port, and circuit models made from it could be unstable. Now the exact formula for a flat strip is used. For ports up to 3 times wider than long, the value changes by 8 % or less. The files without `_deembedded` in the name and calibrated ports at port walls are not affected. The [change list of gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/CHANGES.md) says how to correct existing results without a new simulation.

**Tube ports were de-embedded in models with port walls** (`scripts/combine_extend_snp.py`). A tube port stands for a real conductor, so its inductance belongs to the result. In models that also have port walls, an estimated inductance was removed from tube ports anyway. Only the `_deembedded` files of models with both kinds of ports change.

**The `_deembedded` file says what was done at each port, also without port walls** (`scripts/combine_extend_snp.py`). Its first lines give the inductance that was removed at each port, or why nothing was removed. Before, only models with port walls had these lines. The first line of the `_dc` file says that its 0 Hz point is extrapolated. The S-parameters are the same as before.

**An assembly split at the bumps: layout and stackup of a piece were not found.** chiplet_xml_composer names the files of a piece without their folder. After loading such a model, **Show layout** said "Load a GDSII file and XML stackup first" and **Show Stackup** said "Substrate file not found", although the files were there. The settings files keep their short names, so the folder of a model can still be copied.

# What's New - December 26, 2026 (setupEM 0.28.0)

Needs gds2palace 0.18.0 or newer (it reads stackup format 4.0 and has the conductor model `'hybrid'`).

## New

**Layers for thermal models only.** In the Stackup Editor, a layer can now have the Type **thermal** (stackup format 4.0). setupThermal builds it as a body that can take a heat source; setupEM leaves it out, also in the Stackup Preview and the port layers. It can share its GDSII layer number with an EM layer: a thin film resistor can be a resistive sheet for EM and a body with a heat source for thermal simulations. The previews of setupThermal and the Stackup Editor mark it "thermal only". See [Layers tab](setupEM_userguide.md#layers-tab).

**A stackup for another kind of simulation.** A stackup can name the kinds of simulation it is made for (stackup format 4.0, `Simulators="FDTD FEM_EM FEM_thermal"`): FDTD, FEM for EM models, FEM for thermal models. If it doesn't name the kind of the window, FEM (EM) in setupEM, FEM (thermal) in setupThermal, a note under the stackup file says so. The model can still be created.

**Temperature coefficients in the Stackup Editor.** The Materials tab has a column **Temp. Coeff.** for Conductor and Resistor materials, with a dialog for TC1, TC2, the nominal temperature and the valid range (°C). Cells that don't apply to a material's type are grey. **Thermal Cond.** and **Thermal Table** are now one column: type a number or a table name, or use **…** for values per direction; headers are on two lines, so the tab needs less width. On the Layers tab, Priority now follows Datatype, and its headers are on two lines too. See [Materials tab](setupEM_userguide.md#materials-tab).

**Thermal tables in °C.** On the Stackup Editor's Thermal Tables tab, each table has a **Temperature unit**, °C or K (stackup format 4.0). New tables are in °C; tables from older files stay in K. Changing the unit can convert the points, so the table keeps its meaning. See [Thermal Tables tab](setupEM_userguide.md#thermal-tables-tab).

**Simulators in the Stackup Editor.** The File Description tab has checkboxes for the kinds of simulation a stackup is made for: FDTD, FEM (EM), FEM (thermal).

**Stackup format 4.0 when saving.** The Stackup Editor writes format 4.0 when a file has thermal-only layers, temperature coefficients of materials (`TC1`, `TC2`) or names its simulators, with a comment that says which reader version is needed. Tools > Convert to legacy format removes these.

**Temperature unit in the preferences.** File > Preferences has a Units tab: temperatures in °C (the default) or K. setupThermal shows and takes the constant-temperature boundaries, the results in the log and the field viewer in it, and the Stackup Editor gives new thermal tables this unit. Settings files, model scripts and result files stay in kelvin. See [Preferences](setupEM_userguide.md#file-menu).

**Conductor model Hybrid (by trace width, experimental).** The Mesh and Boundaries tab offers the conductor model `'hybrid'`, new in gds2palace 0.18.0 and marked as experimental there. It needs Palace 0.18 or newer. Details: "Choosing the conductor model" in the gds2palace user's guide.

**Field viewer: the temperature unit for the whole view.** The K / °C / ΔT choice moved from the Markers list to the Field panel and now also sets the color scale and the Min/Max fields. On its own, `fieldViewer --temp-unit K|C|dT` chooses it.

## Changed

**Breaking: setupThermal and the field viewer show temperatures in °C.** The constant-temperature boundaries, the temperatures in the log and the color scale of the field viewer were in kelvin; now they are in °C unless Preferences > Units says K. A boundary of 300 K shows as 26.85 °C. Files don't change: `.tsimcfg` files, model scripts, result files and `<model>_temperatures.csv` are in kelvin as before, and a file saved with either setting is the same. `fieldViewer --screenshot` of a thermal result now has a °C scale; `--temp-unit K` gives the former picture.

## Fixes

**Stackup Editor: points of a thermal table were not sorted on save.** The Thermal Tables tab promised that the points are sorted by temperature when the file is saved, but an unsorted table was saved in a mixed-up order. Results were not affected: gds2palace sorts the points when it reads them.

**Create Model: a target directory just typed was ignored.** When you typed a target directory and pressed Create Model, Preview or Ctrl+S right away, setupEM went back to the old directory without a message, and the model was written there. Typed text is now always used, also for the model name. The same in setupThermal. If the directory does not exist, a message says so.

**A new export from KLayout while its settings file is open.** When you exported the layout again with the `.simcfg` or `.tsimcfg` still open in setupEM or setupThermal, the window kept the old ports or heat sources. Save wrote them over the new ones, and Create Model used them with the new layout. Now a bar says that the file was changed, with a button to take over the ports, heat sources and layout settings; your other settings stay. Save, Preview and Create Model ask first. If the new export has port walls at other sides, the bar says so: you set them on the Mesh tab.

**"Update from it" keeps what was just typed.** When a script was edited in place and you typed a value, then pressed the button to take ports and layout settings from the settings file, the value went back to the old one.

**A settings file for another simulator is not opened.** A `.simcfg` can name a simulator that setupEM doesn't have, for example openEMS. setupEM opened it as a Palace model; now it says so instead.

# What's New - December 19, 2026 (setupEM 0.27.0)

Needs gds2palace 0.17.1 or newer (it makes the Touchstone files, with the two fixes for ports of unequal size or impedance).

## Changed

**Only stackups for 300 µm chip height, other heights with a stackup override.** IHP delivers chips with a total height of 300 µm by default. setupEM now comes with four stackups, all for this height and the same files as in gds2palace 0.17.0: `SG13G2_FEM_300um.xml`, `SG13G2_FEM_300um_passi3D.xml` (conformal passivation), `SG13CMOS5L_300um.xml` and `IntM4TM2_FEM_300um.xml`. The files for other heights and the legacy files are no longer offered.

**For another chip height**, choose the 300 µm file and enter the height in µm as override value of `total_thickness`, in **Override stackup Variables** on the **Input Files** tab:

| File before | File now | Override `total_thickness` |
|---|---|---:|
| `SG13G2_FEM_200um.xml` | `SG13G2_FEM_300um.xml` | 200 |
| `SG13G2_FEM_200um_passi3D.xml` | `SG13G2_FEM_300um_passi3D.xml` | 200 |
| `SG13CMOS5L_200um.xml` | `SG13CMOS5L_300um.xml` | 200 |
| `IntM4TM2_FEM_250um.xml` | `IntM4TM2_FEM_300um.xml` | 250 |
| `SG13G2_200um.xml` (legacy) | `SG13G2_FEM_300um.xml` | 200 |
| `SG13G2_100um.xml` (legacy) | `SG13G2_FEM_300um.xml` | 100 |
| `SG13G2_nosub.xml` (legacy) | `SG13G2_FEM_300um.xml` | 25 |

- **SG13G2:** the air layer above the chip is now 300 µm thick, it was 200 µm. Override `air_thickness` with 200 too if you want exactly the old model.
- **Legacy files:** the new files differ from them in a few more details, see [the list in gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/XML_stackup/latest/IHP/README.md#legacy-files-and-their-replacement).

**Saved projects keep working, with the same results.** The files that earlier versions had are now in the subfolder `data/previous`. When a settings file or model script uses one of them, setupEM finds it there when you open it, and says so in the log. Use them only for existing models.

**A model script that you run directly with Python**, without setupEM, still has the old path and stops with an error that the stackup file is not found. Open the script in setupEM and create the model again, or change the path in the script.

**Correction for via array cross section is enabled by default**, for a new model and for a settings file without the setting, such as the `.simcfg` of a KLayout EM export. A merged via array now conducts like the real array, not like a solid block: the IHP stackups give a via's conductivity from the resistance of one via, so without the correction a merged array has a few times too little resistance. A settings file with its own value keeps it, and a model script without the setting is imported with the correction disabled, as gds2palace runs it.

**When a smaller solver tolerance helps.** The User's Guide and the tooltip of **Solver tolerance** in **Preferences > Palace** say when a value below 1e-6 is worth its run time (the small loss of short lines with a coarse skin-layer mesh, a lowest frequency point that the adaptive sweep did not reproduce), and that it applies to every project. The default stays 1e-6.

## Fixes

**Elmer results: S21 and S12 differed for ports of unequal size.** With ports of different width, length or impedance, the transmission in an Elmer result was too large in one direction and too small in the other, e.g. by 17 % and 15 % for the two via ports of gds2palace's MIM capacitor example. The conversion to Touchstone files now corrects this, and Elmer and Palace give the same S-parameters there. Results with ports of the same size and impedance don't change. A model solved before must be converted again to get the corrected files. See "Ports of unequal size or impedance" in gds2palace's [EM model limitations with Elmer](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/EM_model_limitations_Elmer.md).

**Ports of unequal impedance: `_dc` and `_deembedded` files were not written.** When the ports of a model didn't all have the same impedance, e.g. 50 Ω and 100 Ω, the conversion to Touchstone files wrote the main file and then stopped with a Python error. The `_dc` and `_deembedded` files are now written, with one impedance per port in the option line, as the main file always had it. Files of models with one port impedance don't change.

**Stackup Editor, import from ADS (`*.subst`): vias connect to sheet layers.** A layer with a material in Ohm/square, such as the MIM plate, is imported as a sheet without thickness. The via on it (Vmim) started above the sheet, by the thickness given in ADS, so the two were not connected. Such a via now starts at the sheet. If you imported a stackup with such layers before, import it again or correct Zmin of these vias.

**Stackup Editor, import from ADS: the same names on every import.** The importer removes a name ending that many layers share, such as `_SG25H5Cu`. When two endings were equally common, it picked one at random, so a layer could have another name after the next import.

**Import from \*.py model never starts an openEMS simulation.** A script that calls `runOpenEMS()` without importing openEMS itself was not recognised as an openEMS script. With gds2openEMS installed in the same Python environment, the import ran its simulation, for up to 60 s.

**Special characters in a model script.** On Windows, importing a script with, for example, a typographic quote in a comment could stop with an error.

# What's New - December 14, 2026 (setupEM 0.26.0)

## Changed

**Via arrays are merged at 2 µm spacing by default** (was 0.5 µm), for a new model and for a settings file without the setting. A model or settings file that has its own value keeps it, and so does a default you set in **Preferences**.

## Fixes

**Model script from a settings file without the input file settings.** A script written from a settings file that has no via merge distance, no Preprocess GDSII and no stackup variables, such as the `.simcfg` of a KLayout EM export, stopped with a `KeyError` when it ran. The script now gets the values setupEM itself gives such a file. This is for scripts written without the window, e.g. by an AI agent with `setupEM.script_writer`.

# What's New - December 13, 2026 (setupEM 0.25.0)

Needs gds2palace 0.16.0 or newer (for the thermal map of an assembly of dies).

## New

**setupThermal: Show results.** A model that was simulated earlier opens with an empty log. The new **Show results** button on the Create Model tab writes the results summary and the temperature per heat source of the last run into the log again. It reads the result files only and leaves `<model>_temperatures.csv` as it is.

**setupThermal, Layout Preview: powers with a prefix.** The labels of the heat sources and the list of sources show the power as `5.95 mW` or `82.5 µW`, with three digits, instead of `0.00595186 W` or `8.25256e-05 W`.

**Assemblies split at the bumps.** chiplet_xml_composer's **Split at the bumps** writes the chips of an assembly as pieces of one set: the interposer and each die, cut at half bump height, joined at the signal bumps. setupEM opens the set like a split region: one **Start Simulation** runs both pieces and joins their results. Each piece keeps its own stackup; the other settings are the same for both.

**Field viewer: a detail in a screenshot.** From the command line, `--focus X Y Z` (µm) puts that point in the middle of the picture and `--zoom 3` magnifies three times, after the view is fitted to the model. Both only with `--screenshot`; in the window, zoom and move with the mouse.

## Fixes

**setupThermal: a thermal map it cannot read.** The heat sources lost their device names without a word when gds2palace refused the thermal map, e.g. the merged map of an assembly of dies from chiplet_xml_composer, which needs a newer gds2palace. The status bar now says why.

# What's New - December 11, 2026 (setupEM 0.24.0)

## New

**Stackup of the IntM4TM2 interposer.** The bundled stackups include **IntM4TM2_FEM_250um.xml**, for EM and thermal simulation of IHP's interposer, the same file as in gds2palace 0.15.0. It needs gds2palace 0.13.0 or newer.

**Field viewer: color schemes.** Right-click the 3D view, **Color Scheme**: besides the default of each field, Plasma (blue to yellow) and Hot (black, red, yellow, white), e.g. for temperature plots. From the command line: `--color-scheme plasma` or `hot`.


## Fixes

**Stackup preview: metal at the edge of a dielectric.** A metal that ends at the top of its dielectric is drawn up to that edge. In flip-chip stackups it could stick out into the next dielectric, with a red "-0µm" label. Metal on top of the uppermost dielectric or below the lowest one (circuit board, backside metal) now has its own place outside; the one below was missing before.

# What's New - December 10, 2026 (setupEM 0.23.0)

Needs gds2palace 0.14.0 or newer.

## New

**setupThermal: coarse device models.** The new choice **Device heat sources** on the Mesh tab: **coarse** replaces each transistor of a KLayout thermal export by its footprint, so that a whole chip can be meshed coarsely, and the device table adds the device temperature from a correction (needs gds2palace 0.14.0). Resistors stay detailed, and heated ones get a finer mesh of their own (an eighth of their width, under **Advanced...**). See "[Mesh tab (setupThermal)](setupEM_userguide.md#mesh-tab-setupthermal)" in the User's Guide.

## Changed

**Bundled IHP stackups:** the thermal-only layer `EMITTER_CONTACT` (GDS 322) is gone from the SG13G2 stackups. It was a copy of `Cont`; the KLayout plug-in's thermal export (0.7.0 and newer) draws an npn13G2's emitter windows on `Cont` instead, and the thermal model is the same. A thermal export made before has its emitter windows on GDS 322: export it again, or keep the stackup it was made with. gds2palace warns when a model's stackup doesn't have the layer of the emitter windows.

**Stackup preview: labels keep clear of vias.** A via box that passes a row of layers no longer covers their labels: the label moves next to the box, or is shortened (first the layer number, then the name). A via's own label stays inside its box where it would run into another label. What is cut is in the tooltip. A drawn dielectric with the same height range as a metal (field oxide at the level of Activ) is shown beside that metal in its row, not as a box on top of it. This tidies the zone between Metal1 and Activ, where contacts pass the resistor sheets and the thermal layers.

**Field viewer: shorter layer list.** In the right-click list of the Z clip slider, bodies at the same height now share one entry: the parts of a layer with different via fill factors (Via1_x1.00, Via1_x0.44, ...) appear once as Via1, and the heat sources are counted per device type, e.g. "Activ + heat sources: 24 × npn13G2". A whole chip's list gets much shorter (89 entries to 23 in a test chip).

**Stackup preview: more decimals.** Permittivity is shown with up to 2 decimals (3.95 instead of 4.0), the conductivity of a dielectric with up to 3 decimals (0.025 for high-resistivity silicon instead of 0.0), thicknesses and distances between layers with up to 4 decimals (0.6763µm instead of 0.676µm), without trailing zeros. The labels left of the metals have more room, so they are no longer cut off.

## Fixes

**Temperature per device with several Elmer processes.** The device table read the temperatures from one result file, which with several processes held only part of the model. With a gds2palace that writes `thermal_sources.dat`, they now come from that file, for the whole model.


# What's New - December 7, 2026 (setupEM 0.22.1)

## Changed

**Simplify GDS stores the fill factor of merged vias.** setupEM now needs gds_prepare_for_EM 1.10.0 or newer. Simplify GDS writes each merged via polygon's fill factor into the GDSII file, and gds2palace 0.13.3 and newer uses it for `fill_factor_correction`, so merged vias no longer overstate the via conductance. Along 45° metal edges, merged vias now follow the edge instead of ending in a staircase.

# What's New - December 7, 2026 (setupEM 0.22.0)

## New

**Result Viewer: feed lines at port walls.** For results of models with port walls, the new display mode **Feed lines** plots the line impedance, effective permittivity and loss of the feed line at each port wall over frequency, as the port calibration found them. If the calibration reports a problem, the viewer now shows "Calibration doubtful" in red, in every view. See "[Feed lines at port walls](setupEM_userguide.md#feed-lines-at-port-walls)" in the User's Guide.

## Fixes

**Relative paths in a settings file.** A GDSII file or stackup that a `.simcfg` / `.tsimcfg` names with a relative path containing a folder (`../../../SG13G2_FEM_200um.xml`, several model folders sharing one stackup) was looked for from the folder setupEM was started in. Started elsewhere, setupEM fell back to the stackup that ships with gds2palace, with only a note in the log. Such paths are now taken from the settings file's folder, and Save, Save Config and Create Model write them relative again. The same holds for a split region's files and for `python -m setupEM.thermal_results`, which now runs from any folder. ([#75](https://github.com/VolkerMuehlhaus/setupEM/issues/75))

**Crash on exit after File > Preferences.** With PySide6 6.12, setupEM could end with a segmentation fault or "corrupted double-linked list" when it was closed after the Preferences dialog had been opened, also when the dialog was only cancelled. The dialog stayed a child of the main window until the program ended. It is now deleted when it closes.

# What's New - December 1 to 5, 2026 (setupEM 0.21.1)

Needs gds2palace 0.13.2 or newer.

## New

**Check the solver installation.** setupEM: **Simulator > Check Solver Installation** checks the selected solver; setupThermal: **Tools > Check Elmer Installation**. Each solves small test models and compares them with stored values, and ends with "Palace is ready" / "Elmer is ready" or what failed. Palace: a thru line with `run_palace` and `combine_snp`, in WSL on Windows; without Palace on Linux, a button installs it without sudo from the pip package palace-solver, on Windows it points to the Windows installer. Elmer: a thermal model and (setupEM) an EM model with ElmerGrid and ElmerSolver, also on 2 MPI processes; it names an Elmer build without MUMPS, which Elmer EM models need. Needs gds2palace 0.13.2.

**Stackup Editor: date of the last change.** On every save, the editor adds the date as the last line of the file description ("Last changed: YYYY-MM-DD"). setupEM and setupThermal show it with the description below the stackup file name. The date is not part of the editable description text.

**Bundled IHP stackups:** the SG13G2 stackups have a new thermal-only layer, `EMITTER_CONTACT` (GDS 322), for the direct connection of an npn13G2's emitter to Metal1 (drawn by the KLayout plug-in's thermal export). EM models are unchanged. All bundled IHP stackups show the date of their last change.

## Changed

**RAM estimate for AMR updated to Palace 0.19 and 0.20.** The estimate next to **AMR maximum DOF** came from older Palace runs and was about twice the peak RAM that Palace 0.20 needs. It now comes from 207 runs with Palace 0.19 and 0.20 and has its own numbers for order 1, 2 and 3: typical for Palace 0.20, up to the value for Palace 0.19, which needs about 1.6 times as much (the version of the pip package palace-solver). At the default 2 million DOF and order 2: about 18 GB, up to 32 GB (before: 38 GB, up to 50 GB). The memory stop warning uses the upper value.

## Fixes

**Memory display and memory limit with every Palace build.** The memory on the status line and the "Stop Palace if memory exceeds" limit only found Palace's own x86 build (`palace-x86_64`). With the pip package palace-solver (`palace-real`) or Palace on ARM, the memory showed n/a and the limit never stopped Palace. Under WSL, the limit's fallback that stops `run_palace` when no Palace process is found never ran. The `combine_snp` in `scripts` uses the installed gds2palace for models older than gds2palace 0.10.0.

**Layout preview: reference plane labels.** With a reference plane shift as long as the uniform feed, the labels of the reference plane and of the feed end were drawn on top of each other (xmax, ymax). Now one label names both lines ("= end of uniform feed"), and the labels of xmin and xmax no longer run into each other.

**Layout preview: ports on a moved port wall.** With an extension, the ports are now drawn on the moved port wall, where the model has them; the drawn ports at the layout edge are dimmed. The reference plane shift still counts from the layout edge.

# What's New - November 23 to 29, 2026 (setupEM 0.20.0 and 0.21.0)

Needs gds2palace 0.13.0 or newer.

## New

**Stackup Editor: overlapping materials.** New optional Priority column on the Dielectric Stack and Layers tabs: where materials overlap, the higher Priority wins.

**Stackup Editor: different thermal conductivity lateral and vertical.** The **…** button in the Thermal Conductivity cell opens a dialog for a lateral and a vertical value. setupThermal's stackup preview shows both.

**Limits for stackup variables.** On the Variables tab, a variable can get a minimum and maximum or a list of allowed values, and a description. The override grid on the Input Files tab shows these limits, and offers a list as a dropdown.

**Stackup Editor: datatype per layer.** New optional Datatype column on the Layers tab: the GDS datatype a layer is read from, so that two layers can share one GDS layer number. The Input Files tab says which layers take their datatype from the stackup.

**Stackup preview: overlapping materials.** Two dielectrics that overlap with different Priority, e.g. mold compound over a die, now show their Priority in the preview, and their tooltips say which one keeps the overlap. The one that reaches higher is drawn above, and a layer in the overlap is drawn once instead of in both.

**Field viewer: arrow length.** The Scaled checkbox next to Show arrows is now a dropdown: **Fixed** (all arrows the same length, direction only; the new default), **Scaled** (length follows the field strength, as before) and **Log 2 / 3 / 4 decades** (log scale; weaker arrows are hidden). By default the arrows are smaller, and there are more of them. Command line: `--arrow-length fixed|scaled|log2|log3|log4`.

**setupThermal: heat flux and temperature gradient.** New checkbox on the Mesh tab, Result output: Heat flux and temperature gradient (needs gds2palace 0.13.0). The field viewer then shows `temperature flux` (W/m²) and `temperature grad` (K/m) as arrows, with their units in the legend.

**setupThermal: heat flow per boundary.** The results summary lists the heat that leaves the model through each constant-temperature boundary, in W and as a share of the input power (needs gds2palace 0.13.0). It shows where the heat goes, not whether the mesh is fine enough.

**Field viewer: clip at a layer.** For thermal results, right-click the Z clip slider for a list of the model's layers and pick the one to cut through. The position line names the layer the plane is in, e.g. "in TopMetal1 (50 %)".

## Fixes

- Field viewer: with the clip plane right next to a thin layer, the cut face showed triangular artefacts. A constant-temperature boundary on the backside could show as a hole in the model's bottom face.
- Saving a stackup no longer sets its format version back to an older one.
- Saving a stackup: a comment in the Layers section stays in front of its layer when the layers are sorted. Before, all comments moved to the top of the section.
- Saving a stackup: the comment about format 3.2 names the features the file uses, e.g. only the limits of variables. Before, it always named thermal conductivity per direction and Priority. The file now ends with a newline.
- Stackup layers with a Datatype: Simplify GDS now simplifies them, on their datatype only (before, they were left out without a message), and "Exclude layers" also takes layer/datatype, e.g. `68/20`. The layout preview counts their polygons for its large-layout warning and shows them as `68/20` in tooltips. Needs gds_prepare_for_EM 1.9.0.
- Bundled SG13G2 stackups: the same files as in gds2palace again (`total_thickness` has a minimum of 25 µm).
- setupThermal stackup preview: metals and vias with a temperature-dependent thermal conductivity table (e.g. Activ) are labelled κ=table, like dielectrics, instead of κ=0.0.
- setupThermal: two heat sources or boundaries on the same GDSII layer are now refused with a message that names the two rows. Before, the model was built with only one of them. Create Model also stops when a tab reports invalid input, instead of building the model from the part that could be read.
- setupThermal: the temperature per heat source (the table after a run and the temperatures CSV) now also works for models with prism elements instead of tetrahedra. Before, it showed no heat source temperatures for such a model.
- Thermal results: with the heat flux output on, the results summary and the field viewer could take `temperature flux` for the temperature.
- Field viewer: no more VTK deprecation warning in the console each time a result is loaded (VTK 9.6 and newer).

# What's New - November 22, 2026 (setupEM 0.19.1)

Needs gds2palace 0.12.0 or newer (`pip install` updates it).

## New

**Tube ports in the layout preview.** In gds2palace 0.12.0, a via port drawn as a box instead of a line is a tube port: the four side walls of the box as one port, for a port that stands for a real conductor such as a copper pillar. The layout preview draws it as four walls.

## Fixes

- Status line with Palace 0.19: it shows port and frequency progress again. With Palace 0.19 it stayed at "Port: n/a | Freq: ROM build" for the whole sweep.

# What's New - November 19, 2026 (setupEM 0.19.0)

Needs gds2palace 0.11 and gds_prepare_for_EM 1.8 or newer (`pip install` updates them).

## Changed behaviour

- Layouts are read with gdstk instead of gdspy, which is no longer maintained and could hang.
- The cell read when the Cellname box says "(default)" is now the top-level cell with the largest bounding box, never KLayout's `$$$CONTEXT_INFO$$$`. Before, it was the first top-level cell in the file. The box names that cell, e.g. "(default: T582_BEOL_D1_300u)".

## Fixes

- Tools > Simplify GDS: merged via rings and large via fields are complete now (they came out cut open), circuit blocks wired with paths are no longer deleted as seal rings, and large layouts are much faster.

# What's New - November 16, 2026 (setupEM 0.18.4)

## Fixes

- File > Save (Ctrl+S) saves the settings file you opened. In a model opened from a `.simcfg`, e.g. the KLayout plug-in's export, Ctrl+S did nothing, and changes were lost without a question when setupEM was closed. Now Ctrl+S saves into that file, and closing setupEM, opening another file or File > New asks whether to save the changes.

# What's New - November 15, 2026 (setupEM 0.18.3)

Needs gds2palace 0.10.7 or newer (`pip install` updates it).

## Changed behaviour

- Sweep from 0 Hz with a very fine mesh: with start frequency 0, two low frequency points are simulated instead of 0 Hz, normally 10 and 20 MHz. With a mesh finer than 0.5 µm they are now higher (e.g. 25 and 50 MHz at 0.2 µm), because Palace could fail at 10 MHz on such a fine mesh. Nothing to set in setupEM.
- `CITATION.cff` and a "How to cite" section in the README; GitHub's **Cite this repository** button gives APA and BibTeX entries.

## Fixes

- Results from 0 Hz: the `_dc` Touchstone file keeps all simulated frequency points and only adds the 0 Hz point in front. Before, the simulated points were replaced by interpolated values on a uniform frequency grid.
- Port walls: R and Q at low frequency are now right for models with a reference plane shift or a port wall extension.

# What's New - November 13, 2026 (setupEM 0.18.2)

## Changed behaviour

- Ports and thermal objects: Return in a text field applies the settings to the selected row, like the Apply button.
- A script from File > Export runs on Linux without a display (ssh, container, batch job). Before, it stopped with "Can't open display". `combine_snp` has `--help` and `--version`.

## Fixes

Scripts used on two machines (e.g. Windows and Linux):
- A model script edited in place can have the other machine's path to its GDS file. When setupEM finds the file in the script's folder instead, the script is now saved with that path. Before, the model was still made from the old path.
- On Linux, a Windows path with a drive letter (`D:/...`) is no longer taken as relative to the script's folder. A stackup that is not found is taken from the stackups that ship with gds2palace, if one has that name.

# What's New - November 11, 2026 (setupEM 0.18.1)

## Changed behaviour

- `--help` and `--version` of `setupEM`, `setupThermal`, `stackupEditor`, `resultViewer` and `fieldViewer` work without a display, and so does `fieldViewer --screenshot`.
- A file given on the command line that does not exist ends with a message and exit code 2 instead of an empty window.
- Loading a settings file no longer shows a "Loaded" box; the log says what was loaded.
- Opening a `.simcfg` continues with its model script only when the two belong together, and asks only when their settings differ. The new options `--continue-with-script` and `--start-from-config` answer that question on the command line.

## Fixes

- `setupEM -simcfg <file>` opens a settings file of an Elmer model in Elmer mode.
- Split regions: when a side of the region was made a port wall in setupEM after the export, the pieces had a plain PEC wall there, which shorted the ports on that edge. The joined result and the full check model were both wrong. Needs gds2palace 0.10.1.

# What's New - November 10, 2026 (setupEM 0.18.0)

Needs gds2palace 0.10.0 or newer.

## New

**Port walls: calibrated ports at the layout edge.**
- **Mesh and Boundaries > Advanced...** offers **Port wall** for each side: a PEC wall at the layout edge, which is the ground of the ports there. These ports are then removed from the result by calibration.
- The Ports tab has a **De-embedding** column and a **Port walls** group. **Check port walls** reads the layout without meshing and lists, per port wall, its ports, the valid frequency range and any warnings.
- **Reference plane shift** moves the reference plane into the layout, and **Extension (µm)** moves a port wall outward.
- The layout preview shows the simulation box, the port walls and the reference planes.

**Split regions.** A `.simcfg` from the KLayout plug-in's Export All of a split region (several EM region boxes) opens as a set of pieces.
- The Models list shows the pieces. Frequencies, mesh, solver and boundaries are set once for the whole region; a piece can have its own mesh settings.
- Start Simulation runs the pieces one after another and joins their results into one S-parameter file of the whole region. A piece that has not changed since its last run is not simulated again.
- View S-Parameters and Model Fit use the joined result.

**De-embedded results shown.** View S-Parameters opens the raw result together with its `_deembedded` result. Model Fit uses the de-embedded result of a model with port walls.

**Dielectric oversize per side** (xmin, xmax, ymin, ymax): with **Advanced...** next to **Boundary conditions** in setupEM, and next to the oversize in setupThermal.

## Changed behaviour

- The bundled IHP stackups have the heat source target layers `HEAT_TRANSISTOR` and `HEAT_RESISTOR`, for thermal models. EM models are unchanged.
- setupEM and setupThermal remember the window's size and position.
- The calibration standards of a port wall are no longer listed as models of their own on the Create Model tab.

# What's New - November 5, 2026 (setupEM 0.17.0)

## New

**setupThermal works with the thermal export of the KLayout plug-in klayout_em_export**, which makes one heat source per transistor and resistor, with the schematic instance names from LVS.
- **Load powers...** below the Thermal Sources + Boundaries list sets the powers from a file of your circuit simulation, by instance name.
- The list names the device of each heat source (instance and pcell).
- **Temperature per device:** after a run, the log lists the average and peak temperature of each heat source, and `<model>_temperatures.csv` has the same per instance. Command line: `python -m setupEM.thermal_results <model>.tsimcfg`.

## Changed behaviour

- Create Model also writes the settings file, `<model>.simcfg` / `<model>.tsimcfg`, next to the model script, so that a layout tool's next export keeps your settings.
- Create Model refuses a constant-temperature boundary without a target layer, such as the export's placeholder on the region outline.
- The Mesh tab's "Mesh refinement at metal edges" is now **"Mesh size at heat sources"** in setupThermal, which is what it sets in a thermal model.

## Fixes

- ElmerSolver no longer hangs at start on a Linux desktop where an X display does not accept connections ("Authorization required, but no authorization protocol specified").

# What's New - October 31, 2026 (setupEM 0.16.0)

Needs gds2palace 0.9.3 or newer: several shapes on one port layer (e.g. a transistor terminal on several fingers) make one port with several elements.

## New

**After a new export from the layout tool.** A layout tool such as the KLayout plug-in klayout_em_export writes the GDSII file and a `.simcfg` again when the layout changes. setupEM now takes only the ports, GDSII file, stackup, cell and purpose from that `.simcfg`, and keeps all your other settings from the model script. It asks whether to continue with the script or to start from the config, and it points out a newer `.simcfg` while you edit a script.

## Changed behaviour

- Load Config, Import from \*.py model and Edit \*.py model in place start in the folder of the model you are working on.

## Fixes

- On Linux with GNOME (Wayland), the mouse cursor no longer keeps spinning for about 10 seconds after setupEM starts.
- Via ports with direction `-Z` keep their from and to layers when a `.simcfg` is loaded.
- An incomplete port, e.g. from a `.simcfg` written by another tool, gives a warning in the Ports tab instead of closing setupEM.
- Touchstone output (`combine_snp`): fixes for results after an interrupted Palace run, model names that contain a dot, and ports with several elements.

# What's New - October 29, 2026

## New

**File > Edit \*.py model in place** (setupEM and setupThermal): edits a gds2palace model script directly, e.g. one from the gds2palace MCP server, an example or your own code. Only the values you change are written; the script's loops, comments and custom code stay. A script that builds several models lists them on the Create Model tab.

## Changed behaviour

- File > Import from \*.py model now also gets the values and ports that a script computes, e.g. ports made in a loop. It runs the script up to the point where the model would be built, without meshing.
- File menu: one **Open Recent** submenu instead of three. **Load Default Config** and **Save as Default Config** are removed: set the defaults for new models in **File > Preferences**.
- Import and edit in place read a stackup given as `utilities.get_stackup_path("SG13G2_FEM_200um.xml")`, the way the gds2palace MCP server writes it (needs gds2palace 0.9.1 or later).

# What's New - October 21, 2026

**Tools > Simplify GDS:** the simplification code moved to gds_prepare_for_EM (module `gds_simplify_for_em`), where the gds2palace MCP server uses it too. setupEM now requires gds_prepare_for_EM 1.6.0 or later; `pip install --upgrade setupEM` updates it.

Fix: with **Merge via arrays** (and no fill removal or merging per layer), the simplified file still contained the original subcells as extra top-level cells. Without a cell name, gds2palace reads the first top-level cell, which could be one of them, e.g. a pad cell instead of the design. These left-over cells are now removed.



# What's New - October 19, 2026

**Stackup Editor, ADS Momentum (*.ltd) import:** metals with an EXPAND thickness operation now make the dielectric next to them thicker, as in ADS, instead of reaching into the dielectric below. Before, a thick EXPAND DOWN metal (e.g. MET1/MET2 in a GaAs stackup) overlapped the layers underneath it, and a via could end up with zero height. Files where long lines are wrapped or END_... markers follow the last entry on the same line now import too; before, they failed with "No usable dielectric slabs".



# What's New - October 18, 2026

**Touchstone files with different port impedances:** the option line of the combined `.sNp` file now has one Z0 per port, in port order. Before, ports with the same Z0 as port 1 were left out.



# What's New - October 17, 2026

**Conductor model** replaces **Conductor meshing** on the Mesh and Boundaries tab (Palace only), with a third choice: **Surface impedance** (default, as before), **Solve inside (volume mesh)** and the new **Solve inside + skin layers**, which adds thin layers along the conductor faces for accurate Q and loss at high frequency. Generated model scripts now use `settings['conductor_model']` instead of `settings['filled_metals']`. Older projects and model scripts with `filled_metals` still load. setupEM now requires gds2palace 0.9.0 or later; `pip install --upgrade setupEM` updates it.



# What's New - October 16, 2026

**Boundary conditions per side:** **Advanced...** next to **Boundary conditions** on the Mesh and Boundaries tab opens a table with the six sides of the simulation box. Each side can have its own boundary condition (**Absorbing**, **PEC** or **PMC**) and air layer thickness; a blank entry uses the value from the tab. For example, **PEC** at zmin with 0 µm air models a backside ground plane at the box boundary. This replaces the "same on all sides / different per side" choice for the air layer, which now lives in the same table.

Loading a model with different boundary conditions per side no longer changes it to one condition for all sides: before, a single **PEC** side turned all six sides into PEC.

**Stackup Editor:** while the stackup has errors, the cross-section preview can't be redrawn and keeps the last valid drawing. It is now marked as not up to date: dimmed, crossed by a thin red line, with a banner above it. **Show errors** in the banner opens the editor's XML Preview tab, which lists the errors. The status line now points there too, instead of to Save.



# What's New - October 12, 2026

**3D Field Viewer: value markers.** Check **Probe** in the View box (or press **P**), then click the model to place a numbered marker with the field value at that exact point. Clicking works from any angle, on the full model, the clipped solid, its cut face or the **2D plane only** section; dragging still rotates. Markers are drawn on top of the model, so a marker on a buried body stays visible. A **Markers** list opens beside the view with the marker number, value and x / y / z in µm, plus **Remove**, **Clear** and **Copy** (tab-separated, for spreadsheets). For Elmer thermal temperatures, a dropdown switches the list and labels between **K**, **°C** and **ΔT** (rise above the lowest temperature in the model, in K). Right-click the model for **Jump to Maximum in Cut Plane** (with the clip plane on), **Jump to Maximum on Surface of Body N** (the outer surface of the body you clicked, e.g. the chip; results without body IDs use the whole shown surface), **Add Marker Here**, **Remove Marker N** and **Clear Markers**. Markers are updated when you change the field, result file or cycle; markers outside the new model are removed. Ported from EMStudio's field viewer.

**3D Field Viewer: keys.** With the 3D view focused: **R / F / Home** reset camera, **I** isometric, **X / Y / Z** axis views (**Shift**: negative side), **+ / −** zoom, arrow keys pan, **O** parallel projection, **M** find max., **A** arrows on/off, **P** probe, **PgUp / PgDn** move the clip plane. VTK's own letter keys (e.g. **w** wireframe, **3** stereo, **q** / **e** which stopped the interactor) no longer do anything. The right-click menu now opens only on a click: a right-drag zooms without the menu popping up afterwards.

**3D Field Viewer:** the **Cycle** picker of a Palace field dump showed Palace's extra AMR error-indicator cycle as a frequency, e.g. "999 GHz (cycle 2)". It is now listed as "error indicator (cycle 2)". This happened when that cycle stores its Indicator/Rank values as point data. Dumps that store them as cell data were already listed as "geometry".

**3D Field Viewer:** running `field_viewer.py` / `fieldViewer` standalone with a window failed in Python environments that also have PyQt5 installed. Fixed.

**Port de-embedding in `scripts/combine_extend_snp.py` fixed** (the `_deembedded.sNp` and `_dc_deembedded.sNp` files): the negative inductance of all ports was put in series at port 1, and the other ports were not de-embedded. For a 3-port, port 1 got the sum of all three values. Now each port gets the value for its own port number; a port without geometry data in `port_information.json` is not de-embedded. The raw `.sNp` and the `_dc.sNp` files were not affected. Please run `combine_snp` again to create the de-embedded files again. The same bug was fixed in gds2palace, where Gianluca Simone and David Lurz (FAU) found it.



# What's New - October 8, 2026

**Loading the wrong kind of model:** setupEM and setupThermal now tell you when a file belongs to the other app. A `*.simcfg` file opened in setupThermal or a `*.tsimcfg` file opened in setupEM shows a message naming the app to use instead. An imported `*.py` model script that is a thermal model (`create_elmer_thermal`, heat sources) in setupEM, or an EM model (`create_palace`/`create_elmer`, ports) in setupThermal, asks for confirmation first; the default is not to import.



# What's New - October 7, 2026

**Layout Preview:** the bottom bar now shows the live cursor position (X/Y in um, GDS orientation). Press **M** to measure distances: click the start point, move the mouse to see the live distance, dx and dy, click the end point to fix it. The next click starts a new measurement, **M** or **Esc** leaves measure mode. Dragging still pans while measuring. The mouse pointer is now an arrow (a crosshair in measure mode) instead of a hand while no button is pressed, so the position is easier to identify.

**3D Field Viewer:** new **Scaled** checkbox next to **Show arrows**. When on, arrow length and color follow the field value, using the same colormap, linear or log scale, and Min/Max (or dB Range) as the legend. Arrows below the lower limit are hidden; the smallest visible arrow is never shorter than 15% of the longest. The arrow color swatch is not used while Scaled is on. The command line field viewer has a matching `--arrows-scaled` option.



# What's New - October 5, 2026

**Import Model** (*.py) with several GDS purposes (datatypes), e.g. `settings['purpose'] = [0, 35, 4]`, now works: the purpose field shows "0, 35, 4" and the model uses all three. Before, the field showed "(0, 35, 4)" and no datatype matched, so the layout preview and the model had no polygons on any layer. Models with a single purpose were not affected. A single number in the script (`settings['purpose'] = 0`) is now also read as `[0]`.



# What's New - October 2, 2026

**3D Field Viewer:** with **Log color scale**, a **Range** dropdown (-10, -20 ... -70 dB below Max) replaces the Min field; the default is -70 dB. dB means 20·log10 for E and B fields and 10·log10 for power-like arrays such as S or the energy densities. Switching to another result file or cycle now keeps the selected field (if the new data has it; a field you picked comes back as soon as it is available again) and keeps the camera view, zoom and clip position if the new mesh has the same bounding box, e.g. another AMR iteration or the matching "boundary" file. Only a file with different bounds resets the view.

**Tools > Simplify GDS...** has a new step **Merge via arrays** (default off), with a merge distance (default: the via array merge distance from Preferences). Vias closer than this distance are merged into one shape, but only if they connect the same metal shapes above and below, so merging never shorts different metal shapes. The via layers and the metal layers above and below them come from the loaded XML stackup. Vias without metal above or below are kept unchanged. Merged vias in the file are treated as solid metal in the model: fill factor correction needs the original vias, which are then no longer in the file. For accurate via resistance, merge vias in the model instead (via array merge distance > 0 with fill factor correction). gds2palace prints a note when fill factor correction is on and the vias in the file seem to be merged already. Requires gds_prepare_for_EM v1.3.0 or later.

The via array merging of the models themselves (gds2palace `merge_polygon_size`) no longer shorts different metal shapes either, with gds2palace v0.8.1 or later.



# What's New - September 30, 2026

The **Adaptive mesh refinement (AMR)** group on the Mesh and Boundaries tab is now called **Solver & Adaptive Mesh Refinement (AMR)** and has a new Palace linear solver setting, shown with **Show advanced configuration** = **Yes**. 

**Complex coarse solve** (default **Yes** for every model, set in **Preferences > Palace**) lets Palace's direct coarse solver factorize the full complex system instead of only its real part. With **No** (Palace's own default), some models don't converge at some frequencies and get wrong S-parameters there: a D-band line failed at 170 GHz, and an inductor failed at 2.4 GHz with 1.1 nH instead of 2.5 nH, while it converged at 0.1 and 10 GHz. With **Yes** both converged in 1-31 iterations and ran 3.5-6x faster. Models that already converge give identical results in about the same or less time. The cost is peak RAM, depending on the model 1.0-1.6x at order 2 and 1.5-1.9x at order 1; the AMR RAM estimate includes this. 

**Maximum solver iterations** (400) and **Solver tolerance** (1e-6) can now be changed too, in **Preferences > Palace**. These settings require gds2palace v0.8.0 or later and are hidden with an older version. setupEM module installation now requires gds2palace v0.8.0 or later, which also restores the dielectric loss tangent in Palace models that had been deleted by mistake.

**Conformal AMR (experimental)** is a new advanced setting in the **Solver & Adaptive Mesh Refinement (AMR)** group (default **No**, set in **Preferences > Palace**). With AMR iterations > 0, it switches Palace from its default nonconformal (hanging-node) mesh refinement to conformal refinement (gds2palace `settings['adaptive_mesh_conformal']`). In the test cases so far it converged in fewer AMR iterations (D-band balun: 2 iterations instead of 4, in half the time), but the mesh cell count grows faster per iteration.

setupEM now warns when Palace's linear solver does **not converge**: Palace carries on and writes S-parameters for that frequency anyway, but they are unreliable. Each case gets a ⚠ warning in the Log panel with its frequency, and all of them are listed again at the end of the run.

# What's New - September 29, 2026

The built-in **3D field viewer** now shows frequencies instead of bare numbers: the **Cycle** picker of a multi-frequency Palace field dump lists e.g. "6 GHz (cycle 1)", and Palace's extra error-indicator dump is listed as "geometry" right away. For Elmer (EM), each result file in the **Result File** picker shows its frequency, e.g. "fields_t0002.vtu - 7.5 GHz". The cycle number is kept in the label, so it still matches `field_viewer.py --cycle <N>`.

# What's New - September 26, 2026

**Result Viewer**: new frequency **Marker** that reads out all curves at the same frequency, shown on the plots and in a table below. Set it by clicking a plot, typing a frequency or using the Left/Right arrow keys; right-click a plot to jump to the (next) min/max.

The **AMR maximum DOF** setting now shows an estimate of the RAM that Palace will need at that mesh size, both on the Mesh tab and in Preferences > Palace. The estimate is based on existing Palace results (about 12 GB per million DOF, up to 15 GB). On the Mesh tab, it turns into a warning when the worst case exceeds the **"Stop Palace if memory exceeds"** limit.

**Stackup Preview**: three or more layers at the same height (e.g. resistor sheets on top of Activ) are now drawn side by side instead of on top of each other, via labels sit near the upper end of the via, and sheet resistance labels show the correct unit (e.g. RHIGH: Rs=1360 Ω, was shown as 1360000 mΩ).

The bundled stackup files now include the latest parameterized gds2palace stackups for EM and thermal simulation: **SG13G2_FEM_200um.xml**, **SG13G2_FEM_200um_passi3D.xml** (conformal passivation around TopMetal2) and **SG13CMOS5L_200um.xml**. Chip and air height can be changed with the **Override stackup Variables** table. The previous SG13G2_100um.xml, SG13G2_200um.xml and SG13G2_nosub.xml are still included, so existing models keep working.

# What's New - September 25, 2026

Added a **Correction for via array cross section** option on the Input Files tab, below via array merging, in setupEM (Palace and Elmer) and setupThermal. Merging fills the gaps between vias with via material, which overestimates the conductivity of a via array; when enabled, the conductivity of each merged via polygon (heat conductivity for thermal models) is multiplied by its fill factor (original via area / merged polygon area). This option requires gds2palace v0.7.0 or later and is hidden with an older version, which would silently ignore it.  

# What's New - September 22-24, 2026

Added a **Conductor meshing** option (Palace only) on the Mesh and Boundaries tab: **Surface impedance** (default, as before) or **Solve inside (volume mesh)**, which models conductors as solid bulk-conductivity volumes instead - more accurate at low frequency, at the cost of more RAM/simulation time and reduced accuracy at higher frequencies. This option requires gds2palace v0.6.0 or later, earlier version silently ignore this setting.  

Better display in **Stackup Preview**'s for metals/vias that push outside their base dieelectric.  

Palace's real memory usage is now measured directly from the running solver process(es) instead of parsed from its own log output, which could be inaccurate - this also makes the **"Stop Palace if memory exceeds"** kill switch more reliable.

The built-in **3D field viewer** can now switch between the results of a multi-frequency Palace field-dump ("fdump") run: a new **Cycle** picker appears whenever the loaded result file has more than one solved frequency, and `field_viewer.py --cycle <N>` selects one from the command line. Previously the viewer could only ever show one fixed cycle of such a file, with no way to see the others.

Added **File > New**, which resets setupEM/setupThermal to the same blank state as a freshly started application - useful for starting a new model without restarting the app.


# What's New - September 16-20, 2026

Fixed a native crash in the 3D field viewer that could occur when dragging the clip-plane position or opacity slider, especially on large/complex fields (mainly reported on Linux). The clip-plane, opacity, and arrow-size sliders now only update the view once you release the slider, rather than redrawing on every tick while dragging.

The Result File picker's entries are now labeled so files that share a name across different folders (e.g. per AMR iteration, per excitation) are no longer indistinguishable from each other. Adaptive mesh refinement's per-iteration copies are also hidden from the list by default, with an **Include AMR iterations** checkbox to show them, keeping the picker short for AMR runs.

Fixed an intermittent "Process error: the program could not be started" when clicking Preview, Create Mesh, or Start Simulation after a previous run left a now-deleted or otherwise stale working directory behind.

Fixed setupEM/setupThermal becoming unresponsive when loading a large, densely-arrayed GDS file. **Layout Preview** now warns (with a cancel option) if the selected layout has too many polygons to load smoothly. Separately, just browsing to such a file (or switching to the Ports/Thermal tab) no longer hangs while computing port/thermal-source layer hints.

# What's New - September 14, 2026

Added a built-in **3D field viewer**, an in-app alternative to launching external ParaView, for setupEM (Palace and Elmer-as-EM-solver) and setupThermal (Elmer thermal) field-dump results. It has a single, axis-aligned (X/Y/Z) clip plane with a **Find max.** button that jumps straight to the largest value of the current field along that axis, standard CAD/ParaView-style +/-X/Y/Z view buttons, plus opacity and mesh-edge overlay controls. For a vector array, **Show arrows** overlays direction arrows sized from an **Arrow size** slider, auto-scaled on a log magnitude scale so weak and strong regions both stay visible. When more than one equally-valid result file exists (e.g. Palace's "driven" field dump and its separate "driven_boundary" one), a picker lets you choose between them instead of guessing.

**View fields in Paraview...** and the previous separate **View fields (3D viewer)...** button are now one **View fields (...)...** button, whose label shows which viewer it opens. Choose **Built-in** (new default) or **ParaView** on the new **Preferences > Viewer** tab (renamed from **Create Model** in setupEM, which also still has the Model Fit/status-line toggles there). If ParaView is selected but not found on your system, setupEM/setupThermal fall back to the built-in viewer automatically, with a message in the Log panel explaining why.

Layout Preview now shows a via port's **effective centerline** when its drawn marker has finite size in both x and y: gds2palace's `add_ports()` collapses the shorter axis down to its minimum edge (not the true center, despite what the user guide says) when building the actual simulated port sheet, so this line makes that reduction visible before you run the simulation instead of it only showing up as a surprise in the results.

# What's New - September 8-12, 2026

Added two reserved stackup materials that need no `<Materials>` entry: `PEC` (ideal conductor, on conductor/via/sheet Layers) and `AIR` (built-in default dielectric, overridable).  

Added a **live solver-status line** below the log during a Palace run, showing MPI process count, estimated total memory, current port/frequency progress, and AMR iteration - updates as Palace's own console output streams in, without waiting for the run to finish. It clears when loading a different model/config file or creating a new mesh, instead of showing a previous run's stale data.

Added a **memory limit** for Palace runs (Preferences > Palace, "Stop Palace if memory exceeds", default 100 GB): if the solver's own reported memory usage crosses this, setupEM terminates it automatically and still runs S-parameter postprocessing on whatever results were already computed, instead of losing the whole run to an out-of-memory crash.

The **Result Viewer** can now show S-parameter results from a still-running (or crashed/stopped) multi-iteration AMR run, reading Palace's raw per-iteration output directly instead of waiting for the whole run to finish. 

Added a **Layout Preview** which can be accessed from Input Files tab or Tools menu, including display of port location and direction. Layout layers selected in Stackup Preview will be highlighted in Layout preview.

Added **Tools > Simplify GDS...** (setupEM and setupThermal), which removes floating (unconnected) metal fill and/or fills in small cutouts on the currently loaded GDS file, writing the result to a new GDS file. The metal layers it operates on come entirely from the currently loaded XML stackup. Defaults are configurable on a new Preferences > Simplify GDS tab. A **Compare in Layout Preview** button opens the original and simplified layouts side by side.  

**Layer numbers for port shapes** are now auto-detected when creating port configuration. Layer range is set in the Preferences dialog.

Added a **File > Preferences...** dialog (setupEM and setupThermal) for changing the built-in defaults of fields that were previously hardcoded. 

The **Cellname** dropdown now shows an explicit "(default)" entry instead of a blank one.



# What's New - September 1-6, 2026

The stackup cross-section preview (**Show stackup**, and the Stackup Editor's live preview) is now interactive: click a dielectric, metal, or via to see its name, material, and z-position/thickness in a flyout. In the Stackup Editor, clicking a shape also selects the matching row in the Dielectric Stack/Layers tables, and selecting a row highlights the matching shape in the preview.

The Stackup Editor now closes itself automatically when a different substrate XML is chosen in the main window, if it has no unsaved changes, instead of staying open showing a file that no longer matches what's selected.

setupThermal now has an **Elmer solver settings** group (Mesh tab), matching setupEM's, to choose between the iterative and direct linear solver for the Elmer thermal solve - defaults to direct. Previously this could only be set by hand-editing the generated model script, and the setting was silently dropped even then.

ParaView launching (Palace and Elmer EM field dumps, Elmer thermal results) now prefers a `.pvtu` file over loose `.vtu` pieces when one exists, so a multi-partition (MPI) run opens as one combined dataset instead of disconnected fragments.

The Frequencies tab's field-dump control is now solver-aware: Elmer mode shows a plain **"Enable field dump"** checkbox instead of a frequency list, since Elmer has no per-frequency `SaveStep` like Palace - any `fdump` value there dumps fields at *every* solved frequency (sweep and `fpoint` together), so listing specific frequencies was misleading. Palace mode is unchanged, keeping its per-frequency `fdump` list. This also sidesteps a gds2palace bug (see its own CHANGES.md) where a frequency listed in both the sweep and `fdump` was silently solved twice.

# What's New - September 5, 2026

Added a **View fields in Paraview...** button (Create Model tab), shown once `fdump` is set, to open Palace or Elmer EM field-dump results directly. "View Results..." is renamed to **View S-Parameters...** for clarity.

Fixed Elmer EM simulations failing to start on Windows: the run script never actually launched (silently, with no log output), and MPI-enabled runs now check that Microsoft MPI is installed first, with a clear message and download link if it's missing instead of a cryptic failure.

Fixed importing an existing model file and choosing to reuse its filename: it could silently rename the output to a different file than the one imported. Fixed `fdump`/`fpoint` showing raw Hz values instead of GHz after importing a model file. `fdump` is now usable in Elmer mode too (previously hidden).

# What's New - September 1, 2026

Added a built-in **Result Viewer** (Create Model tab > View Results...) for browsing Touchstone S-parameter results without leaving setupEM: a file tree grouped by run folder (check a whole folder or individual files), dB/phase or Smith/zoomed-Smith charts with a shared legend, and `_dc`/`_deembedded` filter checkboxes. Also runnable standalone via the `resultViewer` script.

Added a **Model Fit...** button (Create Model tab, next to View Results...) that launches [snp2le](https://github.com/iic-jku/snp2le) on the current run's raw S-parameter result to extract a lumped-element netlist - offering to install snp2le via pip automatically if it isn't already present.

**Start Simulation** now checks whether the output directory already holds results from a previous run, and asks whether to delete or keep them (default: delete) before launching the solver, so old and new results don't get mixed together.

Added a "slower, most accurate (N=3)" mesh basis function option, available in Palace mode only since Elmer doesn't support it. Fixed the Frequencies tab silently dropping (or reusing stale) `fstart`/`fstop` when left blank.


# What's New - August 21, 2026

Changes since the version from about 3 months ago, focused on features that matter to end users. For general usage, see the main [README](../README.md).

## New Stackup Editor

A new graphical **Stackup XML Editor** is available from the **Tools > Edit Stackup XML...** menu in both setupEM and setupThermal. Previously, stackup XML files had to be edited by hand in a text editor.

The editor lets you manage all parts of a stackup file:
- **Materials** (dielectrics and metals, including color coding)
- **Dielectric stack** (layer order and thickness)
- **Drawn layers** (the GDSII layers used for geometry)
- **Derived layers**: new boolean/resize operations (AND, OR, NOT, grow/shrink) that combine or modify existing drawn layers to create additional layers, without needing a separate layout preprocessing step

Edits are shown live in a cross-section preview, the same visualization used by "Show stackup" elsewhere in the app. Saving preserves any comments and formatting in the original XML file that the editor doesn't touch.

## Reference-relative stackup positioning

The Stackup Editor's Dielectric Stack and Layers tabs now support an additional way to position a layer: instead of an absolute Zmin/Zmax, a Dielectric or Layer can reference the top or bottom edge of another one, with an offset. This means a stack no longer needs every z-position hand-recomputed whenever a Dielectric's thickness changes - layers positioned this way track the change automatically. The Result columns show the resolved absolute position either way, so it's always visible regardless of which mode a row uses.

Use **Tools > Convert to Reference position format** in the Stackup Editor to convert an existing stackup file (using absolute positions) to this format in place; the physical layer positions stay exactly the same, only how they're expressed in the XML file changes.

Files using this feature require the newer `schemaVersion="3.0"` stackup format. If you save changes to an older-format file that has since been converted, the editor will ask whether to overwrite the original file or save the upgraded version separately, so an old-format file is never silently replaced. You may also see a console/log warning from gds2palace if a stackup file declares a newer schema version than your installed gds2palace version supports.

## Variables tab in the Stackup Editor

The Stackup Editor now has a **Variables** tab for defining named values (plain numbers/text, or `=expression` referencing other variables) that can be reused across the whole stackup file. Type `=` into any numeric-capable cell on the other tabs to get an autocomplete list of declared variables.

<img src="./png/variables1.png" alt="variables" width="750">

This matches the `<Variables>`/`"=expr"` XML format gds2palace's stackup reader supports as of `schemaVersion="3.1"` - see the [XML stackup format doc](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/XML_stackup_format/XML_stackup_format.md) for the underlying format. Existing files and scripts that don't use Variables are unaffected.

## Override stackup Variables from setupEM / setupThermal

Choosing a substrate XML file that declares `<Variables>` now shows an editable grid of them right below the file description, on the Input Files tab of both setupEM and setupThermal. Change a value there - e.g. `total_thickness` or `air_thickness` - to override it in the generated model script, without hand-editing the XML file or the script itself. The grid only lists plain values, not ones computed from other variables, and stays hidden entirely for files that don't declare any Variables.

## setupThermal: a new companion app for thermal simulation

setupEM now installs a second program, **setupThermal**, alongside setupEM. It provides the same kind of guided, tabbed interface as setupEM, but for building thermal simulation models instead of S-parameter models.

- Uses the [Elmer](https://www.elmerfem.org/blog/) FEM solver instead of AWS Palace. Elmer must be installed separately.
- Reuses the same gds2palace stackup workflow as setupEM, so layout and stackup files work the same way.
- Start it the same way as setupEM: with your venv activated, simply type `setupThermal`.

## Thermal Tables tab in the Stackup Editor

The Stackup Editor now has a **Thermal Tables** tab for editing the temperature-dependent thermal conductivity data used by the Elmer thermal flow. It's a master/detail view: the top grid lists every named table (with a live point count), and selecting a table shows its individual Temperature/Value points below. A Material's **Thermal Table** column is now a dropdown listing the tables declared on this tab (it can still hold a `=variable` expression, e.g. to pick between a literature and a measured dataset), instead of a free-text field with no connection to the actual data.

Points don't need to be entered in temperature order - they're sorted automatically when the file is saved, since Elmer reads them as a piecewise-linear lookup curve and needs them in order to interpolate correctly.

## License correction

Corrected a license inconsistency: the repository's LICENSE file said Apache-2.0, while every source file's own header comment already said GPLv3. The code headers were correct - setupEM imports gds2palace's Python API directly in-process, and gds2palace is itself GPLv3, so GPLv3 is the license actually required here. LICENSE, `pyproject.toml`, and the two files that had no header now all agree on GPLv3.

## Faster, more informative Palace runs on Windows

**Start Simulation** on Windows no longer opens a separate WSL terminal window and waits for you to type `./run_sim` yourself. It now runs `./run_sim` directly inside WSL and streams Palace's console output live into the Log panel, exactly like the existing Linux behavior - no terminal window appears at all. This also means **Terminate** now actually stops a running Windows/WSL simulation, and the Log panel accurately reflects when the run has really finished (previously the terminal launcher returned almost immediately, long before Palace itself was done). This still only works for simulation directories on a local drive - WSL cannot reach a network drive.

When a Palace simulation finishes, a **results summary** is now appended to the Log panel automatically: degrees of freedom, mesh element count, simulation time, peak RAM, and the mesh-adaptation error indicators (Norm/Max/Mean), read directly from Palace's own `palace.json` and `error-indicators.csv` output files. For a run using adaptive mesh refinement, this is a table with one row per refinement iteration plus the final converged result, so you can see how DOF and error indicators evolved across iterations at a glance.

