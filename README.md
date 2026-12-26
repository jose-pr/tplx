# tplx

[![Version](https://img.shields.io/pypi/v/tplx.svg)](https://pypi.org/project/tplx/)
[![Python versions](https://img.shields.io/pypi/pyversions/tplx.svg)](https://pypi.org/project/tplx/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/jose-pr/tplx/blob/main/LICENSE)
[![Docs](https://img.shields.io/badge/docs-latest-blue.svg)](https://jose-pr.github.io/tplx/)
[![CI](https://img.shields.io/github/actions/workflow/status/jose-pr/tplx/test.yml)](https://github.com/jose-pr/tplx/actions/workflows/test.yml)

Render a tree of templates where **each file's suffix picks its engine and its
stem names what it renders**: `boot.cfg.j2` is Jinja, `boot.cfg.mako` is mako,
and both answer to `boot.cfg`. A file no engine claims is copied byte for byte.
Documentation: <https://jose-pr.github.io/tplx/>.

## Features

- **A whole directory at once** — every template under it rendered and every
  other file copied, into a local or `pathlib`-like destination.
- **One call for every engine** — Jinja, mako, Liquid, Handlebars, Mustache,
  Go's `text/template`, Cheetah, ERB, EPP, envsubst (as GNU, a8m or drone) and a `%{NAME}` shell-style
  engine, each rendering the same data.
- **Name by stem, dispatch by suffix** — a caller asks for `boot.cfg`; the file
  found decides the engine.
- **Several search roots**, local or remote, searched in order, plus
  per-caller candidate names and paths (`web01.boot.cfg` before `boot.cfg`).
- **Includes that search the same way** — `{% include %}`, `<%include/>`,
  `{{> partial}}` and the rest resolve through the lookup that loaded the file.
- **One undefined-variable policy** (`strict`, `lenient`, `debug`) that means
  the same thing in every engine that can honour it.
- **Your encoding of the data** — a `DataEncoder` subclass decides what is a
  structure and how values are written and flattened for the engines that
  cannot run Python.
- **Byte-exact fallback** — an unclaimed file is copied as it is, never decoded.
- **Pluggable** — an engine is a class with a suffix list and a priority,
  registered directly or through the `tplx.engines` entry point, and checked by
  the shipped `tplx.testing.EngineContract` suite.
- **Nothing required** — each engine's library is an extra, imported only when a
  file needs it.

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

Each library-backed engine is an extra of that name (`pip install
"tplx[jinja,mako]"`); the `cli` extra adds the `tplx` command.

Each engine keeps its own syntax and defaults. In particular Handlebars and
Mustache HTML-escape `{{x}}` (`&` becomes `&amp;`), as their specifications
say; write `{{{x}}}` for the value as it is. The other engines write values
unescaped.

Templates and their roots are trusted, in every engine alike: Jinja and
mako run Python, ERB and EPP run Ruby and Puppet. What tplx guards is the
template **name**: one that would leave the search paths (`..`, a backslash,
a drive) is refused.

## Quick start

```python
from tplx import Loader

loader = Loader(["templates"])
text = loader.render("boot.cfg", {"hostname": "web01"}, release="13")
```

A whole directory renders with the same data, each file under its stem:

```python
from tplx import write_tree

write_tree(loader.render_tree("debian", hostname="web01"), "build")
```

A caller with its own search order binds it once; includes follow it:

```python
lookup = loader.lookup(
    candidates=lambda name: [f"web01.{name}", name],
    paths=["debian"],  # templates/debian/ before templates/
)
text = lookup.render("boot.cfg", hostname="web01")
```

Filters, helpers and options go to each engine's own environment:

```python
import shlex

from tplx import JinjaTemplate, Loader

loader = Loader(
    ["templates"],
    configure={JinjaTemplate: lambda env: env.filters.update(quote=shlex.quote)},
)
```

Values, too: `tplx.eval` gives what a value read from a document stands for. A
template that is one expression keeps its type, any other renders to text,
and text with no syntax comes back as it is. `Loader(sandbox=True)` renders
templates written by someone you do not trust:

```python
import tplx

tplx.eval("{{ port + 1 }}", {"port": 80}, engine="jinja")        # 81, an int
tplx.eval("{{ xs | sort }}", {"xs": [3, 1]}, engine="jinja")     # [1, 3]
tplx.eval("Test {{ port }}", {"port": 80}, engine="jinja")       # "Test 80"
tplx.eval("web01.lan", {}, engine="jinja")                       # as it is
tplx.eval("${HOST:-localhost}:${PORT}", {"port": 80})            # "localhost:80"
untrusted = tplx.Loader(["uploads"], sandbox=True)               # Jinja, Liquid, Go, ...
```

## Command line

```bash
pip install "tplx[cli,jinja]"
tplx render templates/boot.cfg.j2 -s hostname=web01      # one file
tplx render boot.cfg -r templates -d host.json -o boot.cfg  # a name, data from JSON
tplx render web01.boot.cfg boot.cfg -r templates         # the first name found
tplx find boot.cfg -r templates                          # which file, which engine
tplx engines                                             # what is registered
tplx render nginx.conf -r templates --env -u debug       # envsubst from the environment
tplx render --tree site -o build -s hostname=web01       # a whole directory
```

`-s a.b=v` nests and merges into `--data`; `-s n=json:3` passes JSON. Exit
status: `0` done, `1` the template or an engine failed, `2` a usage error.

## API overview

| Module | Purpose |
| --- | --- |
| `tplx` | `Loader`, `Lookup`, the engines, the `Template` contract and the registry |
| `tplx.exceptions` | `TplxError` and its subclasses |
| `tplx.engines` | the shipped engine classes |
| `tplx.testing` | `EngineContract`, the suite every engine passes |
| `tplx.cli` | the `tplx` command (`cli` extra) |

## Development

```bash
python -m venv .venv/3.14
.venv/3.14/bin/python -m pip install -e ".[dev,docs]"   # Scripts/ on Windows
.venv/3.14/bin/python -m pytest -q -rs
```

### Releasing

This project follows [Semantic Versioning](https://semver.org/) and keeps a
[`CHANGELOG.md`](https://github.com/jose-pr/tplx/blob/main/CHANGELOG.md).
Pushing a tag matching `v*` triggers the release workflow: test and
dependency-floor gates → build (checking the tag names the version built) →
an installed-wheel smoke test and a strict docs build as gates → GitHub
release → publish. The release workflow never deploys the docs site
itself: for a final release its last job dispatches the docs workflow at the
tag, which owns every Pages deploy.

## License

MIT — see [LICENSE](https://github.com/jose-pr/tplx/blob/main/LICENSE).
