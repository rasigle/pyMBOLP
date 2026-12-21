# MasterConfig layout

`MasterConfig.json` is the pipeline config: inputs, settings, and mapping tables.
This file describes the object layout. Values in the JSON are the live data.

Omitted keys use built-in defaults. JSON numbers (`1`, `0.2`, `1.0`) are converted
to XML attribute strings when writing ERTC. Process codes stay strings (`"212"`,
`"78"`, `"212-A"`).

## Top level

| Key | Type | Required | Role |
| --- | --- | --- | --- |
| `InputData` | object | to run extract | Pipeline inputs |
| `Settings` | object | no | Pipeline knobs. Omit when defaults are enough. |
| `UserTechs` | object | yes | KUKA package → process codes |
| `Processes` | object | yes | ProcessCode → ERTC technology |
| `InlineForms` | object | if a process names a profile | Named ActionCommand profiles |
| `KukaUserTechSorting` | object | no | Extract sort buckets and folder aliases |

`UserTechs`, `Processes`, `InlineForms`, and `KukaUserTechSorting` sit beside
`Settings`. They are mapping tables, not settings.

## InputData

| Key | Type | Required | Role |
| --- | --- | --- | --- |
| `MbolpVersion` | string | no | Global MBOLP version (`4.2`). Sets the work-folder parent to `MBOLP_V4.2` and fills `{MbolpVersion}` / `{MbolpFolder}`. |
| `KUKAUserTechKopPackagesRootPath` | string | to run extract | DailyBundle / `.kop` input. Empty until set. CLI `--kops` overrides. |
| `MBOLPTargetPath` | string | no | Assembled package root. Default `work/06_Source`, or `MBOLP_V{version}/06_Source` when `MbolpVersion` is set. |

