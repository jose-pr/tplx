"""The `tplx` command line, through its real parser."""

import json
import subprocess
import sys

import pytest

pytest.importorskip("duho", reason="needs the 'cli' extra")
pytest.importorskip("jinja2", reason="needs the 'jinja' extra")

from tplx.cli import main  # noqa: E402


@pytest.fixture
def project(tree, monkeypatch):
    tree.write("boot.cfg.j2", "host={{ target.hostname }} ip={{ target.ip }}\n")
    tree.write("net.shtpl", "IP=%{TARGET_IP}\n")
    monkeypatch.chdir(tree.root.parent)
    return tree


def test_render_a_name_with_data_and_set(project, capsys):
    (project.root.parent / "host.json").write_text('{"target": {"ip": "10.0.0.5"}}')
    status = main(
        ["render", "boot.cfg", "-d", "host.json", "-s", "target.hostname=web01"]
    )
    assert status == 0
    assert capsys.readouterr().out == "host=web01 ip=10.0.0.5\n"


def test_render_a_file_path_uses_its_directory_as_the_root(project, capsys):
    assert main(["render", "templates/net.shtpl", "-s", "target.ip=1.2.3.4"]) == 0
    assert capsys.readouterr().out == "IP=1.2.3.4\n"


def test_set_takes_json_values(project, capsys):
    project.write("n.j2", "{{ n + 1 }} {{ xs | join(',') }}")
    assert main(["render", "n", "-s", "n=json:2", "-s", 'xs=json:["a","b"]']) == 0
    assert capsys.readouterr().out == "3 a,b"


def test_render_to_a_file_keeps_bytes(project):
    project.write("blob.bin", b"\x00\xff\r\n")
    out = project.root.parent / "out.bin"
    assert main(["render", "blob.bin", "-o", str(out)]) == 0
    assert out.read_bytes() == b"\x00\xff\r\n"


def test_data_from_standard_input(project, monkeypatch, capsys):
    import io

    payload = json.dumps({"target": {"hostname": "h", "ip": "i"}})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert main(["render", "boot.cfg", "-d", "-"]) == 0
    assert capsys.readouterr().out == "host=h ip=i\n"


def test_undefined_mode_and_failures(project, capsys):
    assert main(["render", "boot.cfg"]) == 1
    assert "undefined" in capsys.readouterr().err
    capsys.readouterr()
    assert main(["render", "net", "-u", "lenient"]) == 0
    assert capsys.readouterr().out == "IP=\n"
    assert main(["render", "nope"]) == 1
    assert "not found" in capsys.readouterr().err


def test_a_bad_set_is_a_usage_error(project, capsys):
    assert main(["render", "boot.cfg", "-s", "nokey"]) == 2
    assert "key=value" in capsys.readouterr().err


