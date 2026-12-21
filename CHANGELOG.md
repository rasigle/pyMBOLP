# Changelog

All notable changes to pyertcactions are recorded here.

## Unreleased

### Added

- Process RobotTasks in V5 are named from `Settings.V5Actions.TaskName`
  (default `{TagGroupName}_{TechnologyCode}` from the `Processes` mapping).
  Placeholders: `{TagGroupName}` / `{TagGroup}`, `{TechnologyCode}` / `{TK}`,
  `{ProcessCode}` / `{Proc}`.
- Optional step `v5-download-process` downloads each created process
  RobotTask as OLP XML into its own folder under
  `DefaultFolders.V5ProcessActions` (`work/07_V5ProcessActions`). Examples:
  `07_download_v5_process_actions.py`. Build switch `V5DownloadProcess`.

### Moved

- UserTech package-folder helpers, teachable-inline-form checks, and
  extracted-folder walking live in `pykuka.usertech`. UserTech sorting
  (`SortRules`, process/non-process maps, delivery buckets) lives in
  `pymercedes.mb_olp`. V5 names, robot selection, named operations,
  robot motions, generic actions, and knowledge parameters live in
  `pyv5robotlib`. MBOLP re-exports the same names.
- Sources live in `src/mbolp`, split into `steps`, `report` and `actions`.
  `pyertcactions` remains as a compatibility alias for `mbolp.actions`.

### Changed

- `KukaUserTechSorting.NoDelivery` tokens match by substring in the KOP
  package folder name (every XML in that package) or in an XML file name
  (that file only). Timestamped `MB_BaseProject_*` folders and
  `StateControl.xml` now sort to `NoDelivery`.
- Relative folder paths in MasterConfig (`DefaultFolders`,
  `InputData.KUKAUserTechKopPackagesRootPath`, `InputData.MBOLPTargetPath`,
  `CGRFolder`, and the PowerPoint template) join the current working
  directory — where `python -m mbolp` is started. `--root` still overrides
  that base. Absolute paths are used as written. `MasterConfig.json` can
  live in the checkout (`--config`) without pulling work folders there.
- Default pipeline examples are extract, convert, assemble, then document
  (`examples/local/01_extract_usertech.py` … `04_document_xmls.py`). V5
  process and non-process examples are optional
  (`05_create_v5_process_actions.py`, `06_create_v5_nonprocess_actions.py`)
  and are not in the default build.
- One `examples/` folder with `local/` (`folders.py`) and `json/`
  (`Layout.from_root(config=config/MasterConfig.json)`). JSON scripts
  pass that file and do not call `default_layout()`.
- `InputData.KUKAUserTechKopPackagesRootPath` is the required KOP input
  (DailyBundle or other `.kop` folder). `InputData.MBOLPTargetPath` is the
  assembled package. `Settings.DefaultFolders` holds intermediate work
  folders. `Kops` and `DefaultFolders.Source` remain loader fallbacks.
- MasterConfig knobs live in a `Settings` object:
  `KopExtraction`, `TechnologyConversion`, `DefaultFolders`, `Build`,
  `V5Actions`, and `Documentation`. Previous top-level names
  (`KopExtractionSettings`, `ConversionSettings`, `FolderSettings`,
  `BuildSettings`, `Kops`) remain loader fallbacks.
- `InputData` sits next to `Settings`. `KUKAUserTechKopPackagesRootPath`
  is the required KOP input (was `Kops`). `MBOLPTargetPath` is the
  assembled MBOLP package (was `DefaultFolders.Source` / `work/06_Source`).
