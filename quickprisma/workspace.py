"""Workspace layout and the workspace config file (user-manual-data/config.yml)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .abbrev import TEMPLATE as ABBREVIATIONS_TEMPLATE

try:  # PyYAML is the happy path; a tiny fallback keeps the script runnable.
    import yaml
except ModuleNotFoundError:  # pragma: no cover
    yaml = None

FOLDERS = {
    "ingest": "01-ready-for-ingesting",
    "prescreening": "02-ready-for-prescreening",
    "retrieval": "03-ready-for-retrieval",
    "screening": "04-ready-for-screening",
    "final": "05-final-result",
    "manual": "user-manual-data",
}

WORKSPACE_CONFIG_TEMPLATE = """# quickprisma workspace configuration
# Settings for this review, kept inside the workspace so they travel with it.

review:
  title: Literature review
  databases_label: Databases
  other_label: Other sources

sources:
  # Display labels for the .bib and .refer.txt files in 01-ready-for-ingesting/,
  # used in the PRISMA chart and the report so that the boxes read nicely. Key
  # by file name (scopus.bib) or by folder and file name (databases/scopus.bib).
  # Files you do not list keep their file name. Two files sharing a label are
  # added together and reported as one line.
  labels:
    # scopus.bib: Scopus
    # wos.bib: Web of Science
    # some-engine.refer.txt: Some search engine
    # databases/ebsco.bib: EBSCO Business Source Complete
    # citation-chasing.bib: Backward and forward citation searching
"""


class WorkspaceError(Exception):
    """The path given on the command line can't be used as a workspace."""


def _mini_yaml_load(text: str) -> dict:
    """Very small subset parser: nested `key: value` mappings and inline lists.

    Nesting follows indentation, so `sources.labels` (three levels) works. As
    in YAML, `#` starts a comment only at the start of a line or after a space,
    so a title such as `C# in IS research` survives.
    """
    root: dict = {}
    stack: list[tuple[int, dict]] = [(-1, root)]
    for raw_line in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw_line).rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        match = re.match(r"\s*([^:#\s][^:]*?):(?:\s+(.*))?$", line)
        if not match:
            continue
        key, value = match.group(1).strip(), (match.group(2) or "").strip()
        while stack[-1][0] >= indent:
            stack.pop()
        target = stack[-1][1]
        if not value:
            target[key] = {}
            stack.append((indent, target[key]))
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
    workspace_config: dict = field(default_factory=dict)
    # What open_workspace had to create, so a brand-new (or mistyped) workspace
    # can be pointed out to the user.
    scaffolded: list[str] = field(default_factory=list)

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
        """Look a dotted setting up in user-manual-data/config.yml."""
        node: object = self.workspace_config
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
            self.workspace_config_path.write_text(WORKSPACE_CONFIG_TEMPLATE,
                                                  encoding="utf-8")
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


def looks_like_workspace(root: Path) -> bool:
    """True if the folder holds at least one of the workspace folders."""
    return any((root / name).is_dir() for name in FOLDERS.values())


def open_workspace(root: Path | str) -> Workspace:
    """Open (and scaffold, if needed) the workspace at `root`.

    A missing folder is created and an empty one is filled in, so starting a new
    review is just `quickprisma.py /path/to/new-review`. A folder that already
    holds other things but none of the workspace folders is refused, because
    scaffolding six folders into, say, a home directory after a typo would be
    an unpleasant surprise.
    """
    path = Path(root).expanduser().resolve()
    if path.exists() and not path.is_dir():
        raise WorkspaceError(f"{path} is a file, not a folder.")
    if path.is_dir() and not looks_like_workspace(path) \
            and any(not child.name.startswith(".") for child in path.iterdir()):
        raise WorkspaceError(
            f"{path} is not empty and doesn't look like a quickprisma workspace "
            f"(none of {', '.join(FOLDERS.values())} are in it). Pass the "
            f"workspace folder itself, or a new or empty folder to start one.")
    workspace = Workspace(root=path)
    workspace.scaffolded = workspace.scaffold()
    workspace.workspace_config = _load_yaml(workspace.workspace_config_path)
    return workspace


def legacy_launcher_configs(*folders: Path) -> list[Path]:
    """Old-style config.yml files (with a top-level `workspace:` key).

    quickprisma used to read the workspace location from a config.yml beside the
    script or in the current folder. That file is no longer used; this finds
    any left behind so the user can be told they can delete it.
    """
    found: list[Path] = []
    for folder in folders:
        candidate = (folder / "config.yml").resolve()
        if candidate in found or not candidate.is_file():
            continue
        try:
            if "workspace" in _load_yaml(candidate):
                found.append(candidate)
        except Exception:  # an unreadable leftover is not worth failing over
            continue
    return found
