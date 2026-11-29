#!/usr/bin/env python3
"""quickprisma — produce a PRISMA flowchart for a literature review from .bib files.

Run `quickprisma.py /path/to/workspace` for the menu, or add
`--action ingest|retrieval|screening|report` to drive a single step from a
script or a Makefile. A new or empty folder is set up as a fresh workspace.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from quickprisma.actions import (action_ingest, action_report, action_retrieval,
                                 action_screening)
from quickprisma.records import PipelineStop
from quickprisma.workspace import (Workspace, WorkspaceError,
                                   legacy_launcher_configs, open_workspace)

MENU = [
    ("ingest", "Ingest → Prescreening", "generates 02-ready-for-prescreening"),
    ("retrieval", "Prescreening → Retrieval", "generates 03-ready-for-retrieval"),
    ("screening", "Retrieval → Screening", "generates 04-ready-for-screening"),
    ("report", "Screening → PRISMA chart", "generates 05-final-result"),
]
RUNNERS = {
    "ingest": action_ingest,
    "retrieval": action_retrieval,
    "screening": action_screening,
    "report": action_report,
}


def menu_command(pressed: int, selected: int, count: int, key_down: int,
                 key_up: int) -> tuple[int, str]:
    """Map a keypress to (new selection, command).

    Split out from the curses loop so it can be tested without a terminal.
    A bare ESC is deliberately inert: arrow-key escape sequences can arrive
    split, and quitting on a stray ESC would be maddening.
    """
    if pressed in (key_down, ord("j"), ord("\t")):
        return (selected + 1) % count, "move"
    if pressed in (key_up, ord("k")):
        return (selected - 1) % count, "move"
    if pressed in (ord("q"), ord("Q")):
        return selected, "quit"
    if ord("1") <= pressed <= ord("1") + count - 1:
        return pressed - ord("1"), "move"
    if pressed in (10, 13, 343):  # LF, CR, KEY_ENTER
        return selected, "run"
    return selected, "none"


def _status(workspace: Workspace) -> dict[str, str]:
    def count(directory: Path, pattern: str) -> int:
        return len(list(directory.glob(pattern))) if directory.exists() else 0

    bib_in = (count(workspace.databases_dir, "*.bib")
              + count(workspace.other_dir, "*.bib"))
    return {
        "ingest": f"{bib_in} .bib file(s) waiting in 01-ready-for-ingesting",
        "retrieval": ("prescreening decisions saved"
                      if workspace.decisions_prescreening_csv.exists()
                      else "no decisions-prescreening.csv yet"),
        "screening": f"{count(workspace.retrieval_dir, '*.bib')} .bib file(s) in "
                     f"03-ready-for-retrieval",
        "report": ("screening decisions saved"
                   if workspace.decisions_screening_csv.exists()
                   else "no decisions-screening.csv yet"),
    }


def run_action(name: str, workspace: Workspace, log=print) -> bool:
    """Run one action. Returns True on success, False if the user must intervene."""
    log(f"── {dict((key, label) for key, label, _ in MENU)[name]} "
        + "─" * 24)
    try:
        RUNNERS[name](workspace, log)
        return True
    except PipelineStop as stop:
        log("")
        log(f"STOPPED: {stop.headline}")
        log("")
        for line in stop.detail_lines:
            log(f"  {line}")
        if stop.file_to_edit is not None:
            log("")
            log(f"  File to look at: {stop.file_to_edit}")
        return False
    except Exception:  # pragma: no cover - surfaced to the user verbatim
        log("")
        log("UNEXPECTED ERROR — this is a bug, please report it with the trace below.")
        log("")
        log(traceback.format_exc())
        return False


# ---------------------------------------------------------------------------
# curses menu
# ---------------------------------------------------------------------------

def _curses_menu(workspace: Workspace) -> None:
    import curses

    def draw(screen, selected: int, status: dict[str, str]) -> None:
        screen.erase()
        height, width = screen.getmaxyx()
        bold = curses.A_BOLD

        def put(row: int, column: int, text: str, attr: int = 0) -> None:
            if 0 <= row < height:
                screen.addnstr(row, column, text, max(0, width - column - 1), attr)

        put(0, 2, "quickprisma", bold)
        put(1, 2, f"workspace  {workspace.root}", curses.A_DIM)
        put(2, 2, f"config     {workspace.workspace_config_path}", curses.A_DIM)
        put(3, 2, "─" * max(0, min(width - 4, 78)), curses.A_DIM)
        for index, (key, label, note) in enumerate(MENU):
            row = 5 + index * 3
            marker = "▸" if index == selected else " "
            attr = curses.A_REVERSE | bold if index == selected else 0
            put(row, 2, f" {marker} {index + 1}. {label} ".ljust(min(width - 4, 62)),
                attr)
            put(row + 1, 8, note, curses.A_DIM)
            put(row + 2, 8, status[key], curses.A_DIM)
        put(5 + len(MENU) * 3 + 1, 2,
            "↑/↓ or j/k to move · ENTER to run · 1-4 to jump · q to quit",
            curses.A_DIM)
        screen.refresh()

    def loop(screen) -> None:
        curses.curs_set(0)
        selected = 0
        status = _status(workspace)
        while True:
            draw(screen, selected, status)
            pressed = screen.getch()
            selected, command = menu_command(pressed, selected, len(MENU),
                                             curses.KEY_DOWN, curses.KEY_UP)
            if command == "quit":
                return
            if command == "run":
                curses.def_prog_mode()
                curses.endwin()
                print()
                run_action(MENU[selected][0], workspace)
                print()
                try:
                    input("Press ENTER to return to the menu... ")
                except (EOFError, KeyboardInterrupt):
                    return
                curses.reset_prog_mode()
                screen.clearok(True)
                status = _status(workspace)

    curses.wrapper(loop)


def _plain_menu(workspace: Workspace) -> None:
    status = _status(workspace)
    while True:
        print()
        print("quickprisma")
        print(f"workspace  {workspace.root}")
        print("-" * 62)
        for index, (key, label, note) in enumerate(MENU):
            print(f"  {index + 1}. {label}")
            print(f"     {note}")
            print(f"     {status[key]}")
        print("  q. Quit")
        try:
            choice = input("Choose 1-4 (or q): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return
        if choice in ("q", "quit", "exit"):
            return
        if choice in {str(index + 1) for index in range(len(MENU))}:
            print()
            run_action(MENU[int(choice) - 1][0], workspace)
            status = _status(workspace)
        else:
            print("Not one of the options.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workspace", type=Path,
                        help="the workspace folder (a new or empty folder is set up "
                             "as a fresh workspace)")
    parser.add_argument("--action", choices=list(RUNNERS),
                        help="run one action and exit, skipping the menu")
    parser.add_argument("--no-tui", action="store_true",
                        help="use the plain numbered menu instead of the full-screen one")
    arguments = parser.parse_args(argv)

    try:
        workspace = open_workspace(arguments.workspace)
    except WorkspaceError as problem:
        print(f"quickprisma: {problem}", file=sys.stderr)
        return 2
    if workspace.scaffolded:
        print(f"Set up {len(workspace.scaffolded)} missing workspace folder(s) and "
              f"starter file(s) in {workspace.root}")
    for leftover in legacy_launcher_configs(Path(__file__).resolve().parent, Path.cwd()):
        print(f"Note: {leftover} is no longer used — the workspace is now given on "
              f"the command line. Review settings belong in "
              f"{workspace.workspace_config_path}. You can delete the old file.")

    if arguments.action:
        return 0 if run_action(arguments.action, workspace) else 1

    if arguments.no_tui or not sys.stdout.isatty():
        _plain_menu(workspace)
        return 0
    try:
        _curses_menu(workspace)
    except Exception:
        print("Falling back to the plain menu (no usable terminal for the full-screen UI).")
        _plain_menu(workspace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
