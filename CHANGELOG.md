# Changelog

All notable changes to the `pyMBOLP` project are recorded here.

## 2026.1.2 - Unreleased

### Added

- Process RobotTasks are written as a runnable program: `HOME` (joint target
  `0, -90, 90, 0, 0, 0` deg), `ViaTo` (cartesian approach), the process
  operations, `ViaOff` (cartesian retract), then `HOME` again with the same
  joints. Via and process tags sit at a reachable cartesian matching that
  pose. Motion commands get an explicit PTP, LIN, or CIRC RobotMotion. PTP
  also gets the same joint target. Cartesian targets (ViaPoints, LIN, CIRC)
  use KUKA config S2. Every RobotMotion uses `Tool[1]` and `Base[1]`
  (created with a zero pose when missing). The controller `Default`
  profile is not assigned.

- Catalog writing keeps a workspace cartesian fallback when the selected
  robot (or a parent reached from a child) has no readable world pose.

- `InputData.MbolpVersion` (`4.2`) is the global MBOLP version. Omitted work folders are created under `MBOLP_V4.2/` instead of `work/`. `MBOLPTargetPath` and `DefaultFolders` paths may use `{MbolpVersion}` and `{MbolpFolder}`. `{MbolpVersion}` in Technology XML comments uses this value.
- Optional `Settings.TechnologyConversion.Comment` writes an XML comment as the first child of `<Root>` in each generated `Technology#*.xml`. The template supports placeholders such as `{Date}`, `{DailyBundle}`, `{MbolpVersion}`, `{ToolName}`, `{ToolVersion}`, `{ProcessCode}`. Override values with `CommentValues` or `Comment.Values`. `{Date:%d.%m.%Y}` sets an inline date format (`CommentDateFormat` default `%Y.%m.%d`). Example: `<!-- 2026.12.17 / DailyBundle_2026.12.16 / MB_OLP V4.2 / MB_Tech_Tool_1.0.1 -->`.
- Name process RobotTasks with `Settings.V5Actions.TaskName` (default `{TagGroupName}_{TechnologyCode}`). Placeholders: `{TagGroupName}`/`{TagGroup}`, `{TechnologyCode}`/`{TK}`, `{ProcessCode}`/`{Proc}`.
- Optional step `v5-download-process` (build switch `V5DownloadProcess`) downloads each process RobotTask as OLP XML into its own folder under `DefaultFolders.V5ProcessActions` (default `work/07_V5ProcessActions`). Example: `07_download_v5_process_actions.py`.
- Documentation has new summary slides for UserTech packages with and without process mapping. Non-process detail slides are grouped by package instead of XML file.
- `Settings.Build.Clean` and CLI `--clean` / `--no-clean` remove work folders and `InputData.MBOLPTargetPath` before `build`. On `run`, `--clean` removes only the output folders of the named steps.

### Fixed

- Process RobotMotions reuse the controller motion profile before changing
  PTP/LIN/CIRC type, so DELMIA does not prompt "Motion Profile name already
  exists".

### Changed

- V5 planning and UserTech summaries include `CustomMotionInlineForm` as a
  teachable motion (`OLPMoveAction` / `DoubleMoveMechanism`). Scope forms
  are still skipped.

#### Configuration (`MasterConfig.json`)

- `Settings.TechnologyConversion.KfdxFolder` selects the parent folder written on `ActionCommand.kfdxFile`. Omit / `""` / `"package"` keeps the versioned package folder (`MB_BlindRivetWeber_9.0.2.21\file.xml`). `"sorted"` uses the `Kuka` / `MB` sort buckets. A string is a global prefix. An object maps buckets to prefixes (`{"Kuka": "Kuka", "MB": "MB"}`).
- Options are now grouped under `Settings`: `KopExtraction`, `TechnologyConversion`, `DefaultFolders`, `Build`, `V5Actions` and `Documentation`. `Settings` is optional.
- Input and output paths are now under `InputData`:
  - `KUKAUserTechKopPackagesRootPath` (required): folder with `.kop` files, replaces `Kops`.
  - `MBOLPTargetPath`: assembled package, replaces `DefaultFolders.Source`.
- Old names still work as fallbacks.
- Process mapping is defined in `UserTechs`, `Processes` and `InlineForms`. `Processes` entries support `CommandKind`, `DelayIcon` and compact `Geo` overrides. See `config/MasterConfig.md`.
- Relative paths now resolve against the directory where `python -m mbolp` is started. `--root` overrides this.

#### Build and output

- `python -m mbolp build` runs the steps enabled in `Settings.Build`: `Extract`, `Convert`, `Source`, `Docs`, `V5Process`, `V5Nonprocess`.
- The assembled package contains `xml/` (sorted KUKA UserTech XML) and `Config-Files/` (`Technology#*.xml`), matching `MBOLP_V4.1`.
- `NoDelivery` tokens now match substrings. A match on a package folder name excludes the whole package, a match on a file name excludes only that file. Timestamped `MB_BaseProject_*` folders and `StateControl.xml` are now excluded.

#### Examples and imports

- Example scripts are in `examples/local/` and `examples/json/`. The default steps are `01_extract_usertech.py` to `04_document_xmls.py`. V5 steps are optional.
- The project is `pyMBOLP`. The import package is `mbolp`. The old `pyertcactions` import alias and CLI entry point are removed.

## 2026.1.1

### Added

- MBOLP pipeline: extract UserTech from `.kop` files, convert to ERTC Technology XML, assemble source files and create PowerPoint documentation. Run single steps with `python -m mbolp <step>` or all of them with `python -m mbolp build` (`--v5` adds the DELMIA steps).
- Numbered output folders under `work/`, from `01_UserTechs` to `06_Source`, including sorted copies of the UserTech and Technology XML.
- UserTech is sorted into `Kuka`, `MB`, `NoProcCode` and `NoDelivery` according to `KukaUserTechSorting`.
- `IncludeUserXmlWithoutInlineCommands` (default `false`) also converts UserTech XML without teachable inline forms.
- PowerPoint documentation supports `.potx` and `.pptx` templates (`--template`).
- Optional step `v5-nonprocess` creates V5 RobotTasks for non-process UserTech.
- Choose what happens to existing RobotTasks with `--existing-task`: keep, clear operations, or delete and recreate.
- Catalog motion tags are named after their process code and have a `PROC` attribute.
- Generic actions get `ActionIcon` from the ERTC `icon` attribute.
- RobotMotions use tool and base profile 1 (`Tool[1]` / `Base[1]`). LIN motions also get a linear motion type and a `m/s` motion profile.

### Changed

- Operation and generic action names now match the ERTC `ActionCommand` name exactly, including `#`.
- Delay and Trace operations no longer insert an extra `DelayActivity`.

### Fixed

- Robots without `TagGroupFactory` no longer cause motion tag creation to fail.
- RobotTask creation no longer fails after the display refresh is turned off.
- Generic actions are now created inside their operation, not next to it.
- Creating RobotMotions and operations no longer fails with `Typenkonflikt` or `Unbekannter Name`.

## 2026.1.0

### Added

- Create one V5 RobotTask per ERTC `Technology#*.xml` file, with an operation and generic action for each `ActionCommand`.
- Set `ActionVersion=1.0`, `PROC` and `OLPInfo` on each generic action.
- Create a RobotMotion to a robot tag before motion actions.
- Select the robot interactively in DELMIA.
- Run with `python -m mbolp.actions --folder PATH` or `examples/local/05_create_v5_process_actions.py`.