- `config/MasterConfig.json` mapping is `UserTechs` (package name to
  ProcessCodes), `Processes` (ProcessCode to TechnologyCode,
  ProcessType, Icon, TagGroup, Geo, CommandKind, DelayIcon,
  InlineForms), and named `InlineForms` profiles (Glue, Clinch, MIG).
  `ProcessType` drives tag-group flags, Curve PointGap, default VEGEO,
  and ActionCommand layout unless `CommandKind` is set. `TagGroup` is a
  name string, or an object when Color / TagCopy / flags are set.
  Numeric ActionCommand fields (`Time`, `RelPosition`, `Position`) and
  `Curve.PointGap` are JSON numbers; the converter stringifies them for
  XML. `Settings` is optional (defaults apply). Sort rules live in
  `KukaUserTechSorting`. Layout is documented in `config/MasterConfig.md`.
  `python -m mbolp build` runs `Settings.Build` boolean step switches
  (`Extract`, `Convert`, `Source`, `Docs`, `V5Process`, `V5Nonprocess`).
  Assemble writes sibling `xml/` (sorted KUKA UserTech XML) and
  `Config-Files/` (flat `Technology#*.xml`) under
  `InputData.MBOLPTargetPath`, matching `MBOLP_V4.1`.
  `KukaUserTechSorting.NoDelivery` tokens match by substring: contained in
  a KOP package folder name (every XML in that package) or in an XML file
  name (that file only). `MB_BaseProject` matches timestamped folders such
  as `MB_BaseProject_20261208_125945_90.0.17.200`; `StateControl` matches
  `iiQKA.StateControl` and `StateControl.xml`.
- Standard-Tech_KSS9 GeoConfiguration and AdditionalTagConfiguration are
  reproduced from ProcessType defaults plus compact Geo overrides (`empty`,
  `none`, `false`, a CGR path, or File + Material/MATERIAL/Pattern).
  Identity RelTransformation is written on file geos and omitted from JSON.
  `CGRFolder` is the fastener lookup root; convert checks each GeoFile
  (including `*.cgr` wildcards) against it. LAS infers Robscan extra tags;
  S210 uses Mechanic + TagCopy. ActionCommand specials: `CommandKind` (L525
  Point commands on a Curve process), `DelayIcon` (glue delay icons), and
  `InlineForms` profiles or per-process form dicts (212
  Tool_PrePostOpenDistance and InlineForm rewrite). JSON `null` clears a field.
- Docs summary slides: "KUKA UserTech packages with process mapping" and
  "KUKA UserTech packages without process mapping". Process columns are
  Process Code, Tech code, Taggroup name, and Technology file. Non-process
  lists one row per UserTech package (XML files in KUKA UserTech xmls).
  Non-process detail slides are one package (application), not one XML file.

### Added

- `work/06_Source` snapshot (`python -m mbolp source`,
  `examples/local/03_assemble_source.py`) copies MasterConfig, sorted
  KUKA XML into `xml/`, and Technology XML into `Config-Files/`. Default
  build includes this step.
- Docs write a summary page plus per-technology tables of ActionCommands
  (process ERTC) and inline forms (non-process UserTech), including PROC,
  TK, tag groups, and icon.
- Optional `v5-nonprocess` creates one V5 RobotTask per non-process UserTech
  XML and one operation plus generic action per teachable inline form.
  `plan_usertech_xml` is COM-free; live write uses `actions_for_planned_tasks`.
- Numbered work folders, shared in `examples/local/folders.py` and `Layout`:
  `01_UserTechs`, `02_SortedUserTechs`, `03_TechnologyXML`,
  `04_SortedTechnologyXML`, `05_docs`, `06_Source`.
- Convert writes a second tree, `work/04_SortedTechnologyXML`, with the
  same `Technology#*.xml` files flattened (no package folders).
- `IncludeUserXmlWithoutInlineCommands` in `MasterConfig.json` (default
  `false`) controls whether UserTech XML without teachable inline forms
  is copied into SortedUserTechs and converted to ERTC.
- Extract writes a second tree, `work/02_SortedUserTechs`, with flat
  `Kuka` / `MB` / `NoProcCode` / `NoDelivery` folders. Classification
  uses `KukaUserTechSorting` in `config/MasterConfig.json` (process code plus
  `iiQKA`/`MB_` name match; `MB_BaseProject` is `NoDelivery`).
