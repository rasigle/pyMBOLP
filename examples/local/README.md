# Local examples

Same steps as ``examples/json/``. Paths come from ``folders.py``: a local
DailyBundle when ``InputData.KUKAUserTechKopPackagesRootPath`` is empty,
and a local PowerPoint template.

```powershell
uv run python examples/local/01_extract_usertech.py
uv run python examples/local/build_mbolp.py
```
