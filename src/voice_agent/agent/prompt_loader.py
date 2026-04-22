"""Load YAML-backed prompts and render Jinja2 variables if needed."""

from __future__ import annotations

from pathlib import Path

import yaml
from jinja2 import Template


def load_yaml_prompt(path: str, variables: dict | None = None) -> str:
    """Read a YAML prompt file and return the rendered template string."""
    data = yaml.safe_load(Path(path).read_text())
    template = data["template"]
    if variables:
        return Template(template).render(**variables)
    return template