- PowerPoint docs accept a `.potx` or `.pptx` template (`--template`,
  `document_xmls(template=...)`, `config/MBOLP.potx` when that file exists).
- MBOLP pipeline: extract UserTech from `.kop` files, convert to ERTC
  Technology XML, assemble source files, and document the XML. Each
  default step is a numbered example (`examples/local/01_extract_usertech.py`,
  `02_convert_ertc.py`, `03_assemble_source.py`, `04_document_xmls.py`)
  and a `python -m mbolp <step>` command. V5 process and non-process
  actions are optional (`examples/local/05_create_v5_process_actions.py`,
  `06_create_v5_nonprocess_actions.py`). `examples/local/build_mbolp.py` and
  `python -m mbolp build` run extract, convert, source, and docs together
  (`--v5` adds the DELMIA steps). Mapping lives in
  `config/MasterConfig.json`. Generated output stays under `work/`.
- Configurable handling of an existing RobotTask: keep it, remove all
  operations, or delete and recreate the task (`ExistingTaskAction`,
  `--existing-task`, `EXISTING_TASK` in
  `examples/local/05_create_v5_process_actions.py`).
- Catalog motion tags in the document TagList are named after the process
  code and get a `PROC` attribute (`UserRefProperties`) with that process
  code.
- Write `ActionIcon` on each generic action from the ERTC `icon`
  attribute (`Parameters.CreateString`). Empty icons are skipped.
- RobotMotion always gets tool and base profile number 1 (`TOOL1` /
  `BASE1`, or the matching controller profile). LIN actions also get
  MotionType `LINEARMOVE` and a cartesian `m/s` motion profile (`2m/s`
  when that name exists).

### Changed

- Operation and generic-action names are the ERTC `ActionCommand` `Name`
  exactly, including `#`. They are no longer taken from `InlineForm` or
  sanitized to V5-safe characters.
- Delay and Trace operations no longer create an extra `DelayActivity`
  insert point before the generic action. `CreateGenericAction` uses the
  RobotMotion dispatch when present, otherwise Python `None` (not VARIANT
  `Nothing`, not a pyv5 `Activity` wrap). The Delay generic action itself
  is kept.

### Fixed

- Write `PROC` on TagList tags from `Selection.Add(tag)` then
  `Item(1).LeafProduct.ReferenceProduct.UserRefProperties`. The Tag
  dispatch is not a Product; `UserRefProperties` exists only on the
  reference product of the tag instance (`ErtcCatalogN_.1`).

- Motion placeholder tag groups are created in the document TagList with
  `CreateTagGroupInDoc` (no owner product). Robots without
  `TagGroupFactory` no longer fail.
- Bind `RobotTaskFactory` before QuietRefresh. `GetTechnologicalObject` can
  fail after display refresh is turned off.
- Create each generic action as a child of the named operation.
  `CreateGenericAction` uses a child of that operation as
  `iReferenceActivity`. Passing the operation itself created a sibling
  `Operation.N` that owned the action. Delay and Trace operations use the
  operation `Start` activity.
- `CreateRobotMotion` and `CreateOperation` pass VBA `Nothing` (a null
  `IDispatch`) instead of Python `None`. `None` marshals as `VT_NULL` and
  raised `Typenkonflikt` (type mismatch) or left the writer on a
  `CreateChild` activity that has no `CreateRobotMotion` (`Unbekannter Name`).

## 2026.1.0

### Added

- Create one V5 RobotTask per ERTC `Technology#*.xml` file, with an operation
  and generic action for each `ActionCommand`.
- Write `ActionVersion=1.0`, `PROC`, and `OLPInfo` on each generic action.
- Create a RobotMotion targeting an arbitrary robot tag before motion actions.
- Interactive robot selection in a live DELMIA session.
- Example script `examples/create_actions.py` with a folder constant, and
  `python -m pyertcactions --folder PATH`.
