# Examples

Two ways to run the same pipeline steps:

| Folder | How paths are chosen |
| --- | --- |
| ``local/`` | ``local/folders.py`` — local DailyBundle and PowerPoint template |
| ``json/`` | ``config/MasterConfig.json`` — ``Layout.from_root(config=...)`` |

```powershell
uv run python examples/local/01_extract_usertech.py
uv run python examples/json/01_extract_usertech.py
uv run python examples/json/build_mbolp.py
```
