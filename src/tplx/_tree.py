"""A directory of templates: which files it yields, and writing what they render."""

from __future__ import annotations

import logging
import os
import pathlib
from pathlib import PurePosixPath, PureWindowsPath
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from ._registry import template_extensions
from ._template import can_process_suffix
from .exceptions import TemplateNotFound, TreeError

LOGGER = logging.getLogger("tplx")

#: Names Windows gives to devices, with or without a suffix.
_DEVICES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"{port}{n}" for port in ("COM", "LPT") for n in "0123456789¹²³"]
)


class TreeEntry(NamedTuple):
    """One file of a rendered tree."""

    #: The name to write, relative to the destination.
    path: PurePosixPath
    #: The rendered text, or the bytes of a file a `BINARY` engine handled.
    content: "Union[str, bytes]"
    #: The source file's path or URI, for messages.
    origin: str
    #: True when the source file has an executable bit.
    executable: bool = False


class TreeFile(NamedTuple):
    """A file of a tree, found and named but not yet read."""

    path: PurePosixPath
    source: Any


def _unsafe(part: str) -> bool:
    """Is `part` a file name that, on some platform, is not a plain child?"""
    if not part or part[-1] in ". ":
        return True
    if "/" in part or "\\" in part or "\x00" in part or PureWindowsPath(part).drive:
        return True
    return part.split(".")[0].rstrip(" ").upper() in _DEVICES


def _inside(real: str, bases: "Sequence[str]") -> bool:
    """Is the resolved local path `real` one of `bases` or under one?"""
    real = os.path.normcase(real)
    for base in bases:
        base = os.path.normcase(base)
        if real == base or real.startswith(os.path.join(base, "")):
            return True
    return False


def _is_link(path: Any) -> bool:
    check = getattr(path, "is_symlink", None)
    return bool(check is not None and check())


class _Walk:
    """The files of one directory name, over every search path that holds it."""

    def __init__(
        self, engines: "Sequence[type]", bases: "List[str]", strict: bool
    ) -> None:
        self.engines = engines
        self.bases = bases
        self.strict = strict
        # Keys are casefolded parts, so names that differ only by case collide
        # on every platform. A file keeps the search path that gave it.
        self.files: "Dict[Tuple[str, ...], Tuple[int, TreeFile]]" = {}
        self.folders: "Dict[Tuple[str, ...], PurePosixPath]" = {}

    def skip(self, message: str) -> None:
        if self.strict:
            raise TreeError(message)
        LOGGER.warning("%s; skipped", message)

    def leaves(self, path: Any) -> bool:
        """Is `path` a link to somewhere outside every search path?"""
        if isinstance(path, pathlib.Path):
            real = os.path.realpath(path)
            return not _inside(real, self.bases)
        return _is_link(path)  # its target cannot be checked

    def rank(self, entry: Any) -> "Tuple[str, Tuple[bool, int, str]]":
        """The name `entry` is written as, and its place among files of that name.

        The order is the loader's: the exact name, then the highest engine
        priority, then the lowest file name.
        """
        for cls in self.engines:
            if can_process_suffix(cls, entry):
                claimed = template_extensions(cls) is not None
                name = entry.stem if claimed else entry.name
                return name, (name != entry.name, -int(cls.PRIORITY), entry.name)
        return entry.name, (False, 0, entry.name)

    def add(
        self,
        directory: Any,
        layer: int,
        parent: PurePosixPath,
        ancestors: "Set[str]",
    ) -> None:
        children: "List[Any]" = sorted(directory.iterdir(), key=lambda e: e.name)
        folders, groups = [], {}
        for child in children:
            if child.is_dir():
                folders.append(child)
            elif child.is_file():
                if self.leaves(child):
                    self.skip(f"{child} links outside the search paths")
                    continue
                name, order = self.rank(child)
                groups.setdefault(name.casefold(), []).append((order, name, child))
            else:
                self.skip(f"{child}: not a file or a directory (a broken link?)")
        for child in folders:
            self.add_folder(child, layer, parent, ancestors)
        for group in groups.values():
            self.add_file(sorted(group, key=lambda item: item[0]), layer, parent)

    def add_folder(
        self, child: Any, layer: int, parent: PurePosixPath, ancestors: "Set[str]"
    ) -> None:
        if _unsafe(child.name):
            raise TreeError(f"{child}: {child.name!r} is not a safe name to write")
        if self.leaves(child):
            self.skip(f"{child} links outside the search paths")
            return
        real = None
        if isinstance(child, pathlib.Path):
            real = os.path.normcase(os.path.realpath(child))
            if real in ancestors:
                self.skip(f"{child} links back to a directory that holds it")
                return
        key = _key(parent / child.name)
        if key in self.files:
            held = self.files[key][1]
            self.skip(f"{child} and {held.source} are both {held.path}")
            return
        path = self.folders.setdefault(key, parent / child.name)
        self.add(child, layer, path, ancestors | {real} if real else ancestors)

    def add_file(
        self, group: "List[Tuple[Any, str, Any]]", layer: int, parent: PurePosixPath
    ) -> None:
        _, name, source = group[0]
        if _unsafe(name):
            raise TreeError(f"{source}: {name!r} is not a safe name to write")
        for _, _, other in group[1:]:
            self.skip(f"{other} and {source} are both {parent / name}")
        key = _key(parent / name)
        if key in self.files:
            owner, held = self.files[key]
            # An earlier search path overrides it; in the same one, the two
            # come from directories whose names differ only by case.
            if owner == layer:
                self.skip(f"{source} and {held.source} are both {held.path}")
            return
        if key in self.folders:
            self.skip(f"{source} and a directory are both {self.folders[key]}")
            return
        self.files[key] = (layer, TreeFile(parent / name, source))


