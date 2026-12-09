# Changelog

All notable changes to pyertcactions are recorded here.

## Unreleased

## 2026.1.0

### Added

- Create one V5 RobotTask per ERTC `Technology#*.xml` file, with an operation
  and generic action for each `ActionCommand`.
- Write `ActionVersion=1.0`, `PROC`, and `OLPInfo` on each generic action.
- Create a RobotMotion targeting an arbitrary robot tag before motion actions.
- Interactive robot selection in a live DELMIA session.
- Example script `examples/create_actions.py` with a folder constant, and
  `python -m pyertcactions --folder PATH`.
