# MBOLP work folder

Generated conversion output. Not committed. Intermediate folders come from
MasterConfig ``Settings.DefaultFolders``. The assembled package is
``InputData.MBOLPTargetPath`` (default ``06_Source/``).

| Folder | Step | Content |
| --- | --- | --- |
| `01_UserTechs/` | 1 | Extracted KUKA UserTech XML, same tree as `KSS9-MercedesPackages/...`. |
| `02_SortedUserTechs/` | 1 | Flat `Kuka` / `MB` / `NoProcCode` / `NoDelivery` XML files. |
| `03_TechnologyXML/` | 2 | ERTC `Technology#*.xml` from `MasterConfig.json` (directory mode). |
| `04_SortedTechnologyXML/` | 2 | Same Technology XML files, flat. |
| `05_docs/` | 4 | Markdown and PowerPoint of the created XML. |
| `06_Source/` | 3 | Assembled MBOLP package (`InputData.MBOLPTargetPath`): `xml/` (KUKA UserTech XML) and `Config-Files/` (`Technology#*.xml`) as siblings, plus `MasterConfig.json`. |

Set `InputData.KUKAUserTechKopPackagesRootPath` (or pass `--kops`) to a DailyBundle, then
run `python -m mbolp build`, a numbered script, or `python -m mbolp <step>`.
Drop a branded `config/MBOLP.potx` (or set
`Settings.Documentation.PptxTemplate`) for PowerPoint output.
