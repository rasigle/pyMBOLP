# Changelog

All notable changes to pyertcactions are recorded here.

## Unreleased

### Moved

- Sources live in `src/mbolp`, split into `steps`, `report` and `actions`.
  `pyertcactions` remains as a compatibility alias for `mbolp.actions`.

### Changed

- `config/MasterConfig.json` splits UserTech rows into
  `UserTechProcessMapping`, `ProcessCodeTagGroupMapping` (ProcessCode, TagGroupName,
  NewTagGroup, AddTagName), and `ProcessTechnologyCodeMapping` (ProcessCode,
  TechnologyCode). `IncludeUserXmlWithoutInlineCommands` lives in
  `GlobalSettings`.
- Docs summary slides: "KUKA UserTech packages with process mapping" and
  "KUKA UserTech packages without process mapping". Process columns are
  Process Code, Tech code, Taggroup name, and Technology file. Non-process
  lists one row per UserTech package (XML files in KUKA UserTech xmls).
  Non-process detail slides are one package (application), not one XML file.

### Added

- `work/06_Source` snapshot (`python -m mbolp source`,
  `examples/06_assemble_source.py`) copies MasterConfig, UserTech XML, and
  Technology XML into one folder. Default build includes this step.
- Docs write a summary page plus per-technology tables of ActionCommands
  (process ERTC) and inline forms (non-process UserTech), including PROC,
  TK, tag groups, and icon.
- Step 4 `v5-nonprocess` creates one V5 RobotTask per non-process UserTech
  XML and one operation plus generic action per teachable inline form.
  `plan_usertech_xml` is COM-free; live write uses `actions_for_planned_tasks`.
- Numbered work folders for examples 01-05, shared in `examples/folders.py`
  and `Layout`: `01_UserTechs`, `02_SortedUserTechs`, `03_TechnologyXML`,
  `04_SortedTechnologyXML`, `05_docs`.
- Convert writes a second tree, `work/04_SortedTechnologyXML`, with the
  same `Technology#*.xml` files flattened (no package folders).
- `IncludeUserXmlWithoutInlineCommands` in `MasterConfig.json` (default
  `false`) controls whether UserTech XML without teachable inline forms
  is copied into SortedUserTechs and converted to ERTC.
- Extract writes a second tree, `work/02_SortedUserTechs`, with flat
  `Kuka` / `MB` / `NoProcCode` / `NoDelivery` folders. Classification
  uses `SortedUserTechs` in `config/MasterConfig.json` (process code plus
  `iiQKA`/`MB_` name match; `MB_BaseProject` is `NoDelivery`).
- PowerPoint docs accept a `.potx` or `.pptx` template (`--template`,
  `document_xmls(template=...)`, `config/MBOLP.potx` when that file exists).
- MBOLP pipeline: extract UserTech from `.kop` files, convert to ERTC
  Technology XML, write V5 process actions, write V5 non-process UserTech
  actions, and document the XML. Each step is a numbered example
  (`examples/01_extract_usertech.py` … `05_document_xmls.py`) and a
  `python -m mbolp <step>` command. `examples/build_mbolp.py` and
  `python -m mbolp build` run extract, convert, source, and docs together
  (`--v5` adds the DELMIA steps). Mapping lives in
  `config/MasterConfig.json`. Generated output stays under `work/`.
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
