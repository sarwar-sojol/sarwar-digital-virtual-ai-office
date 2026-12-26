"""Core engine configuration loader.

Loads department preset configuration files (YAML) from
``backend/configs/departments/``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import yaml


def _config_dir() -> Path:
    """Return the directory containing department config files.

    Resolved relative to this module so the loader works regardless of the
    current working directory.
    """
    return Path(__file__).resolve().parents[1] / "configs" / "departments"


def load_department_config(name: str) -> dict:
    """Load a department configuration preset by name.

    Args:
        name: Department identifier, e.g. ``"software"``.

    Returns:
        The parsed department configuration as a dict.

    Raises:
        FileNotFoundError: If no config file exists for ``name``.
        ValueError: If the file is not a YAML mapping.
    """
    path = _config_dir() / f"{name}.yaml"
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Department config for {name!r} must be a YAML mapping")
    return data
