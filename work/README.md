# MBOLP work folder

Generated conversion output. Not committed.

| Folder | Step | Content |
| --- | --- | --- |
| `kops/` | input | Optional copy of `.kop` files. The extract script can also point at a DailyBundle folder. |
| `01_UserTechs/` | 1 | Extracted KUKA UserTech XML, same tree as `KSS9-MercedesPackages/...`. |
| `02_SortedUserTechs/` | 1 | Flat `Kuka` / `MB` / `NoProcCode` / `NoDelivery` XML files. |
| `03_TechnologyXML/` | 2 | ERTC `Technology#*.xml` from `MasterConfig.json` (directory mode). |
| `04_SortedTechnologyXML/` | 2 | Same Technology XML files, flat. |
| `05_docs/` | 5 | Markdown and PowerPoint of the created XML. |
| `06_Source/` | source | Snapshot of MasterConfig, UserTech XML, and Technology XML. |

Point `examples/01_extract_usertech.py` (`KOP_FOLDER`) at a real KOP package, then run the numbered scripts, `python -m mbolp <step>`, or `examples/build_mbolp.py`. Drop a branded `config/MBOLP.potx` (or pass `--template`) for PowerPoint output.
