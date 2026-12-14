# JSON-driven examples

Same steps as ``examples/local/``. Every path and knob comes from
``config/MasterConfig.json``. Scripts pass that file to
``Layout.from_root(config=...)``; they do not call ``default_layout()``.

Set ``InputData.KUKAUserTechKopPackagesRootPath`` before extract or build.
The assembled package is ``InputData.MBOLPTargetPath`` (sibling ``xml/``
and ``Config-Files/``).

```powershell
uv run python examples/json/01_extract_usertech.py
uv run python examples/json/build_mbolp.py
```
