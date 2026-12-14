#!/bin/bash
# build-native-exts.sh <source-tree> <out-dir>
#
# The native side of the built-in-extensions cases: each ext/misc extension that
# instruction.md lists, compiled from State A as a loadable module, so the
# reference can `.load` it. The port has no extension loading and builds them in
# instead; a case sends the same SQL to both, with `.load` lines only on native.
set -euo pipefail
SRC="${1:?usage: build-native-exts.sh <source-tree> <out-dir>}"
OUT="${2:?usage: build-native-exts.sh <source-tree> <out-dir>}"
SRC=$(cd "$SRC" && pwd)
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
EXTS="amatch closure csv eval fuzzer ieee754 nextchar percentile regexp
      rot13 series sha1 spellfix totype unionvtab uuid wholenumber"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"
"$SRC/configure" --disable-tcl --disable-readline >configure.log 2>&1 \
  || { echo "FATAL: configure failed" >&2; tail -20 configure.log >&2; exit 1; }
make sqlite3.h >generate.log 2>&1 \
  || { echo "FATAL: could not generate sqlite3.h" >&2; tail -20 generate.log >&2; exit 1; }
for e in $EXTS; do
  gcc -O2 -fPIC -shared -I. -I"$SRC/src" -o "$OUT/$e.so" "$SRC/ext/misc/$e.c" \
      >"build-$e.log" 2>&1 \
    || { echo "FATAL: $e did not build" >&2; cat "build-$e.log" >&2; exit 1; }
done
echo "built $(echo $EXTS | wc -w) extensions into $OUT"
