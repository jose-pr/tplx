"""`tplx render`: render a template, or a directory of them."""

from __future__ import annotations

import json
import os
import sys
import typing as _ty

from duho import UsageError

from .._loader import Lookup
from .._tree import write_tree
from ..exceptions import TemplateNotFound
from ._common import Command, merge, parse_assignments

__all__ = ["Render"]


class Render(Command):
    """Render a template, or a directory of them, with the data given."""

    _parsername_ = "render"
    _examples_ = [
        ("tplx render templates/boot.cfg.j2 -s hostname=web01", "render one file"),
        ("tplx render boot.cfg -r templates -d host.json", "render a name from a root"),
        ("tplx render web01.boot.cfg boot.cfg -r templates", "the first name found"),
        ("tplx render site -o build -s hostname=web01", "a whole directory"),
        (
            "tplx render nginx.conf -r templates --env -u debug",
            "envsubst from the environment",
        ),
    ]

    names: _ty.List[str]
    "Template or directory names, tried in order as files first; one file or directory path when no --root is given"
    ("names",)

    data: _ty.Optional[str] = None
    "A JSON file holding an object of top-level names, or - for standard input"
    ("--data", "-d")

    assignments: _ty.List[str] = []
    "A key=value name, over --data; a.b=v nests, v of json:... is JSON; repeat for more"
    ("--set", "-s")

    environment: bool = False
    "Start the data from the environment variables, beneath --data and --set"
    ("--env",)

    output: str = "-"
    "A file path, or - for standard output; for a directory, the directory to render into"
    ("--output", "-o")

    strict: bool = False
    "For a directory, fail on two files with one name or a link leading out; an error with a file"
    ("--strict",)

    def __call__(self) -> int:
        """A name that finds a file is rendered; only when none does, a directory."""
        lookup, names = self.resolve(self.names)
        try:
            lookup.find(names)
        except TemplateNotFound:
            if self.render_directory(lookup, names):
                return 0
            raise
        if self.strict:
            raise UsageError("--strict applies to a directory, not to a single file")
        self.write(lookup.render(names, self.values()))
        return 0

    def render_directory(self, lookup: Lookup, names: "_ty.List[str]") -> bool:
        """Render the first name that is a directory into `--output`; False when
        none is. With no `--root`, a single directory on disk is the root.

        Everything is rendered before anything is written, so a failing
        template writes nothing.
        """
        if not self.roots and len(names) == 1 and os.path.isdir(names[0]):
            lookup = self.lookup_in([os.path.abspath(names[0])])
            candidates = [(names[0], "")]
        else:
            candidates = [(name, name) for name in names if name]
        values = self.values()
        for shown, directory in candidates:
            try:
                entries = lookup.render_tree(directory, values, strict=self.strict)
            except TemplateNotFound:
                continue
            self.check_destination(shown)
            write_tree(list(entries), self.output)
            return True
        return False

    def check_destination(self, directory: str) -> None:
        """:raises UsageError: `--output` cannot take the files of `directory`."""
        if self.output == "-":
            raise UsageError(
                f"{directory} is a directory: rendering it needs -o DIRECTORY"
            )
        if os.path.exists(self.output) and not os.path.isdir(self.output):
            raise UsageError(
                f"-o {self.output} is a file: {directory} is a directory, "
                "which renders into a directory"
            )

    def values(self) -> "_ty.Dict[str, _ty.Any]":
        """The data: the environment with `--env`, then `--data`, then each `--set`."""
        values: _ty.Dict[str, _ty.Any] = dict(os.environ) if self.environment else {}
        if self.data is not None:
            values.update(self.read_data())
        return merge(values, parse_assignments(self.assignments))

    def read_data(self) -> "_ty.Dict[str, _ty.Any]":
        try:
            if self.data == "-":
                loaded = json.load(sys.stdin)
            else:
                with open(self.data, encoding="utf-8") as handle:
                    loaded = json.load(handle)
        except ValueError as exc:
            raise UsageError(f"--data {self.data}: not JSON: {exc}") from exc
        if not isinstance(loaded, dict):
            raise UsageError(f"--data {self.data}: must hold a JSON object")
        return loaded

    def write(self, rendered: "_ty.Union[str, bytes]") -> None:
        """Bytes are written as they are; text as UTF-8 with its newlines unchanged."""
        data = rendered if isinstance(rendered, bytes) else rendered.encode("utf-8")
        if self.output == "-":
            sys.stdout.flush()
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        else:
            with open(self.output, "wb") as handle:
                handle.write(data)
