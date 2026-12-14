# MBOLP

[![CI](https://github.com/rasigle/pyMBOLP/actions/workflows/ci.yml/badge.svg)](https://github.com/rasigle/pyErtcActions/actions/workflows/ci.yml)

Build pipeline for Mercedes-Benz Offline Programming (OLP) package MBOLP.

Input data is a set of KUKA `.kop` files. UserTech XML files are extracted, converted to ERTC `Technology#*.xml` and assembled in a specific directory layout.

For testing purposes V5 actions can be created in V5., and document
the result.

## Requirements
- Python 3.11 or later. 
- Robottask and action creation in DELMIA V5 is Windows-only.


## Pipeline

| Step | What it does | Call it alone |
| --- | --- | --- |
| 1 `extract` | UserTech XML extraction from a set of `.kop` files<br>Two folder sets are created:<br>1. folders per UserTech application<br>2. directly sorted into `Kuka` / `MB` / `NoProcCode` / `NoDelivery` | `examples/01_extract_usertech.py` or `python -m mbolp extract --kops PATH` |
| 2 `convert` | ERTC `Technology#*.xml` into `work/03_TechnologyXML` and a flat `work/04_SortedTechnologyXML` | `examples/02_convert_ertc.py` or `python -m mbolp convert` |
| 3 `assemble` | Copy UserTech XML, Technology XML, and MasterConfig into `work/06_Source` | `examples/06_assemble_source.py` or `python -m mbolp source` |
| 4 `document` | Markdown and PowerPoint summary of PROC codes, ActionCommands, and inline forms | `examples/05_document_xmls.py` or `python -m mbolp docs` |


| 3 `v5-process` | V5 tasks from process Technology XML (needs DELMIA) | `examples/03_create_v5_process_actions.py` or `python -m mbolp v5-process` |
| 4 `v5-nonprocess` | One V5 RobotTask per non-process UserTech XML; one action per inline form (needs DELMIA) | `examples/04_create_v5_nonprocess_actions.py` or `python -m mbolp v5-nonprocess` |

Work folders for examples 01-06 live in `examples/folders.py` (and on
`Layout`). Point `KOP_FOLDER` there at a DailyBundle or `work/kops`.
Generated XML stays under `work/` and is not committed.

`config/MasterConfig.json` holds `GlobalSettings` (including
`IncludeUserXmlWithoutInlineCommands`, default `false`), the UserTech-to-process
map (`UserTechProcessMapping`), tag-group definitions (`ProcessCodeTagGroupMapping`),
process-to-technology codes (`ProcessTechnologyCodeMapping`), and sort rules
(`SortedUserTechs`). Extend it as packages are added.

## Build everything at once

The destination is one build that runs the whole chain:

```powershell
uv run python examples/build_mbolp.py
uv run python -m mbolp build --kops "D:\path\to\DailyBundle"
uv run python -m mbolp build --kops "D:\path\to\DailyBundle" --v5
```

The default build is extract, convert, source, and docs. V5 steps are opt-in
(`INCLUDE_V5` in the example, or `--v5`) because they need an open DELMIA
CATProcess.

Until that build is the daily path, run any subset:

```powershell
uv run python -m mbolp extract --kops "D:\path\to\DailyBundle"
uv run python -m mbolp convert
uv run python -m mbolp docs --template D:\path\to\brand.potx
uv run python -m mbolp run --steps extract convert
```

PowerPoint docs use `config/MBOLP.potx` when that file is present. Override it with `--template`, the `TEMPLATE` constant in `examples/05_document_xmls.py`, or `PPTX_TEMPLATE` in `examples/build_mbolp.py`. `.potx` and `.pptx` templates both work.

## Requirements

- Windows
- Python 3.11 or later
- CATIA or DELMIA V5 for the live catalog writer
- Sibling checkouts of `pyv5`, `pyV5RobotLib`, `pyMercedes`, `pyRobotLib`, and `pyKuka`

Planning from XML does not need V5.

## Install

Development uses sibling checkouts and uv:

```powershell
git clone https://github.com/rasigle/pyErtcActions.git
git clone https://github.com/rasigle/pyv5.git
git clone https://github.com/rasigle/pyV5RobotLib.git
git clone https://github.com/rasigle/pyMercedes.git
git clone https://github.com/rasigle/pyRobotlib.git
git clone https://github.com/rasigle/pyKuka.git
cd pyErtcActions
uv sync
```

The development lock resolves those packages from `../`. If you keep a checkout
elsewhere, update `[tool.uv.sources]` in `pyproject.toml`.

PowerPoint output needs `python-pptx` (`uv sync` installs the docs extra).
Without it, the docs step still writes `work/05_docs/xml_index.md`.

## Work folder

| Folder | Step | Content |
| --- | --- | --- |
| `work/kops/` | input | Optional copy of `.kop` files |
| `work/01_UserTechs/` | 1 | Extracted KUKA UserTech XML, same tree as `KSS9-MercedesPackages/...` |
| `work/02_SortedUserTechs/` | 1 | Flat `Kuka` / `MB` / `NoProcCode` / `NoDelivery` copy of those XML files |
| `work/03_TechnologyXML/` | 2 | ERTC `Technology#*.xml` from `MasterConfig.json` (directory mode) |
| `work/04_SortedTechnologyXML/` | 2 | Same Technology XML files, flat |
| `work/05_docs/` | 5 | Markdown and PowerPoint summary (PROC, TK, ActionCommands, inline forms) |
| `work/06_Source/` | source | Snapshot of MasterConfig, UserTech XML, and Technology XML |

Do not commit DailyBundle KOPs or generated XML.

## V5 catalog writer (`mbolp.actions`)

For each `Technology#*.xml` file:

- one RobotTask named after the PROC code
- one operation per `ActionCommand`, named exactly as the command `Name`
  (including `#`)
- one generic action with that same name as a child of the operation (the
  Delay action itself is kept; no extra `DelayActivity` in front of it),
  with string parameters
  `ActionVersion=1.0`, `PROC=<process code>`, `OLPInfo` from the XML
  (`OLPMoveAction` or `OLPAction`), and `ActionIcon` from the ERTC `icon`
  attribute when it is set

Motion commands (`OLPInfo=OLPMoveAction` or `ActionType=DoubleMoveMechanism`)
also get a RobotMotion that targets a catalog tag in the document TagList.
That tag is named after the process code and has a `PROC` attribute with
the same value. Every RobotMotion is assigned tool and base number 1
(`TOOL1` / `BASE1`). LIN actions (names such as `Key_LIN_SPOT`,
`LIN_MB_CL_Process`, `WeldLIN`) also get MotionType LIN and a cartesian
`m/s` motion profile.

For each non-process UserTech XML (no ProcessCode in MasterConfig, and not
`NoDelivery`):

- one RobotTask named after the XML file stem (PROC is that stem)
- one operation and generic action per teachable inline form
  (`InlineForm` or `MotionInlineForm`; scope forms are skipped)
- action names are `{Application.Key}.{teach-pendant Name}`
- motion forms get a RobotMotion (`OLPMoveAction`); plain forms are Delay
  (`OLPAction`)

### Test a Technology folder in V5

Edit the folder constant in `examples/create_actions.py`, start DELMIA with an
open CATProcess, then:

```powershell
uv run python examples/create_actions.py
```

Select the robot when V5 prompts. Or pass the folder on the command line:

```powershell
uv run python -m mbolp.actions --folder D:\path\to\Standard-Tech_KSS9
```

When a RobotTask with the planned name already exists, the writer can keep it
(the library default), remove all of its operations, or delete and recreate
the task. Set `EXISTING_TASK` in `examples/create_actions.py`, or pass
`--existing-task`:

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
