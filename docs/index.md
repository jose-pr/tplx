# tplx

Render a tree of templates where **each file's suffix picks its engine and its
stem names what it renders**: `boot.cfg.j2` is Jinja, `boot.cfg.mako` is mako,
and both answer to `boot.cfg`. A file no engine claims is copied byte for byte.

## Installation

```bash
pip install tplx
```

| Engine | Suffixes | Install | Undefined names | Includes |
| --- | --- | --- | --- | --- |
| Jinja | `.j2` `.jinja` `.jinja2` | `tplx[jinja]` | strict, lenient, debug | `{% include %}` `{% extends %}` `{% import %}` `{% from %}` |
| mako | `.mako` | `tplx[mako]` | strict, lenient (`debug` is lenient) | `<%include/>` `<%inherit/>` `<%namespace/>` |
| Liquid | `.liquid` | `tplx[liquid]` | strict, lenient, debug | `{% include %}` `{% render %}` |
| Handlebars | `.hbs` `.handlebars` | `tplx[handlebars]` | always empty | `{{> name}}` |
| Mustache | `.mustache` | `tplx[mustache]` | always empty | `{{> name}}` |
| Cheetah | `.cheetah` | `tplx[cheetah]` | strict, lenient, debug | `#include "name"` |
| Go (`text/template`) | `.tmpl` `.gotmpl` | `tplx[go]`, Python 3.11+ | strict; otherwise `<no value>` | `{{template "name" .}}` |
| ERB | `.erb` | `ruby` on `PATH` | Ruby's `nil` | — |
| EPP | `.epp` | `puppet` on `PATH` | Puppet's `undef` | — |
| shell (`%{NAME}`) | `.shtpl` | — | strict, lenient, debug | — |
| envsubst (`$NAME`, GNU, a8m or drone) | `.envsubst` `.template` | — | strict, lenient, debug | — |
| copy | any other | — | n/a: the bytes as stored | — |

Each library-backed engine is an extra of that name; the `cli` extra adds the
[`tplx` command](cli.md).

## 30-second tour

```python
from tplx import Loader

loader = Loader(["templates"])
text = loader.render("boot.cfg", {"hostname": "web01"}, release="13")
```

`boot.cfg` finds `templates/boot.cfg.j2` (or `.mako`, `.liquid`, `.shtpl`,
...), and the suffix decides which engine renders it. Includes inside it search
the same roots.

## Whole directories

```python
from tplx import Loader, write_tree

entries = Loader(["templates"]).render_tree("debian", {"hostname": "web01"})
write_tree(entries, "build")
```

`render_tree` yields one `TreeEntry` per file under the directory (its name,
the rendered text or the bytes to copy, and whether it is executable), and
`write_tree` writes them to a local directory or any `pathlib`-like path.

- A file an engine claims is written under its stem (`boot.cfg.j2` as
  `boot.cfg`); any other keeps its name and bytes. Keep partials outside the
  directory, or they are written too.
- Search paths holding the directory are overlaid, the earlier one winning.
- Two files of one name in a directory: the one `render` would choose is used,
  the other skipped with a warning (`strict=True` raises `TreeError`).
- A link leading out of the search paths is left out the same way, and a name
  that could not stay inside the destination is refused.
- Each file is rendered in full before it is written. A failing template
  leaves the earlier files written; `write_tree(list(entries), ...)` writes
  nothing instead.

## Each engine keeps its defaults

tplx picks the engine; it does not change how that engine behaves. Write a
template the way its engine's own documentation says. The difference most
likely to surprise in a generated file is escaping:

| Engine | A plain value tag writes | For the value as it is |
| --- | --- | --- |
| Handlebars | HTML-escaped (`&` is `&amp;`) | `{{{x}}}` |
| Mustache | HTML-escaped | `{{{x}}}` or `{{& x}}` |
| Jinja, mako, Liquid, ERB, EPP, shell | the value as it is | — |

## Trust

Templates and their roots are trusted, in every engine alike: Jinja and
mako run Python, ERB and EPP run Ruby and Puppet. What tplx guards is the
template **name**: one that would leave the search paths (`..`, a backslash,
a drive) is refused.

## Values and untrusted templates

`tplx.eval("{{ port + 1 }}", {"port": 80}, engine="jinja")` is `81`,
`"Test {{ port }}"` is `"Test 80"` and `"web01.lan"` comes back untouched: one
call per value read from a document, in any engine's syntax (`engine="jinja"`,
`"liquid"`, `"go"`, ...). A template that is one expression keeps its type;
any other renders to text. With no `engine`, `tplx.DEFAULT_ENGINE` is the
shell syntax with `$` (`${HOST:-localhost}`), which is sandboxed and needs no
extra. `Loader.compile` compiles a
string template, cached, and `Template.references()` lists the names it
reads. `Loader(sandbox=True)` renders templates you do not trust: only the
engines that can be sandboxed (Jinja's `SandboxedEnvironment`, Liquid,
Mustache, Handlebars, Go, shell, envsubst, copy) take part, and a file another
engine claims is refused before it is read. `Loader(sandbox=SandboxLimits(timeout=5,
max_memory=256 * 2**20))` also bounds time and memory: the renders run in a worker
process the operating system holds to them.

## Learn more

- [Command line](cli.md)
- [API reference](api/reference.md)
- [Changelog](changelog.md)