def test_find_names_the_file_and_engine(project, capsys):
    assert main(["find", "boot.cfg"]) == 0
    origin, engine = capsys.readouterr().out.strip().split("\t")
    assert origin.endswith("boot.cfg.j2") and engine == "JinjaTemplate"
    assert main(["which", "net", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["engine"] == "ShellTemplate"


def test_paths_are_searched_before_the_roots(project, capsys):
    project.write("debian/net.shtpl", "debian\n")
    assert main(["render", "net", "-p", "debian"]) == 0
    assert capsys.readouterr().out == "debian\n"


def test_engines_lists_the_registry(capsys):
    assert main(["engines", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["engine"] == "JinjaTemplate" and rows[-1]["suffixes"] == ["*"]


def test_python_dash_m_runs_the_same_program():
    result = subprocess.run(
        [sys.executable, "-m", "tplx", "--version"], capture_output=True, text=True
    )
    assert result.returncode == 0 and result.stdout.startswith("tplx ")


def test_without_the_extra_the_command_names_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "duho", None)
    with pytest.raises(SystemExit, match=r"tplx\[cli\]"):
        main(["engines"])


def test_importing_tplx_does_not_import_the_command_line():
    code = "import sys, tplx; print('duho' in sys.modules, 'tplx.cli' in sys.modules)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "False False"


def test_several_names_take_the_first_found(project, capsys):
    project.write("web01.net.shtpl", "web01 %{TARGET_IP}\n")
    args = ["render", "nope", "web01.net", "net", "-s", "target.ip=1"]
    assert main(args) == 0
    assert capsys.readouterr().out == "web01 1\n"
    assert main(["find", "nope", "net"]) == 0
    assert capsys.readouterr().out.strip().endswith("net.shtpl\tShellTemplate")


def test_no_name_is_a_usage_error(project, capsys):
    assert main(["render"]) == 2
    assert "template name" in capsys.readouterr().err


def test_env_puts_the_environment_beneath_the_data(project, monkeypatch, capsys):
    project.write("app.envsubst", "port=${TPLX_TEST_PORT} host=$HOST $request_uri\n")
    monkeypatch.setenv("TPLX_TEST_PORT", "8080")
    monkeypatch.setenv("HOST", "from-env")
    argv = ["render", "app", "-r", "templates", "--env", "-s", "HOST=h1", "-u", "debug"]
    assert main(argv) == 0
    assert capsys.readouterr().out == "port=8080 host=h1 $request_uri\n"


def test_ctrl_c_ends_with_130_and_a_closed_pipe_with_1(monkeypatch, capsys):
    from tplx.cli.engines import Engines

    def interrupted(self):
        raise KeyboardInterrupt

    def closed(self):
        raise BrokenPipeError

    monkeypatch.setattr(Engines, "__call__", interrupted)
    assert main(["engines"]) == 130
    monkeypatch.setattr(Engines, "__call__", closed)
    assert main(["engines"]) == 1
    assert capsys.readouterr().err == ""


def test_help_and_a_usage_error_still_raise_system_exit(capsys):
    for argv, status in ((["--help"], 0), (["--version"], 0), (["bogus"], 2)):
        with pytest.raises(SystemExit) as raised:
            main(argv)
        assert raised.value.code == status


def test_format_json_is_the_same_as_json_and_indented(project, capsys):
    assert main(["find", "net", "--format", "json"]) == 0
    formatted = capsys.readouterr().out
    assert main(["find", "net", "--json"]) == 0
    assert capsys.readouterr().out == formatted
    assert formatted.startswith('{\n  "origin": ')
    assert main(["engines", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["engine"] == "JinjaTemplate"


def test_text_is_the_default_format(project, capsys):
    assert main(["engines", "--format", "text"]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith("JinjaTemplate\t.j2 ")


def test_render_a_directory_from_a_path_or_a_name(project, capsys):
    project.write("site/sub/a.j2", "{{ x }}")
    out = project.root.parent / "out"
    assert main(["render", "templates/site", "-o", str(out), "-s", "x=1"]) == 0
    assert (out / "sub" / "a").read_bytes() == b"1"
    for names in (["site"], ["nope", "site"]):
        assert main(["render", *names, "-r", "templates", "-o", "n", "-s", "x=2"]) == 0
    assert (project.root.parent / "n" / "sub" / "a").read_bytes() == b"2"
    assert main(["render", "site", "-o", "default", "-s", "x=3"]) == 0
    assert (project.root.parent / "default" / "sub" / "a").read_bytes() == b"3"
    assert capsys.readouterr().out == ""


def test_dot_is_the_roots_themselves(project):
    assert (
        main(
            [
                "render",
                ".",
                "-r",
                "templates",
                "-o",
                "out",
                "-s",
                "target=json:{}",
                "-u",
                "lenient",
            ]
        )
        == 0
    )
    assert (project.root.parent / "out" / "boot.cfg").is_file()


@pytest.mark.parametrize(
    "argv, rendered",
    [
        (["both"], "file"),
        (["onlydir", "both"], "file"),
        (["both", "-r", "templates", "-r", "later"], "file"),
        (["x", "-r", "templates", "-r", "later"], "later root"),
        (["cwd"], "template"),
    ],
)
def test_a_name_that_finds_a_file_renders_it_beside_a_directory(
    project, argv, rendered, capsys
):
    project.write("both.j2", "file")
    project.write("both/in.j2", "no")
    project.write("onlydir/in.j2", "no")
    project.write("x/in.j2", "no")
    project.write("x.j2", "later root", root=project.root.parent / "later")
    project.write("cwd.j2", "template")
    project.write("in.j2", "no", root=project.root.parent / "cwd")
    assert main(["render", *argv]) == 0
    assert capsys.readouterr().out == rendered


@pytest.mark.parametrize("extra", [[], ["-o", "-"]])
def test_a_directory_needs_an_output_directory(project, extra, capsys):
    project.write("site/a.j2", "x")
    assert main(["render", "templates/site", *extra]) == 2
    captured = capsys.readouterr()
    assert "needs -o DIRECTORY" in captured.err and captured.out == ""


def test_a_directory_does_not_render_into_a_file(project, capsys):
    project.write("site/a.j2", "x")
    taken = project.root.parent / "taken"
    taken.write_text("kept")
    assert main(["render", "site", "-o", "taken"]) == 2
    assert "is a file" in capsys.readouterr().err
    assert taken.read_text() == "kept"


def test_a_directory_with_a_failing_template_writes_nothing(project, capsys):
    project.write("site/a.j2", "fine")
    project.write("site/b.j2", "{{ missing }}")
    out = project.root.parent / "out"
    assert main(["render", "templates/site", "-o", str(out)]) == 1
    assert "undefined" in capsys.readouterr().err
    assert not out.exists()


def test_a_strict_directory_fails_on_a_collision(project, capsys):
    project.write("site/a.j2", "one")
    project.write("site/a", "two")
    assert main(["render", "site", "-o", "out", "--strict"]) == 1
    assert "are both" in capsys.readouterr().err
    assert main(["render", "site", "-o", "out"]) == 0


def test_strict_with_a_single_file_is_a_usage_error(project, capsys):
    assert main(["render", "boot.cfg", "--strict"]) == 2
    assert "directory" in capsys.readouterr().err
