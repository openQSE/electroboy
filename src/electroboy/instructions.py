"""Load agent instructions from resources owned by their package."""

from functools import lru_cache
from importlib.resources import files


@lru_cache(maxsize=None)
def load_instruction(package: str, name: str) -> str:
    """Return an instruction resource without modifying its content."""
    return files(package).joinpath("mode-instruction", name).read_text(encoding="utf-8")