Relative paths join the current working directory (where the tool is started).
`--root` overrides that base. Absolute paths are used as written. Folder
strings may use `{MbolpVersion}` (`4.2`) and `{MbolpFolder}` (`MBOLP_V4.2`).
The assemble step (`Settings.Build.Source`) writes `xml/` and `Config-Files/`
as siblings under this path. See [Assembled package](#assembled-package).

A leading `V` on `MbolpVersion` is stripped (`V4.2` → `4.2`). Also accepted
on `Settings` or at the top level. Omit `DefaultFolders` to create the
numbered work folders under `MBOLP_V{version}/`.

## Settings

Every Settings key is optional. Missing `Settings` (or a missing child) uses
the defaults below.

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `KopExtraction` | object | see child | Extract knobs |
| `TechnologyConversion` | object | see child | Convert knobs |
| `DefaultFolders` | object | `work/01_…` or `MBOLP_V{version}/01_…` | Intermediate work folders |
| `Build` | object | see child | Boolean switches for each pipeline step |
| `V5Actions` | object | see child | Optional DELMIA steps |
| `Documentation` | object | see child | Docs step |

### Settings.KopExtraction

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `IncludeUserXmlWithoutInlineCommands` | bool | `false` | Keep UserTech XML that has no teachable inline forms |

### Settings.TechnologyConversion

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `RequireProcessCode` | bool | `true` | Convert only packages that map to a ProcessCode |
| `KfdxFolder` | string or object | inferred from the package path | Parent folder written on `ActionCommand.kfdxFile` (see below) |
| `CGRFolder` | string | unset (skip check) | Fastener CGR lookup root. Relative paths join the current working directory (or `--root`). |
| `DefaultIcon` | string | `I_GbfPCA_ADH` | Default ActionCommand icon |
| `Point` | object | see child | Point-process defaults |
| `Curve` | object | see child | Curve-process defaults |
| `Comment` | string or object | unset (no comment) | XML comment written as the first child of `<Root>` |
| `CommentValues` | object | `{}` | Extra placeholder names, or overrides for built-in names |
| `CommentDateFormat` | string | `%Y.%m.%d` | strftime used by `{Date}` / `{Today}` |

`Comment` is omitted, empty, or `false` when no comment should be written. A
string is the comment template. Use an object only when extra keys are needed:

```json
"Comment": "{Date} / {DailyBundle} / MB_OLP {MbolpVersion} / {ToolName}_{ToolVersion}"
```

```json
"Comment": {
  "Template": "{Date} / {DailyBundle} / MB_OLP {MbolpVersion} / {ToolName}_{ToolVersion}",
  "DateFormat": "%Y.%m.%d",
  "Values": { "ToolVersion": "1.0.1" }
}
```

Placeholders (case-insensitive). `{Date:%d.%m.%Y}` uses an inline strftime
format. Unknown names stay as `{Name}`. XML `--` in the filled text is
collapsed so the comment stays well-formed.

| Placeholder | Source |
| --- | --- |
| `{Date}` / `{Today}` | Convert date (`CommentDateFormat`, default `%Y.%m.%d`) |
| `{DateTime}` | Convert date and time |
| `{Year}` `{Month}` `{Day}` | Date parts |
| `{KopFolder}` / `{Kops}` | Last folder of `InputData.KUKAUserTechKopPackagesRootPath` |
| `{DailyBundle}` | That folder, or `DailyBundle_YYYY.MM.DD` when the name is `YYYYMMDD` |
| `{KopParent}` | Parent folder of the KOP root |
| `{KopPath}` | Full KOP root path |
| `{TargetFolder}` | Last folder of `InputData.MBOLPTargetPath` |
| `{MbolpFolder}` / `{TargetParent}` | `InputData.MbolpVersion` folder (`MBOLP_V4.2`), else parent of `MBOLPTargetPath` |
| `{MbolpVersion}` | `InputData.MbolpVersion` (`4.2`), else inferred from `MBOLP_V4.2` |
| `{Version}` / `{ToolVersion}` | pyMBOLP package version |
| `{ToolName}` | `MB_Tech_Tool` |
| `{ProcessCode}` / `{Proc}` | Process code of the written file |
| `{TechnologyCode}` / `{TK}` | Technology code from `Processes` |
| `{TagGroupName}` / `{TagGroup}` | Tag-group display name |
| `{FileName}` | `Technology#{code}.xml` |
| `{Package}` | Source UserTech package folder |

`CommentValues` (or `Comment.Values`) overlay those names. Example filled
comment: `<!-- 2026.12.17 / DailyBundle_2026.12.16 / MB_OLP V4.2 / MB_Tech_Tool_1.0.1 -->`.

`KfdxFolder` is the first segment of `kfdxFile` (`MB\MB_BlindRivetWeberStatements.xml`).
The XML file name is always the UserTech file name.

| Value | `kfdxFile` prefix |
| --- | --- |
| omitted / `""` / `"package"` | versioned package folder (`MB_BlindRivetWeber_9.0.2.21`, `iiQKA.ArcTechBasic_5.3.0.108`) |
| `"sorted"` | sort bucket from `KukaUserTechSorting` (`MB`, `Kuka`) |
| string (`"MB"`) | that prefix on every package |
| object | map bucket → prefix. Example: `{"Kuka": "Kuka", "MB": "MB"}`. A missing key or `"package"` value keeps the versioned package folder |

#### Settings.TechnologyConversion.Point

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `UdfType` | string | `DCMWld_CAR_Point` | Point VEGEO `UDF_TYP` |

#### Settings.TechnologyConversion.Curve

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `PointGap` | number | `10` | `ToolSettings.DefaultPointGapTechnology` on curve processes |

### Settings.DefaultFolders

Relative paths join the current working directory (where the tool is started).
`--root` overrides that base. Absolute paths are used as written. Missing keys
keep the built-in defaults (also relative to that base). When
`InputData.MbolpVersion` is set, those defaults use `MBOLP_V{version}/`
instead of `work/`. Path strings may include `{MbolpVersion}` and
`{MbolpFolder}`.

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `UserTechs` | string | `work/01_UserTechs` | Extracted KUKA XML, one folder per package |
| `SortedUserTechs` | string | `work/02_SortedUserTechs` | Flat `Kuka` / `MB` / `NoProcCode` / `NoDelivery` |
| `TechnologyXML` | string | `work/03_TechnologyXML` | Converted `Technology#*.xml` (package layout) |
| `SortedTechnologyXML` | string | `work/04_SortedTechnologyXML` | Flat converted technology files |
| `Docs` | string | `work/05_docs` | Markdown / PowerPoint output |
| `XmlDelivery` | string | `work/xml` | XML delivery copy |
| `V5ProcessActions` | string | `work/07_V5ProcessActions` | One folder per downloaded V5 process task |

`MBOLPTargetPath` is the assembled package. It is not a DefaultFolders key.
`XmlDelivery` (`work/xml`) is an intermediate work folder. It is not the
package `xml/` directory. The PowerPoint template stays under `config/`
when the work root is versioned.

### Settings.Build

Boolean switches. Omitted keys use the default. Enabled steps run in this
order: extract, convert, source, v5-process, v5-nonprocess,
v5-download-process, docs.

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `Extract` | bool | `true` | Extract UserTech XML from `.kop` files into `DefaultFolders.UserTechs` and `SortedUserTechs` |
| `Convert` | bool | `true` | Convert UserTech to ERTC `Technology#*.xml` into `DefaultFolders.TechnologyXML` and `SortedTechnologyXML` |
| `Source` | bool | `true` | Assemble `xml/` and `Config-Files/` under `InputData.MBOLPTargetPath` |
| `Docs` | bool | `true` | Write markdown / PowerPoint into `DefaultFolders.Docs` |
| `V5Process` | bool | `false` | Create V5 process actions from Technology XML |
| `V5Nonprocess` | bool | `false` | Create V5 non-process actions from UserTech XML |
| `V5DownloadProcess` | bool | `false` | Download created V5 process tasks as OLP XML, one folder per task |
| `Clean` | bool | `false` | Remove work folders and `MBOLPTargetPath` before the build runs |

CLI `--v5` turns V5 switches on. `--no-v5` turns them off.
CLI `--clean` / `--no-clean` override `Clean`.
`python -m mbolp run --steps` still takes a list of step names.
On `run`, `--clean` removes only the output folders of the named steps.

All switches false means the build runs nothing. `V5Actions.IncludeV5`
turns V5 switches on only when `V5Process` / `V5Nonprocess` /
`V5DownloadProcess` are omitted.

### Assembled package

When `Source` is true, assemble writes this tree under `MBOLPTargetPath`:

```
<MBOLPTargetPath>/
  MasterConfig.json
  xml/
    Kuka/
    MB/
    NoDelivery/
    NoProcCode/
  Config-Files/
    Technology#*.xml
```

`xml/` is the sorted KUKA UserTech XML (from `work/02_SortedUserTechs`).
`Config-Files/` is the flat ERTC technology XML (from
`work/04_SortedTechnologyXML`). The two folders sit next to each other,
matching `MBOLP_V4.1/xml` and `MBOLP_V4.1/Config-Files`. Versioned extract
and convert trees stay in the numbered work folders.

### Settings.V5Actions

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `IncludeV5` | bool | `false` | Turn on V5 Build switches when those keys are omitted |
| `ExistingTask` | string | `keep` | What to do when a RobotTask already exists |
| `TaskName` | string | `{TagGroupName}_{TechnologyCode}` | RobotTask name pattern for process tasks |

`ExistingTask` values: `keep`, `clear-operations`, `delete-task`.

`TaskName` placeholders: `{TagGroupName}` / `{TagGroup}` (from `Processes`),
`{TechnologyCode}` / `{TK}` (from `Processes`), `{ProcessCode}` / `{Proc}`.
The filled name is made V5-safe (letters, digits, underscore).

### Settings.Documentation

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `WritePowerPoint` | bool | `true` | Write the PPTX index |
| `PptxTemplate` | string | `config/MBOLP.potx` | PowerPoint template path. Relative paths join the current working directory (or `--root`). |

## UserTechs

Object keyed by KUKA kop parent-folder name (no version suffix). Required.

| Key | Type | Role |
| --- | --- | --- |
| *(package name)* | object | One UserTech package |

### UserTechs.\<package\>

| Key | Type | Required | Role |
| --- | --- | --- | --- |
| `ProcessCodes` | array of string | no | ERTC process codes for this package |

An empty object is a listed non-process package. Those empty objects are
required if the package should appear as non-process. Several packages may
share process codes only through the join on `Processes`; one package may list
several codes.

## Processes

Object keyed by ProcessCode. Required. Each value is one ERTC
`Technology#{code}.xml`.

| Key | Type | Role |
| --- | --- | --- |
| *(ProcessCode)* | object | One process |

### Processes.\<code\>

| Key | Type | Required | Role |
| --- | --- | --- | --- |
| `TechnologyCode` | string | for a TK | ERTC TK |
| `ProcessType` | string | when inference is wrong | `Point` or `Curve` |
| `Icon` | string | no | Process icon |
| `CommandKind` | string | no | ActionCommand layout: `Point` or `Curve`. Defaults to `ProcessType`. |
| `DelayIcon` | bool | no | Write the default icon onto curve delay commands |
| `InlineForms` | string, object, or array | no | ActionCommand overlay (see below) |
| `Geo` | see Geo | no | GeoConfiguration override |
| `AdditionalTag` | string or object | no | AdditionalTagConfiguration override |
| `TagGroup` | string or object | for the tag-group name | Tag group (see below) |

Omitted keys use converter defaults from `ProcessType` and `TechnologyCode`.

`ProcessType` drives:

- TagGroupTechnology flags when those keys are omitted (`NewTagGroup`,
  `AddTagName`, `ToPoint`, `FromPoint`)
- Curve `PointGap`
- Default VEGEO (point: CGR + identity RelTransformation; curve: empty `VEGEO`)
- ActionCommand layout when `CommandKind` is omitted

JSON `null` on an ActionCommand field clears it so the writer omits the
attribute. Numeric ActionCommand fields (`Time`, `RelPosition`, `Position`)
are JSON numbers.

### TagGroup

A string is the tag-group name. Use an object only when extra keys are needed.

| Key | Type | Role |
| --- | --- | --- |
| `Name` | string | Text of `<TagGroupTechnology>` |
| `Color` | array of 3 int | RGB |
| `TagCopy` | bool | Copy-tag extra OLP tag |
| `NewTagGroup` | bool | TagGroupTechnology flag |
| `AddTagName` | bool | TagGroupTechnology flag |
| `ToPoint` | bool | Place tags on points |
| `FromPoint` | bool | Place tags from points |

### Geo

Omit `Geo` to use the ProcessType default.

| Value | Result |
| --- | --- |
| omitted | Point: `{proc}\{proc}Point.cgr` (SWP: `{proc}\WeldPoint.cgr`) plus identity RelTransformation. Curve: empty `<VEGEO />`. |
| `"empty"` | `<VEGEO />` |
| `"none"` | empty `<VEGEOs />` |
| `false` | omit GeoConfiguration |
| string path | file VEGEO; a name without a folder is prefixed with the ProcessCode |
| object | `File` plus optional `Material` / `MATERIAL` / `Pattern` (extra params skip default `UDF_TYP`) |

Identity RelTransformation is written on file geos and is never stored in JSON.

When `CGRFolder` is set, each GeoFile (including `*.cgr` wildcards) must exist
under that folder.

### AdditionalTag

| Value | Result |
| --- | --- |
| omitted | LAS infers Robscan; others omit extra tags |
| `"Mechanic"` | Mechanic extra-tag preset |
| `"Robscan"` | Robscan extra-tag preset |
| `false` / object with disable | suppress the LAS Robscan default |

### Processes.\<code\>.InlineForms

Selects ActionCommand overlays for this process.

| Value | Result |
| --- | --- |
| omitted | converter defaults only |
| string | name of a top-level `InlineForms` profile |
| object | form-key → field overlay (local to this process) |
| array | list of profile names and/or overlay objects; later entries overlay earlier ones |

Form keys match ActionCommand names (or `package#key` for scoped forms).
Field names are ERTC ActionCommand attributes. Nested `Params` is a name →
value object. `InlineForm` rewrites the XML attribute.

Numeric fields (`Time`, `RelPosition`, `Position`) are JSON numbers. The
converter stringifies them for XML (`1` → `"1"`, `1.0` → `"1.0"`, `0.2` →
`"0.2"`).

## InlineForms

Object of named ActionCommand profiles. Required when a process `InlineForms`
value is a profile name. Processes refer to a profile by name.

| Key | Type | Role |
| --- | --- | --- |
| *(profile name)* | object | Form-key → field overlay |

Each profile object has the same shape as a process-local InlineForms object:
form name → fields. Shared recipes live here. A form dict used by one process
may stay on that process instead.

## KukaUserTechSorting

Optional. Missing keys use the built-in defaults.

| Key | Type | Default | Role |
| --- | --- | --- | --- |
| `KukaMatch` | array of string | `iiQKA`, `iiQa` | Folder-name prefixes sorted into `Kuka` |
| `MBMatch` | array of string | `MB_` | Folder-name prefixes sorted into `MB` |
| `NoDelivery` | array of string | `MB_BaseProject` | Tokens contained in a KOP package folder name send every XML in that package to `NoDelivery` (`MB_BaseProject` matches `MB_BaseProject_20261208_125945_90.0.17.200`; `StateControl` matches `iiQKA.StateControl`). A token contained in an XML file name sends that single file. |
| `Aliases` | object | `MB_SPRiveting` → `MB_SelfPierceRiveting`, `MB_BlindRivetWeber` → `MB_BlindRivetingWeber`, `MB_FlowDrillFasten` → `MB_FlowDrillFastening` | Extracted folder name → `UserTechs` key |

Work-folder names stay `01_UserTechs` / `02_SortedUserTechs`. Sort buckets are
`Kuka`, `MB`, `NoProcCode`, `NoDelivery`.

## Joins

```
UserTechs.<package>.ProcessCodes[]  →  Processes.<ProcessCode>
Processes.<code>.InlineForms        →  InlineForms.<profile>   (when a string)
KukaUserTechSorting.Aliases.<folder> →  UserTechs.<package>
```

One UserTech may list several ProcessCodes. Several UserTechs must not share a
ProcessCode as the process identity. `TechnologyCode` may be shared across
processes; overlays hang off ProcessCode, not TK.
