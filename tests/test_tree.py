"""A whole directory: which files are written, under which names, and where."""

import logging
import os
import stat
from pathlib import PurePosixPath

import pytest

from tplx import (
    Loader,
    SandboxError,
    SandboxLimits,
    TemplateNotFound,
    TreeEntry,
    TreeError,
    UndefinedError,
    write_tree,
)


def _rendered(entries):
    return {entry.path.as_posix(): entry.content for entry in entries}


def _files(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_templates_take_their_stem_and_other_files_are_copied(tree, tmp_path):
    pytest.importorskip("jinja2", reason="needs the 'jinja' extra")
    tree.write("site/boot.cfg.j2", "host={{ host }}\n{% include 'part.j2' %}")
    tree.write("part.j2", "from {{ host }}\r\n")
    tree.write("site/etc/net/ip.shtpl", "IP=%{IP}\n")
    tree.write("site/etc/logo.png", b"\x89PNG\x00\xff\r\n")
    tree.write("site/Makefile", "all:\r\n")
    loader = Loader([tree.root])

    entries = loader.render_tree("site", {"host": "web01"}, IP="10.0.0.5")
    out = tmp_path / "out"
    written = write_tree(entries, out)

    assert _files(out) == {
        "Makefile": b"all:\r\n",
        "boot.cfg": b"host=web01\nfrom web01\n",
        "etc/logo.png": b"\x89PNG\x00\xff\r\n",
        "etc/net/ip": b"IP=10.0.0.5\n",
    }
    assert [path.relative_to(out).as_posix() for path in written] == [
        "Makefile",
        "boot.cfg",
        "etc/logo.png",
        "etc/net/ip",
    ]


def test_an_entry_holds_text_or_bytes_and_its_origin(tree):
    tree.write("a.shtpl", "%{X}")
    tree.write("b.bin", b"\x00")
    first, second = Loader([tree.root]).render_tree("", X="1")
    assert first[:2] == (PurePosixPath("a"), "1")
    assert first.origin.endswith("a.shtpl") and not first.executable
    assert second[:2] == (PurePosixPath("b.bin"), b"\x00")


def test_search_paths_overlay_and_the_earlier_one_wins(tree, caplog):
    tree.write("site/a.shtpl", "root a")
    tree.write("site/b.shtpl", "root b")
    tree.write("debian/site/a.txt.bak", "kept")
    tree.write("debian/site/a.shtpl", "debian a")
    entries = Loader([tree.root]).render_tree("site", paths=["debian"], strict=True)
    assert _rendered(entries) == {"a": "debian a", "a.txt.bak": b"kept", "b": "root b"}
    assert not caplog.records


def test_two_files_of_one_name_the_loaders_choice_is_rendered(tree, caplog):
    pytest.importorskip("jinja2", reason="needs the 'jinja' extra")
    pytest.importorskip("mako", reason="needs the 'mako' extra")
    tree.write("a.mako", "mako")
    tree.write("a.j2", "jinja")
    tree.write("b.shtpl", "template")
    tree.write("b", "exact")
    lookup = Loader([tree.root]).lookup()

    with caplog.at_level(logging.WARNING, logger="tplx"):
        entries = _rendered(lookup.render_tree(""))

    assert entries == {"a": lookup.render("a"), "b": lookup.render("b")}
    messages = [record.getMessage() for record in caplog.records]
    assert len(messages) == 2 and all(m.endswith("; skipped") for m in messages)
    with pytest.raises(TreeError, match="are both"):
        lookup.render_tree("", strict=True)


def test_a_file_and_a_directory_of_one_name_keep_the_directory(tree, caplog):
    tree.write("a.shtpl", "file")
    tree.write("a/b.shtpl", "inside")
    loader = Loader([tree.root])
    assert _rendered(loader.render_tree("")) == {"a/b": "inside"}
    assert "a directory" in caplog.text
    with pytest.raises(TreeError):
        loader.render_tree("", strict=True)


def test_an_empty_tree_yields_and_writes_nothing(tree, tmp_path):
    (tree.root / "empty" / "nested").mkdir(parents=True)
    entries = list(Loader([tree.root]).render_tree("empty"))
    assert entries == []
    assert write_tree(entries, tmp_path / "out") == []
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("name", ["nope", "../templates", "a\\b", "C:/x", "f.shtpl"])
def test_a_directory_that_is_not_there_or_escapes_is_not_found(tree, name):
    tree.write("f.shtpl", "x")
    with pytest.raises(TemplateNotFound):
        Loader([tree.root]).render_tree(name)


def test_a_failing_template_leaves_earlier_files_and_no_part_of_its_own(tree, tmp_path):
    tree.write("a.shtpl", "fine")
    tree.write("b.shtpl", "start %{MISSING} end")
    tree.write("c.shtpl", "never")
    out = tmp_path / "out"
    with pytest.raises(UndefinedError):
        write_tree(Loader([tree.root]).render_tree(""), out)
    assert _files(out) == {"a": b"fine"}


@pytest.mark.parametrize("name", ["con.shtpl", "NUL", "x..shtpl", "Com1.txt"])
def test_a_source_name_that_is_not_safe_to_write_is_refused(tree, name):
    if os.name == "nt" and name.split(".")[0].upper() in ("CON", "NUL", "COM1"):
        source = _Folder("", [_File(name)])  # Windows will not create the file
        loader = Loader([source])
    else:
        tree.write(name, "x")
        loader = Loader([tree.root])
    with pytest.raises(TreeError, match="not a safe name"):
        loader.render_tree("")


@pytest.mark.parametrize(
    "name", ["..", "...", "a\\..\\b", "C:x", "trailing ", "dot.", "aux"]
)
def test_a_name_from_any_path_object_is_checked(name):
    for child in (_File(name), _Folder(name, [_File("f")])):
        with pytest.raises(TreeError):
            Loader([_Folder("", [child])]).render_tree("")


@pytest.mark.parametrize(
    "name", ["/etc/passwd", "../up", "a/../../up", "C:/x", "a\\b", "lpt1.txt", "."]
)
def test_an_entry_that_would_leave_the_destination_is_not_written(tmp_path, name):
    out = tmp_path / "out"
    with pytest.raises(TreeError):
        write_tree([TreeEntry(PurePosixPath(name), "x", "made up")], out)
    assert not out.exists() and not (tmp_path / "up").exists()


def test_an_existing_file_is_overwritten(tmp_path):
    (tmp_path / "f").write_bytes(b"a longer old content")
    write_tree([TreeEntry(PurePosixPath("f"), "new", "made up")], str(tmp_path))
    assert (tmp_path / "f").read_bytes() == b"new"


def _link(target, link):
    """A directory link: a symlink, or on Windows a junction."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link)


def test_a_link_leading_out_of_the_search_paths_is_left_out(tree, tmp_path, caplog):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_text("secret")
    tree.write("site/ok.shtpl", "ok")
    tree.write("partials/p.shtpl", "partial")
    _link(outside, tree.root / "site" / "out")
    _link(tree.root / "partials", tree.root / "site" / "in")
    _link(tree.root / "site", tree.root / "site" / "loop")
    loader = Loader([tree.root])

    assert _rendered(loader.render_tree("site")) == {"in/p": "partial", "ok": "ok"}
    assert "outside the search paths" in caplog.text and "links back" in caplog.text
    with pytest.raises(TreeError):
        loader.render_tree("site", strict=True)


def test_a_linked_file_leading_out_is_left_out(tree, tmp_path):
    (tmp_path / "secret").write_text("secret")
    tree.write("ok.shtpl", "ok")
    try:
        os.symlink(tmp_path / "secret", tree.root / "stolen")
    except OSError:
        pytest.skip("cannot create a symlink here")
    assert _rendered(Loader([tree.root]).render_tree("")) == {"ok": "ok"}


def test_a_link_in_the_destination_is_not_written_through(tmp_path):
    outside, out = tmp_path / "outside", tmp_path / "out"
    outside.mkdir()
    out.mkdir()
    _link(outside, out / "sub")
    with pytest.raises(TreeError, match="outside"):
        write_tree([TreeEntry(PurePosixPath("sub/f"), "x", "made up")], out)
    assert not list(outside.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="no executable bit on Windows")
def test_the_executable_bit_is_kept(tree, tmp_path):
    tree.write("run.shtpl", "#!/bin/sh\n").chmod(0o755)
    tree.write("plain", "x").chmod(0o644)
    out = tmp_path / "out"
    write_tree(Loader([tree.root]).render_tree(""), out)
    assert (out / "run").stat().st_mode & stat.S_IXUSR
    assert not (out / "plain").stat().st_mode & 0o111


def test_a_sandbox_refuses_an_engine_before_its_file_is_read(tree):
    tree.write("a.mako", "x")
    with pytest.raises(SandboxError):
        list(Loader([tree.root], sandbox=True).render_tree(""))


def test_a_tree_renders_in_the_sandboxs_worker(tree):
    tree.write("a.shtpl", "%{X}")
    tree.write("b.bin", b"\x00")
    loader = Loader([tree.root], sandbox=SandboxLimits(timeout=60))
    assert _rendered(loader.render_tree("", X="1")) == {"a": "1", "b.bin": b"\x00"}


# -- path objects that are not pathlib's ------------------------------------------------


class _Stat:
    st_mtime = 0.0

    def __init__(self, mode):
        self.st_mode = mode


class _File:
    """A readable file with no more of `pathlib` than the loader uses."""

    def __init__(self, name, data=b"x", mode=0o644, link=False):
        self.name, self.data, self.mode, self.link = name, data, mode, link
        path = PurePosixPath(name)
        self.stem, self.suffix = path.stem, path.suffix

    def is_file(self):
        return True

    def is_dir(self):
        return False

    def is_symlink(self):
        return self.link

    def read_bytes(self):
        return self.data

    def stat(self):
        return _Stat(self.mode)

    def __str__(self):
        return f"mem:/{self.name}"


class _Folder(_File):
    def __init__(self, name, children, link=False):
        super().__init__(name, link=link)
        self.children = children

    def is_file(self):
        return False

    def is_dir(self):
        return True

    def exists(self):
        return True

    def iterdir(self):
        return iter(self.children)


class _Target:
    """A destination that records what is done to it."""

    def __init__(self, log, parts=(), links=()):
        self.log, self.parts, self.links = log, parts, links

    def __truediv__(self, name):
        return _Target(self.log, self.parts + (name,), self.links)

    @property
    def parent(self):
        return _Target(self.log, self.parts[:-1], self.links)

    def is_symlink(self):
        return "/".join(self.parts) in self.links

    def mkdir(self, parents=False, exist_ok=False):
        self.log.append(("mkdir", "/".join(self.parts)))

    def write_bytes(self, data):
        self.log.append(("write", "/".join(self.parts), data))

    def stat(self):
        return _Stat(0o640)

    def chmod(self, mode):
        self.log.append(("chmod", "/".join(self.parts), mode))


def test_neither_side_needs_pathlib():
    source = _Folder(
        "",
        [
            _Folder("bin", [_File("run.shtpl", b"%{X}", mode=0o755)]),
            _File("linked", link=True),
            _Folder("far", [_File("f")], link=True),
        ],
    )
    log = []
    entries = Loader([source]).render_tree("", X="hi")
    written = write_tree(entries, _Target(log))

    assert [target.parts for target in written] == [("bin", "run")]
    assert log == [
        ("mkdir", "bin"),
        ("write", "bin/run", b"hi"),
        ("chmod", "bin/run", 0o750),
    ]


def test_a_destination_link_is_refused_on_any_path_object():
    log = []
    with pytest.raises(TreeError, match="is a link"):
        write_tree(
            [TreeEntry(PurePosixPath("sub/f"), "x", "made up")],
            _Target(log, links=("sub",)),
        )
    assert log == []
