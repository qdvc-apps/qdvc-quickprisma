"""config.yml handling and workspace layout."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .abbrev import TEMPLATE as ABBREVIATIONS_TEMPLATE

try:  # PyYAML is the happy path; a tiny fallback keeps the script runnable.
    import yaml
except ModuleNotFoundError:  # pragma: no cover
    yaml = None

CONFIG_NAME = "config.yml"

FOLDERS = {
    "ingest": "01-ready-for-ingesting",
    "prescreening": "02-ready-for-prescreening",
    "retrieval": "03-ready-for-retrieval",
    "screening": "04-ready-for-screening",
    "final": "05-final-result",
    "manual": "user-manual-data",
}

DEFAULT_CONFIG_TEXT = """# quickprisma configuration
# Path to the review workspace, absolute or relative to this file.
workspace: ./workspace

review:
  # Shown on the screening pages and the final report.
  title: Literature review
  databases_label: Databases
  other_label: Other sources

# Deduplication runs before key normalisation. Two entries are duplicates if and
# only if they share a DOI; the one with an abstract wins, then the one with the
# most fields. Entries without a DOI are never treated as duplicates.
"""


def _mini_yaml_load(text: str) -> dict:
    """Very small subset parser: two levels of `key: value` and inline lists."""
    root: dict = {}
    current = root
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        match = re.match(r"\s*([A-Za-z0-9_.-]+):\s*(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        target = root if indent == 0 else current
        if not value:
            target[key] = {}
            if indent == 0:
                current = target[key]
            continue
        if value.startswith("[") and value.endswith("]"):
            parsed: object = [item.strip().strip("'\"")
                              for item in value[1:-1].split(",") if item.strip()]
        elif value.lower() in ("true", "false"):
            parsed = value.lower() == "true"
        else:
            parsed = value.strip("'\"")
        target[key] = parsed
    return root


@dataclass
class Workspace:
    root: Path
    config_path: Path
    config: dict

    # -- folders ---------------------------------------------------------
    @property
    def ingest_dir(self) -> Path:
        return self.root / FOLDERS["ingest"]

    @property
    def databases_dir(self) -> Path:
        return self.ingest_dir / "databases"

    @property
    def other_dir(self) -> Path:
        return self.ingest_dir / "other"

    @property
    def prescreening_dir(self) -> Path:
        return self.root / FOLDERS["prescreening"]

    @property
    def retrieval_dir(self) -> Path:
        return self.root / FOLDERS["retrieval"]

    @property
    def screening_dir(self) -> Path:
        return self.root / FOLDERS["screening"]

    @property
    def final_dir(self) -> Path:
        return self.root / FOLDERS["final"]

    @property
    def manual_dir(self) -> Path:
        return self.root / FOLDERS["manual"]

    @property
    def abbreviations_csv(self) -> Path:
        return self.manual_dir / "abbreviations.csv"

    @property
    def disambiguations_csv(self) -> Path:
        return self.manual_dir / "disambiguations.csv"

    @property
    def decisions_prescreening_csv(self) -> Path:
        return self.manual_dir / "decisions-prescreening.csv"

    @property
    def decisions_screening_csv(self) -> Path:
        return self.manual_dir / "decisions-screening.csv"

    @property
    def quotes_dir(self) -> Path:
        return self.manual_dir / "quotes"

    @property
    def quotes_bundle(self) -> Path:
        return self.manual_dir / "quotes-bundle.yaml"

    # -- settings --------------------------------------------------------
    def setting(self, path: str, default=None):
        node: object = self.config
        for part in path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    @property
    def title(self) -> str:
        return str(self.setting("review.title", "Literature review"))

    @property
    def databases_label(self) -> str:
        return str(self.setting("review.databases_label", "Databases"))

    @property
    def other_label(self) -> str:
        return str(self.setting("review.other_label", "Other sources"))

    def scaffold(self) -> list[str]:
        """Create any missing folders and starter files. Returns what was made."""
        created: list[str] = []
        for directory in (self.databases_dir, self.other_dir, self.prescreening_dir,
                          self.retrieval_dir, self.screening_dir, self.final_dir,
                          self.manual_dir, self.quotes_dir):
            if not directory.exists():
                directory.mkdir(parents=True, exist_ok=True)
                created.append(str(directory.relative_to(self.root.parent)
                                   if self.root.parent in directory.parents
                                   else directory))
        if not self.abbreviations_csv.exists():
            self.abbreviations_csv.write_text(ABBREVIATIONS_TEMPLATE, encoding="utf-8")
            created.append(str(self.abbreviations_csv))
        for folder in (self.databases_dir, self.other_dir, self.quotes_dir):
            keep = folder / ".gitkeep"
            if not any(folder.iterdir()) and not keep.exists():
                keep.write_text("", encoding="utf-8")
        return created


def load_config(config_path: Path | None = None) -> Workspace:
    path = (config_path or Path.cwd() / CONFIG_NAME).resolve()
    if not path.exists():
        path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        config = yaml.safe_load(text) or {}
        if not isinstance(config, dict):
            config = {}
    else:  # pragma: no cover
        config = _mini_yaml_load(text)
    workspace_value = str(config.get("workspace") or "./workspace")
    root = Path(workspace_value)
    if not root.is_absolute():
        root = (path.parent / root).resolve()
    workspace = Workspace(root=root, config_path=path, config=config)
    workspace.scaffold()
    return workspace
