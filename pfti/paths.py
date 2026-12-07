"""Standard project folders, relative to the repository root.

    results/   experiment outputs (one folder per run family)
    data/      inputs: Who&When logs, Step C task lists, built data, external checkouts
    logs/      console logs of `pfti` commands (not tracked)
    docs/      pre-specifications, notes, figures, slides
    configs/   experiment presets (experiments.toml)
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
DATA = ROOT / "data"
LOGS = ROOT / "logs"
DOCS = ROOT / "docs"
CONFIGS = ROOT / "configs"