def _key(path: PurePosixPath) -> "Tuple[str, ...]":
    return tuple(part.casefold() for part in path.parts)


def find_files(
    directory: str,
    search_paths: "Sequence[Any]",
    engines: "Sequence[type]",
    strict: bool,
) -> "List[TreeFile]":
    """The files under `directory` in every search path, sorted by written name.

    :raises TemplateNotFound: no search path holds the directory.
    :raises TreeError: an unsafe name, or under `strict` a collision or a link
        that leads out.
    """
    parts = PurePosixPath(directory.lstrip("/")).parts
    bases = [
        os.path.realpath(path)
        for path in search_paths
        if isinstance(path, pathlib.Path)
    ]
    walk = _Walk(engines, bases, strict)
    found = False
    for layer, path in enumerate(search_paths):
        for part in parts:
            path = path / part
        if not path.exists() or not path.is_dir():
            continue
        found = True
        real = set()
        if isinstance(path, pathlib.Path):
            if walk.leaves(path):
                walk.skip(f"{path} links outside the search paths")
                continue
            real.add(os.path.normcase(os.path.realpath(path)))
        walk.add(path, layer, PurePosixPath(), real)
    if not found:
        raise TemplateNotFound(directory, f"no template directory {directory!r}")
    return sorted(
        (file for _, file in walk.files.values()), key=lambda file: file.path.parts
    )


def is_executable(path: Any) -> bool:
    """Does the file carry an executable bit? Never for a local file on Windows,
    where the bit is made up from the suffix."""
    if os.name == "nt" and isinstance(path, pathlib.Path):
        return False
    stat = getattr(path, "stat", None)
    if stat is None:
        return False
    return bool(getattr(stat(), "st_mode", 0) & 0o111)


def write_tree(entries: "Iterable[TreeEntry]", destination: Any) -> "List[Any]":
    """Write each entry under `destination` and return the paths written.

    `destination` is a local directory (`str` or `os.PathLike`) or any object
    with `pathlib`'s `/`, `parent`, `mkdir` and `write_bytes`; missing
    directories are created. Text is written as UTF-8 with its newlines
    unchanged, bytes as they are, and an existing file is overwritten in
    place. An executable entry gets the executable bit where the path has
    `stat` and `chmod`. Entries are taken one at a time: when producing or
    writing one fails, those before it stay written.

    :raises TreeError: an entry's name would not stay inside `destination`.
    :raises OSError: a file cannot be written.
    """
    if isinstance(destination, (str, os.PathLike)) and not hasattr(
        destination, "iterdir"
    ):
        destination = pathlib.Path(destination)
    written = []
    for entry in entries:
        target = _target(destination, PurePosixPath(entry.path))
        content = entry.content
        if isinstance(content, str):
            content = content.encode("utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        if entry.executable:
            _make_executable(target)
        written.append(target)
    return written


def _target(destination: Any, path: PurePosixPath) -> Any:
    """`path` under `destination`, refused when it could land anywhere else."""
    if not path.parts or any(_unsafe(part) for part in path.parts):
        raise TreeError(f"{str(path)!r} is not a safe name to write")
    local = isinstance(destination, pathlib.Path)
    target = destination
    for part in path.parts:
        target = target / part
        if not local and _is_link(target):
            raise TreeError(f"{target} is a link: {path} is not written through it")
    if local and not _inside(os.path.realpath(target), [os.path.realpath(destination)]):
        raise TreeError(f"{target} links outside {destination}")
    return target


def _make_executable(target: Any) -> None:
    """Add execute permission wherever `target` can be read, if it has modes."""
    if not hasattr(target, "stat") or not hasattr(target, "chmod"):
        return
    try:
        mode = target.stat().st_mode
        target.chmod(mode | ((mode & 0o444) >> 2))
    except NotImplementedError:
        pass
