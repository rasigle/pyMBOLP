# Changelog

All notable changes to pyertcactions are recorded here.

## Unreleased

### Added

- Configurable handling of an existing RobotTask: keep it, remove all
  operations, or delete and recreate the task (`ExistingTaskAction`,
  `--existing-task`, `EXISTING_TASK` in `examples/create_actions.py`).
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
