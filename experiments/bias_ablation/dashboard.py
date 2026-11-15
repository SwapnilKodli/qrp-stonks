"""Render ``results.json`` as a single self-contained HTML dashboard.

Usage::

    uv run python -m experiments.bias_ablation.dashboard results/bias_ablation

Writes ``dashboard.html`` next to the results. The page has no external
dependencies: the data is embedded and the charts are drawn as inline SVG by a
short script, so it opens offline in any browser. **It computes nothing.** Every
number on it is read from ``results.json``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Final

TEMPLATE: Final = Path(__file__).with_name("dashboard_template.html")


def render(results: dict[str, object]) -> str:
    """Return the dashboard HTML with the results embedded.

    Args:
        results: The parsed ``results.json``.

    Returns:
        A complete HTML document.
    """
    payload = json.dumps(results).replace("</", "<\\/")
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("__RESULTS__", payload)


def main() -> None:
    """Read ``results.json`` from a directory and write ``dashboard.html`` beside it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    results = json.loads((args.directory / "results.json").read_text(encoding="utf-8"))
    (args.directory / "dashboard.html").write_text(render(results), encoding="utf-8")


if __name__ == "__main__":
    main()
