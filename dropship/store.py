"""The files of one research run, in data/runs/<run id>/. Scripts and agents exchange everything through them."""

import json
import re
from datetime import datetime
from itertools import count
from pathlib import Path

from dropship.files import save_json

RUNS = Path("data/runs")


class NoRun(Exception):
    pass


class Run:
    def __init__(self, path: Path):
        self.path = path
        self.id = path.name

    @classmethod
    def create(cls, settings: dict) -> "Run":
        run = cls(_new_folder(datetime.now().strftime("%Y-%m-%d-%H%M%S")))
        run.write("run", {"id": run.id, "started_at": datetime.now().isoformat(timespec="minutes"), **settings})
        return run

    @classmethod
    def latest(cls) -> "Run":
        """The newest run that has best sellers. A start that was refused leaves a folder without them."""
        runs = sorted(p for p in RUNS.glob("*") if (p / "lists").exists())
        if not runs:
            raise NoRun("No research run yet. Start one with: uv run dropship start")
        return cls(runs[-1])

    @property
    def settings(self) -> dict:
        """What was agreed when the run started: rules and exchange rates."""
        return self.read("run")

    def file(self, name: str) -> Path:
        return self.path / f"{name}.json"

    def read(self, name: str, default=None):
        path = self.file(name)
        return json.loads(path.read_text()) if path.exists() else default

    def write(self, name: str, value) -> Path:
        return save_json(self.file(name), value, indent=1)

    def all(self, folder: str) -> dict:
        found = sorted((self.path / folder).glob("[!.]*.json"))  # a dot stands before a file that is still being written
        return {p.stem: json.loads(p.read_text()) for p in found}

    def log(self, step: str, status: str, detail: str) -> None:
        with open(self.path / "log.jsonl", "a") as log:
            log.write(json.dumps({"step": step, "status": status, "detail": detail}, ensure_ascii=False) + "\n")

    def log_entries(self) -> list[dict]:
        """Each entry once: a search that agents repeat with other words can fail the same way again."""
        path = self.path / "log.jsonl"
        return [json.loads(line) for line in dict.fromkeys(path.read_text().splitlines())] if path.exists() else []


def _new_folder(name: str) -> Path:
    """Creates a folder for a run. When another start took the name in the same second, a number goes behind it."""
    for n in count(1):
        path = RUNS / (name if n == 1 else f"{name}-{n}")
        try:
            path.mkdir(parents=True)
            return path
        except FileExistsError:
            continue


def file_name(product_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", product_id)
