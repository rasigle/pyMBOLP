# Contributing

Thanks for considering a contribution to pyErtcActions.

## Development setup

The V5 catalog writer is Windows-only and requires Python 3.11 or newer. The
unit suite uses XML fixtures and mocks, so CATIA/DELMIA is not required for CI.
Manual checks of COM behavior do require a licensed, installed V5 session.

Clone pyErtcActions next to pyv5, pyV5RobotLib, pyMercedes, pyRobotLib, and
pyKuka, then run:

```powershell
cd pyErtcActions
uv sync
```

## Checks

```powershell
uv run ruff check .
uv run mypy mbolp pyertcactions
uv run pytest --cov=mbolp --cov=pyertcactions --cov-report=term-missing
uv run python -m build
```

Add focused tests for behavior changes and update `CHANGELOG.md` for
user-visible changes. Keep customer project data out of the repository.

## Pull requests

Describe the problem and expected behavior, link related issues, and report the
checks you ran. Do not include V5 session data or customer project files.

## Releases

The maintainer publishes GitHub Releases from version tags. Update
`pyertcactions/version.py` and `CHANGELOG.md`, run the checks above, create a
`vX.Y.Z` tag, and attach source and wheel distributions.
