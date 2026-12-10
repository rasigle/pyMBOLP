# pyertcactions

[![CI](https://github.com/rasigle/pyErtcActions/actions/workflows/ci.yml/badge.svg)](https://github.com/rasigle/pyErtcActions/actions/workflows/ci.yml)

Create DELMIA V5 robot tasks, operations, and generic actions from a folder of
ERTC `Technology#*.xml` files.

The tool reads technology files with [pymercedes](https://github.com/rasigle/pyMercedes)
and writes the catalog onto a live robot through
[pyv5robotlib](https://github.com/rasigle/pyV5RobotLib).

Requires Python 3.11 or later. Live V5 creation is Windows-only.

## What it creates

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

## Run

Edit the folder constant in `examples/create_actions.py`, start DELMIA with an
open CATProcess, then:

```powershell
uv run python examples/create_actions.py
```

Select the robot when V5 prompts. Or pass the folder on the command line:

```powershell
uv run python -m pyertcactions --folder D:\path\to\Standard-Tech_KSS9
```

When a RobotTask with the planned name already exists, the writer can keep it
(the library default), remove all of its operations, or delete and recreate
the task. Set `EXISTING_TASK` in `examples/create_actions.py`, or pass
`--existing-task`:

```powershell
uv run python -m pyertcactions --folder D:\path\to\Standard-Tech_KSS9 --existing-task delete-task
```

## Library

```python
from pyertcactions import ExistingTaskAction, load_technology_files, actions_for_technology_xmls, create_actions

tasks = load_technology_files(r"D:\tech\Standard-Tech_KSS9")
print(len(tasks), tasks[0].proc, len(tasks[0].operations))
```

`actions_for_technology_xmls(folder)` attaches to V5, asks for a robot, and writes the plan.
`create_actions(robot, tasks)` writes onto a robot you already have.
Pass `existing_task=ExistingTaskAction.CLEAR_OPERATIONS` or
`ExistingTaskAction.DELETE_TASK` to wipe a RobotTask that is already there.
