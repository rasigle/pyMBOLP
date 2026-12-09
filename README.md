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
- one operation per `ActionCommand`
- one generic action on that operation, with string parameters
  `ActionVersion=1.0`, `PROC=<process code>`, and `OLPInfo` from the XML
  (`OLPMoveAction` or `OLPAction`)

Motion commands (`OLPInfo=OLPMoveAction` or `ActionType=DoubleMoveMechanism`)
also get a RobotMotion that targets an arbitrary existing tag on the robot
(or a placeholder tag if the robot has none).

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

## Library

```python
from pyertcactions import load_plan, run_catalog, write_catalog

tasks = load_plan(r"D:\tech\Standard-Tech_KSS9")
print(len(tasks), tasks[0].proc, len(tasks[0].operations))
```

`run_catalog(folder)` attaches to V5, asks for a robot, and writes the plan.
`write_catalog(robot, tasks)` writes onto a robot you already have.
