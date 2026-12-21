# MBOLP

[![CI](https://github.com/rasigle/pyMBOLP/actions/workflows/ci.yml/badge.svg)](https://github.com/rasigle/pyMBOLP/actions/workflows/ci.yml)

A build pipeline for the Mercedes-Benz Offline Programming (OLP) package `MBOLP`.

Input data is a set of KUKA `.kop` files. UserTech XML files are extracted,
converted to ERTC `Technology#*.xml`, assembled into a source folder, and
documented. V5 actions can be created in DELMIA for testing; they are optional.

## Requirements
- Python 3.11 or later. 
- Robottask and action creation in DELMIA V5 is Windows-only.


## Pipeline

| Step | What it does | Call it alone |
| --- | --- | --- |
| 1 `extract` | UserTech XML extraction from a set of `.kop` files<br>Two folder sets are created:<br>1. folders per UserTech application<br>2. directly sorted into `Kuka` / `MB` / `NoProcCode` / `NoDelivery` | `examples/local/01_extract_usertech.py`, `examples/json/01_extract_usertech.py`, or `python -m mbolp extract --kops PATH` |
| 2 `convert` | ERTC `Technology#*.xml` into `work/03_TechnologyXML` and a flat `work/04_SortedTechnologyXML` | `examples/local/02_convert_ertc.py`, `examples/json/02_convert_ertc.py`, or `python -m mbolp convert` |
| 3 `assemble` | Copy sorted KUKA XML into `xml/` and Technology XML into `Config-Files/` under `work/06_Source` | `examples/local/03_assemble_source.py`, `examples/json/03_assemble_source.py`, or `python -m mbolp source` |
| 4 `document` | Markdown and PowerPoint summary of PROC codes, ActionCommands, and inline forms | `examples/local/04_document_xmls.py`, `examples/json/04_document_xmls.py`, or `python -m mbolp docs` |

V5 steps are optional and are not in the default pipeline. They need an open DELMIA CATProcess.

| Optional | What it does | Call it alone |
| --- | --- | --- |
| `v5-process` | V5 tasks from process Technology XML. Task names follow `Settings.V5Actions.TaskName` (default `{TagGroupName}_{TechnologyCode}` from `Processes`) | `examples/local/05_create_v5_process_actions.py`, `examples/json/05_create_v5_process_actions.py`, or `python -m mbolp v5-process` |
| `v5-nonprocess` | One V5 RobotTask per non-process UserTech XML; one action per inline form | `examples/local/06_create_v5_nonprocess_actions.py`, `examples/json/06_create_v5_nonprocess_actions.py`, or `python -m mbolp v5-nonprocess` |
| `v5-download-process` | Download each created process RobotTask as OLP XML into its own folder under `DefaultFolders.V5ProcessActions` | `examples/local/07_download_v5_process_actions.py`, `examples/json/07_download_v5_process_actions.py`, or `python -m mbolp v5-download-process` |

`examples/local/` uses `folders.py` for a local DailyBundle and PowerPoint
template. `examples/json/` is the same scripts with
`Layout.from_root(config=config/MasterConfig.json)`.

`InputData` sits next to `Settings`. `KUKAUserTechKopPackagesRootPath` is
the required DailyBundle input. `MbolpVersion` is the global package version
(`4.2`). When it is set, omitted work folders are created under
`MBOLP_V4.2/` instead of `work/`. Folder paths may use `{MbolpVersion}` and
`{MbolpFolder}`. `MBOLPTargetPath` is the assembled MBOLP package (the
assemble step, default `work/06_Source` or `MBOLP_V{version}/06_Source`).
`Settings.DefaultFolders` holds intermediate work folders. Generated XML
is not committed.

`config/MasterConfig.json` layout is in `config/MasterConfig.md`.
`Settings` is optional; omitted keys use defaults (`KopExtraction`,
`TechnologyConversion`, `DefaultFolders`, `Build`, `V5Actions`,
`Documentation`). Mapping objects (`UserTechs`, `Processes`, `InlineForms`)
and sort rules (`KukaUserTechSorting`) stay beside `Settings` and `InputData`.
`UserTechs` is keyed by KUKA package name (`ProcessCodes`). `Processes` is
keyed by ProcessCode (TechnologyCode, ProcessType, Icon, TagGroup, Geo,
commands). `TagGroup` is a name string, or an object when Color / TagCopy /
flags are set. Numeric ActionCommand fields and `Curve.PointGap` are JSON
numbers. `InlineForms` holds named ActionCommand profiles; a process may
name a profile, give a form dict, or overlay a list of those. `ProcessType`
on each technology is `Point` or `Curve`: curves get `Curve.PointGap` and an
empty VEGEO; points get a CGR VEGEO with `Point.UdfType` and an identity
RelTransformation. ActionCommand layout follows `ProcessType` unless
`CommandKind` is set. `DelayIcon` writes the default icon onto curve delay
commands. JSON `null` clears a field.
`Geo` overrides only the files that differ (`empty`, `none`, `false`, a path,
or File plus Material/MATERIAL/Pattern). `KfdxFolder` is the parent folder
written on `ActionCommand.kfdxFile` (`MB\file.xml`, `Kuka\file.xml`, or the
versioned package folder). `CGRFolder` is the fastener directory
GeoFile paths are resolved against (`C110\C110Point.cgr`, `L524\*.cgr`).
Convert fails when that folder is set and a CGR is missing. `AdditionalTag` is
`Mechanic` or inferred Robscan for LAS. Extend the tables as packages are
added.

## Build everything at once

The destination is one build driven by MasterConfig:

```powershell
uv run python -m mbolp build
uv run python -m mbolp build --config config/MasterConfig.json
uv run python -m mbolp build --v5
uv run python -m mbolp build --clean
```

A MasterConfig JSON is enough to run the pipeline once
`InputData.KUKAUserTechKopPackagesRootPath` points at a DailyBundle (or
pass `--kops`). Relative folder paths in that JSON join the current working
directory. `--root` overrides that base. `Settings.Build` holds boolean step
switches (`Extract`, `Convert`, `Source`, `Docs`, `V5Process`,
`V5Nonprocess`, `V5DownloadProcess`) and `Clean`. V5 switches default
off because they need an open DELMIA CATProcess. `--v5` / `--no-v5` override
the V5 switches. `--clean` / `--no-clean` override `Clean` and remove work
folders plus `InputData.MBOLPTargetPath` before the build runs. Other CLI
flags override JSON when you pass them.

```json
"InputData": {
  "MbolpVersion": "4.2",
  "KUKAUserTechKopPackagesRootPath": "D:\\path\\to\\DailyBundle",
  "MBOLPTargetPath": "MBOLP_V{MbolpVersion}/final_package"
},
"Settings": {
  "KopExtraction": {
    "IncludeUserXmlWithoutInlineCommands": false
  },
  "TechnologyConversion": {
    "RequireProcessCode": true,
    "KfdxFolder": { "Kuka": "Kuka", "MB": "MB" },
    "CGRFolder": "",
    "DefaultIcon": "I_GbfPCA_ADH",
    "Point": { "UdfType": "DCMWld_CAR_Point" },
    "Curve": { "PointGap": "10" },
    "Comment": "{Date} / {DailyBundle} / MB_OLP {MbolpVersion} / {ToolName}_{ToolVersion}"
  },
  "DefaultFolders": {
    "UserTechs": "{MbolpFolder}/01_UserTechs",
    "SortedUserTechs": "{MbolpFolder}/02_SortedUserTechs",
    "TechnologyXML": "{MbolpFolder}/03_TechnologyXML",
    "SortedTechnologyXML": "{MbolpFolder}/04_SortedTechnologyXML",
    "Docs": "{MbolpFolder}/05_docs",
    "V5ProcessActions": "{MbolpFolder}/07_V5ProcessActions"
  },
  "Build": {
    "Extract": true,
    "Convert": true,
    "Source": true,
    "Docs": true,
    "V5Process": false,
    "V5Nonprocess": false,
    "V5DownloadProcess": false,
    "Clean": false
  },
  "V5Actions": {
    "ExistingTask": "keep",
    "TaskName": "{TagGroupName}_{TechnologyCode}"
  },
  "Documentation": {
    "WritePowerPoint": true,
    "PptxTemplate": "config/MBOLP.potx"
  }
}
```

Run a subset from the command line:

```powershell
uv run python -m mbolp extract --kops "D:\path\to\DailyBundle"
uv run python -m mbolp convert
uv run python -m mbolp docs --template D:\path\to\brand.potx
uv run python -m mbolp run --steps extract convert
```

PowerPoint docs use `Settings.Documentation.PptxTemplate`
(`config/MBOLP.potx` by default) when that file is present. Override it
with `--template` or the `TEMPLATE` constant in
`examples/local/folders.py`. `.potx` and `.pptx` templates both work.

## Requirements

- Windows
- Python 3.11 or later
- CATIA or DELMIA V5 for the live catalog writer
- Sibling checkouts of `pyv5`, `pyV5RobotLib`, `pyMercedes`, `pyRobotLib`, and `pyKuka`

Planning from XML does not need V5.

## Install

Development uses sibling checkouts and uv:

```powershell
git clone https://github.com/rasigle/pyMBOLP.git
git clone https://github.com/rasigle/pyv5.git
git clone https://github.com/rasigle/pyV5RobotLib.git
git clone https://github.com/rasigle/pyMercedes.git
git clone https://github.com/rasigle/pyRobotlib.git
git clone https://github.com/rasigle/pyKuka.git
cd pyMBOLP
uv sync
```

The development lock resolves those packages from `../`. If you keep a checkout
elsewhere, update `[tool.uv.sources]` in `pyproject.toml`.

PowerPoint output needs `python-pptx` (`uv sync` installs the docs extra).
Without it, the docs step still writes `work/05_docs/xml_index.md`.

## Work folder

| Folder | Step | Content |
| --- | --- | --- |
| `work/01_UserTechs/` or `MBOLP_V{version}/01_UserTechs/` | 1 | Extracted KUKA UserTech XML, same tree as `KSS9-MercedesPackages/...` |
| `work/02_SortedUserTechs/` | 1 | Flat `Kuka` / `MB` / `NoProcCode` / `NoDelivery` copy of those XML files |
| `work/03_TechnologyXML/` | 2 | ERTC `Technology#*.xml` from `MasterConfig.json` (directory mode) |
| `work/04_SortedTechnologyXML/` | 2 | Same Technology XML files, flat |
| `work/05_docs/` | 4 | Markdown and PowerPoint summary (PROC, TK, ActionCommands, inline forms) |
| `work/06_Source/` | 3 | Assembled MBOLP package (`InputData.MBOLPTargetPath`): sibling `xml/` (KUKA UserTech XML) and `Config-Files/` (`Technology#*.xml`), plus `MasterConfig.json` |

`InputData.MbolpVersion` (`4.2`) replaces the `work/` parent with `MBOLP_V4.2/`.

Do not commit DailyBundle KOPs or generated XML.

## V5 catalog writer (`mbolp.actions`)

For each `Technology#*.xml` file:

- one RobotTask named after the PROC code
- a runnable program inside that task:
  `HOME` (joint target `0, -90, 90, 0, 0, 0` degrees, padded to the robot
  DOF count), `ViaTo` (cartesian tag, approach), the process operations,
  `ViaOff` (cartesian tag, retract), then `HOME` again with the same joints
- one process operation per `ActionCommand`, named exactly as the command
  `Name` (including `#`)
- one generic action with that same name as a child of the operation (the
  Delay action itself is kept; no extra `DelayActivity` in front of it),
  with string parameters
  `ActionVersion=1.0`, `PROC=<process code>`, `OLPInfo` from the XML
  (`OLPMoveAction` or `OLPAction`), and `ActionIcon` from the ERTC `icon`
  attribute when it is set

Delay and Trace commands stay action-only. Motion commands
(`OLPInfo=OLPMoveAction` or `ActionType=DoubleMoveMechanism`) also get a
RobotMotion that targets a catalog tag in the document TagList. That tag is
named after the process code and has a `PROC` attribute with the same value.
The motion type is PTP (joint), LIN, or CIRC from the command name
(`Key_PTP_SPOT`, `LIN_MB_CL_Process`, `ArcMoveCIRC`). Process and via tags
are placed at a reachable cartesian that matches that home pose (DELMIA FK
when available, otherwise a workspace point in front of the robot). PTP
motions also get the same joint target. Every RobotMotion, including HOME
and ViaPoints, is assigned `Tool[1]` and `Base[1]` (created with a zero
pose when those profiles are missing). The controller `Default` profile
is not used. LIN and CIRC also get a cartesian `m/s` motion profile. Cartesian
targets (ViaPoints, LIN, CIRC) use KUKA config S2 (`SetConfig(2)`).

For each non-process UserTech XML (no ProcessCode in MasterConfig, and not
a `NoDelivery` package or XML name):

- one RobotTask named after the XML file stem (PROC is that stem)
- one operation and generic action per teachable inline form
  (`InlineForm`, `MotionInlineForm`, or `CustomMotionInlineForm`;
  scope forms are skipped)
- action names are `{Application.Key}.{teach-pendant Name}`
- motion forms get a RobotMotion (`OLPMoveAction`); plain forms are Delay
  (`OLPAction`)

### Test a Technology folder in V5

Edit `TECHNOLOGY_XML` in `examples/local/folders.py`, start DELMIA with an
open CATProcess, then:

```powershell
uv run python examples/local/05_create_v5_process_actions.py
```

Select the robot when V5 prompts. Or pass the folder on the command line:

```powershell
uv run python -m mbolp.actions --folder D:\path\to\Standard-Tech_KSS9
```

When a RobotTask with the planned name already exists, the writer can keep it
(the library default), remove all of its operations, or delete and recreate
the task. Set `EXISTING_TASK` in
`examples/local/05_create_v5_process_actions.py`, or pass `--existing-task`:

```powershell
uv run python -m mbolp.actions --folder D:\path\to\Standard-Tech_KSS9 --existing-task delete-task
```

### Library

```python
from mbolp.actions import ExistingTaskAction, load_technology_files, actions_for_technology_xmls, create_actions

tasks = load_technology_files(r"D:\tech\Standard-Tech_KSS9")
print(len(tasks), tasks[0].proc, len(tasks[0].operations))
```

`actions_for_technology_xmls(folder)` attaches to V5, asks for a robot, and writes the plan.
`create_actions(robot, tasks)` writes onto a robot you already have.
Pass `existing_task=ExistingTaskAction.CLEAR_OPERATIONS` or
`ExistingTaskAction.DELETE_TASK` to wipe a RobotTask that is already there.

```python
from mbolp import extract_usertech, convert_usertech_to_ertc, document_xmls, build

extract_usertech(r"D:\path\to\DailyBundle")
convert_usertech_to_ertc()
document_xmls()
build(kops=r"D:\path\to\DailyBundle")
```
