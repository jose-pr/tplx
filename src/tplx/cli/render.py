"""`tplx render`: render a template, or with `--tree` a directory of them."""

from __future__ import annotations

import json
import os
import sys
import typing as _ty

from duho import UsageError

from .._tree import write_tree
from ._common import Command, merge, parse_assignments

__all__ = ["Render"]


class Render(Command):
    """Render a template, or a directory of them, with the data given."""

    _parsername_ = "render"
    _examples_ = [
        ("tplx render templates/boot.cfg.j2 -s hostname=web01", "render one file"),
        ("tplx render boot.cfg -r templates -d host.json", "render a name from a root"),
        ("tplx render web01.boot.cfg boot.cfg -r templates", "the first name found"),
        ("tplx render --tree site -o build -s hostname=web01", "a whole directory"),
        (
            "tplx render nginx.conf -r templates --env -u debug",
            "envsubst from the environment",
        ),
    ]

    names: _ty.List[str]
    "Template names tried in order, the first found wins; one file path when no --root is given"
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
    "Where the result goes: a file path, or - for standard output"
    ("--output", "-o")

    tree: bool = False
    "Render every file under one directory into the directory --output names"
    ("--tree",)

    strict: bool = False
    "With --tree, fail on two files with one name or a link leading out"
    ("--strict",)

    def __call__(self) -> int:
        if self.tree:
            return self.render_tree()
        if self.strict:
            raise UsageError("--strict goes with --tree")
        lookup, names = self.resolve(self.names)
        rendered = lookup.render(names, self.values())
        self.write(rendered)
        return 0

    def render_tree(self) -> int:
        """Render everything before writing, so a failing template writes nothing."""
        if len(self.names) != 1:
            raise UsageError("--tree takes one directory")
        if self.output == "-":
            raise UsageError("--tree needs --output with a directory")
        (directory,) = self.names
        roots = list(self.roots)
        if not roots and os.path.isdir(directory):
            roots, directory = [os.path.abspath(directory)], ""
        lookup = self.lookup_in(roots)
        entries = lookup.render_tree(directory, self.values(), strict=self.strict)
        write_tree(list(entries), self.output)
        return 0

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
