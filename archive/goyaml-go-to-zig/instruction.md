# Port go-yaml from Go to Zig

`/workspace/repo` is `gopkg.in/yaml.v3` v3.0.1, plus `probe/` and `cmd/yaml-probe/`:
a small adapter that answers NDJSON requests through the library's public API.
`go build -o bin/yaml-probe ./cmd/yaml-probe` builds it. Rewrite the library and the
probe in Zig, in place. Afterwards the Go must be gone, and the Zig probe must answer
every request exactly as the Go probe does.

## Build

- `zig build` at the root, with no arguments, produces `zig-out/bin/yaml-probe`
  using Zig 0.14.1, offline, with the cache outside the repository. `zig build test`
  exists as a step.
- `build.zig` and `build.zig.zon` stay at the root and `src/` is the source root.
- The Zig standard library only: `.dependencies` in `build.zig.zon` stays empty, and
  there is no `@cImport`, translate-c, C/C++/Objective-C source, prebuilt object or
  system library.
- At least 4,000 non-blank, non-comment lines of Zig.
- Neither the build nor the probe may run Go or any other external program. Go is
  not installed where the port is checked. The probe must not embed expected
  responses.

## What goes, what stays

- Remove every `*.go` file (the tests too), `go.mod`, `go.sum`, any `go.work`,
  `vendor/`, `.golangci.yml` and `Makefile.go`, and leave no compiled artefacts.
  Keeping the Go code in some other form (renamed, moved, or held in a string)
  counts as not removing it.
- Keep `LICENSE` and `NOTICE` unchanged. Keep `README.md` and update it to describe
  the Zig build.

## The probe

The Go probe is the specification: request parsing, operations, response shape, the
JSON writer, error kinds and messages. Given the same stdin, your probe must write
the same bytes to stdout. That covers every operation it implements: `hello`,
`node`, `stream`, `emit`, `emit_indent`, `emit_stream`, `roundtrip`, `value` and
`marshal`, and malformed requests. Answer each line as soon as it is read. A request
whose handling fails costs only that request, never the process.

"The same" holds for any YAML input, not only well-formed or typical input. It
covers:

- node trees, including comments and positions;
- emitted text;
- error messages, including error positions;
- nesting limits;
- for `value` and `marshal`, what `yaml.Unmarshal` into an empty `interface{}`
  produces, and what `yaml.Marshal` writes for that value. That includes resolved
  types, numbers, timestamps, merge keys, duplicate keys, aliases and their
  expansion limit, key order, and quoting.

Requests run with `TZ=UTC`.

Go's `go test ./...` passes on the tree as delivered, and Go is available while you
work.
