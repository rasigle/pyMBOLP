#!/usr/bin/env python3
"""
Check code coverage and provide detailed analysis.

This script runs pytest with coverage, analyzes the results,
and provides recommendations for improving coverage.
"""

import os
import subprocess
import sys
from pathlib import Path


def run_coverage():
    """Run pytest with coverage."""
    print("Running tests with coverage...")
    print("=" * 70)

    cmd = [
        "uv",
        "run",
        "pytest",
        "tests/",
        "--cov=mbolp",
        "--cov=pyertcactions",
        "--cov-report=term-missing",
        "--cov-report=html",
        "--cov-report=json",
        "--cov-fail-under=80",
        "-v",
    ]

    try:
        result = subprocess.run(cmd, check=False)
        return result.returncode
    except FileNotFoundError:
        print("Error: 'uv' not found. Install uv from: https://docs.astral.sh/uv/")
        return 1


def analyze_coverage():
    """Analyze coverage results from JSON report."""
    import json

    coverage_file = Path("coverage.json")
    if not coverage_file.exists():
        print("\nNo coverage.json found. Report may not have been generated.")
        return

    print("\n" + "=" * 70)
    print("Coverage Analysis")
    print("=" * 70)

    with coverage_file.open(encoding="utf-8") as handle:
        data = json.load(handle)

    total_coverage = data["totals"]["percent_covered"]

    files_coverage = []
    for filepath, file_data in data["files"].items():
        if (
            "pyertcactions" in filepath or "mbolp" in filepath
        ) and "test" not in filepath:
            coverage_pct = file_data["summary"]["percent_covered"]
            missing_lines = file_data["summary"]["missing_lines"]
            files_coverage.append((filepath, coverage_pct, missing_lines))

    files_coverage.sort(key=lambda item: item[1])

    print(f"\nOverall Coverage: {total_coverage:.2f}%")

    if total_coverage >= 80:
        print("   Status: PASSED (target: 80%)")
    else:
        print(f"   Status: FAILED (need {80 - total_coverage:.2f}% more)")

    low_coverage_files = [row for row in files_coverage if row[1] < 80]

    if low_coverage_files:
        print(f"\nFiles Below 80% Coverage ({len(low_coverage_files)} files):")
        print("-" * 70)
        for filepath, coverage, missing in low_coverage_files[:10]:
            filename = Path(filepath).name
            print(f"  {coverage:5.1f}%  {filename:40s}  ({missing} lines missing)")

        if len(low_coverage_files) > 10:
            print(f"  ... and {len(low_coverage_files) - 10} more files")

    high_coverage_files = [row for row in files_coverage if row[1] >= 95]
    if high_coverage_files:
        print(f"\nExcellent Coverage (>=95%): {len(high_coverage_files)} files")

    print("\nRecommendations:")
    if low_coverage_files:
        print("   1. Focus on files with <80% coverage")
        print("   2. Add tests for uncovered edge cases")
        print("   3. Check htmlcov/index.html for detailed line-by-line view")
    else:
        print("   All files meet the coverage target.")

    print("\nDetailed HTML Report: htmlcov/index.html")


def main():
    """Main entry point."""
    print("pyertcactions coverage checker")
    print("=" * 70)

    repo_root = Path(__file__).parent.parent.parent
    os.chdir(repo_root)
    print(f"Working directory: {repo_root}")
    print()

    exit_code = run_coverage()

    try:
        analyze_coverage()
    except Exception as exc:
        print(f"\nError analyzing coverage: {exc}")

    print("\n" + "=" * 70)
    if exit_code == 0:
        print("Coverage check PASSED")
    else:
        print("Coverage check FAILED")
        print("   Open htmlcov/index.html for details")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
