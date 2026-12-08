from functools import lru_cache
from pathlib import Path
from typing import Any
import yaml
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULES = ROOT / "config" / "rules.yaml"
DEFAULT_DB = ROOT / "data" / "simco.db"

@lru_cache(maxsize=16)
def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    with Path(path or DEFAULT_RULES).open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)
