# Command line

`pip install "tplx[cli,jinja]"` adds the `tplx` command (also `python -m tplx`).
Without the `cli` extra the command exits naming the extra.

```bash
tplx render templates/boot.cfg.j2 -s hostname=web01      # one file
tplx render boot.cfg -r templates -d host.json -o boot.cfg  # a name, data from JSON
tplx render web01.boot.cfg boot.cfg -r templates         # the first name found
tplx find boot.cfg -r templates                          # which file, which engine
tplx engines                                             # what is registered
tplx render nginx.conf -r templates --env -u debug       # envsubst from the environment
tplx render --tree site -o build -s hostname=web01       # a whole directory
```

```text
tplx [--version]
tplx render NAME... [-r ROOT]... [-p PATH]... [-u MODE] [--env] [-d FILE|-] [-s KEY=VALUE]... [-o FILE|-]
tplx render --tree DIRECTORY -o DEST [--strict] [-r ROOT]... [the other render options]
tplx find NAME... [-r ROOT]... [-p PATH]... [--format text|json | --json]     (alias: which)
tplx engines [--format text|json | --json]
```

- `NAME` is looked up in the roots; several names are tried in order and the
  first found wins. With no `-r`, a single `NAME` that is an existing file is
  that file, its directory the root.
- `-r/--root` (repeat; default `templates`), `-p/--path` (repeat; searched
  first, relative ones inside each root), `-u/--undefined` (`strict`,
  `lenient`, `debug`).
- `render`: `--env` starts the data from the environment variables;
  `-d/--data` a JSON object file or `-` for standard input over it;
  `-s/--set key=value` over it (repeat; `a.b=v` nests and merges into
  `--data`; a value `json:...` is JSON); `-o/--output` a file or `-`. Output
  is written as bytes, unchanged.
- `render --tree` renders every file under `DIRECTORY` into the directory
  `-o` names (required; keep it outside `DIRECTORY`): `boot.cfg.j2` becomes
  `boot.cfg`, a file no engine claims is copied under its own name. With no
  `-r`, an existing directory is itself the root; with `-r`, `DIRECTORY` is a
  name in the roots. Every file is rendered before the first is written, so a
  failing template writes nothing. Two files of one name, or a link leading
  out of the roots, are skipped with a warning; `--strict` makes that fail.
  See [whole directories](index.md#whole-directories).
- `find` prints `<origin>\t<Engine>`, or `{"origin", "engine"}` with `--json` (`--format json`).
- `engines` prints `<Engine>\t<suffixes>\t<priority>` per engine, highest
  priority first, or a JSON array with `--json` (`--format json`). JSON is
  indented by two spaces and keeps non-ASCII characters as they are.
- `render` and `find` also take `-v`/`-q` and `--loglevel [NAME:]LEVEL`.

Exit status: `0` done, `1` the operation failed (no such template, an engine
error, a file that cannot be read or written), `2` a usage error. A failure
prints `tplx: error: <message>` on standard error.
