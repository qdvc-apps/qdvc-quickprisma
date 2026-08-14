"""config.yml handling and workspace layout."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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

DEFAULT_CONFIG_TEXT = """# quickprisma launcher configuration
# This file only says where the workspace is. Everything about the review
# itself lives in <workspace>/user-manual-data/config.yml, so it travels with
# the workspace.
workspace: ./workspace
"""

def workspace_config_template(inherited: dict | None = None) -> str:
    """The starter workspace config.

    Any review settings found in the launcher config.yml are carried across, so
    that an existing workspace keeps its title and labels when this file first
    appears instead of being quietly overridden by the defaults.
    """
    review = (inherited or {}).get("review") or {}
    title = str(review.get("title", "Literature review"))
    databases = str(review.get("databases_label", "Databases"))
    other = str(review.get("other_label", "Other sources"))
    labels = ((inherited or {}).get("sources") or {}).get("labels") or {}
    if labels:
        label_lines = "\n".join(f"    {name}: {value}"
                                for name, value in labels.items())
    else:
        label_lines = ("    # scopus.bib: Scopus\n"
                       "    # wos.bib: Web of Science\n"
                       "    # databases/ebsco.bib: EBSCO Business Source Complete\n"
                       "    # citation-chasing.bib: Backward and forward citation searching")
    return f"""# quickprisma workspace configuration
# Settings for this review, kept inside the workspace so they travel with it.
# These take precedence over anything in the launcher config.yml.

review:
  title: {title}
  databases_label: {databases}
  other_label: {other}

sources:
  # Display labels for the .bib files in 01-ready-for-ingesting/, used in the
  # PRISMA chart and the report so that the boxes read nicely. Key by file name
  # (scopus.bib) or by folder and file name (databases/scopus.bib). Files you do
  # not list keep their file name. Two files sharing a label are added together
  # and reported as one line.
  labels:
{label_lines}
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


def _merge(base: dict, overlay: dict) -> dict:
    """Overlay wins, recursing into nested mappings."""
    merged = dict(base)
    for key, value in (overlay or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


@dataclass
class Workspace:
    root: Path
    config_path: Path
    config: dict
    workspace_config: dict = field(default_factory=dict)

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
    def workspace_config_path(self) -> Path:
        return self.manual_dir / "config.yml"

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
        """Look the setting up in the workspace config, then the launcher one."""
        merged = _merge(self.config, self.workspace_config)
        node: object = merged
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

    def source_label(self, source_file: str, source_group: str = "") -> str:
        """The display label for a .bib file, falling back to its file name."""
        labels = self.setting("sources.labels", {}) or {}
        if not isinstance(labels, dict):
            return source_file
        lookup = {str(key).strip().lower(): str(value)
                  for key, value in labels.items() if value is not None}
        candidates = [source_file]
        if source_group:
            candidates.append(f"{source_group}/{source_file}")
        for candidate in candidates:
            label = lookup.get(candidate.lower())
            if label:
                return label
        return source_file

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
        if not self.workspace_config_path.exists():
            self.workspace_config_path.write_text(
                workspace_config_template(self.config), encoding="utf-8")
            created.append(str(self.workspace_config_path))
        if not self.abbreviations_csv.exists():
            self.abbreviations_csv.write_text(ABBREVIATIONS_TEMPLATE, encoding="utf-8")
            created.append(str(self.abbreviations_csv))
        for folder in (self.databases_dir, self.other_dir, self.quotes_dir):
            keep = folder / ".gitkeep"
            if not any(folder.iterdir()) and not keep.exists():
                keep.write_text("", encoding="utf-8")
        return created


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        loaded = yaml.safe_load(text) or {}
        return loaded if isinstance(loaded, dict) else {}
    return _mini_yaml_load(text)


def load_config(config_path: Path | None = None) -> Workspace:
    path = (config_path or Path.cwd() / CONFIG_NAME).resolve()
    if not path.exists():
        path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    config = _load_yaml(path)
    workspace_value = str(config.get("workspace") or "./workspace")
    root = Path(workspace_value)
    if not root.is_absolute():
        root = (path.parent / root).resolve()
    workspace = Workspace(root=root, config_path=path, config=config)
    workspace.scaffold()
    workspace.workspace_config = _load_yaml(workspace.workspace_config_path)
    return workspace
