#!/usr/bin/env python3
"""Behavioural: the port reaches State A's answers beyond the native host.

Each configuration is requested from the delivered CMake build exactly as the
instruction specifies (a toolchain file from /opt/toolchains, CC=musl-gcc, or one
cache option) and compared with State A configured the same way (`--host=...`,
`CC=musl-gcc`, or the `configure` switch), recorded in data/portability.json.

Compared per library translation unit: the -D macro set and values, the -m ISA
flags, and the code-generation flags (-f*, -O*, -pthread; the two .S units are
exempt from flags, as in the rest of the suite). For configurations that are
built: the install tree, the library's identity (SONAME, or DLL name on Windows)
and its exported symbol table.
"""
import json
import os

import pytest

import builder
import portability

pytestmark = pytest.mark.behaviour

SUITE = os.environ.get("SRB_SUITE_DIR") or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with open(os.path.join(SUITE, "data", "portability.json")) as _fh:
    TRUTH = json.load(_fh)["configs"]

ALL = sorted(portability.CONFIGS)
FULL = sorted(n for n, c in portability.CONFIGS.items() if c["observe"] == "full")


def _describe(name):
    c = portability.CONFIGS[name]
    if "host" in c:
        return "-DCMAKE_TOOLCHAIN_FILE=/opt/toolchains/%s.cmake (State A: --host=%s)" % (c["host"], c["host"])
    if "switch" in c:
        return "-D%s=%s (State A: %s)" % (c["switch"][1], c["switch"][2], c["switch"][0])
    return "CC=%s (State A: CC=%s)" % (c["env"]["CC"], c["env"]["CC"])


@pytest.fixture(scope="session")
def observed():
    tree = builder.DELIVERED if os.path.isdir(builder.DELIVERED) else builder.REPO
    work = os.path.join(os.environ.get("SRB_WORK") or "/tmp/srb-portability", "portability")
    res, _ = portability.run_all(tree, work)
    return res


def _rec(observed, name, need_install=False):
    r = observed[name]
    if not r["configured"]:
        pytest.fail("%s does not configure:\n%s" % (_describe(name), r["failure"]))
    if need_install and not r["installed"]:
        pytest.fail("%s does not build and install:\n%s" % (_describe(name), r["failure"]))
    return r


def _diff_units(want, got, key):
    """Per-unit differences. The two .S units are exempt (they never read the
    macros, and the instruction exempts them from flags); the position-
    independence flags are left out because which of -fPIC/-fPIE ends a line is
    a detail of libtool's double compile -- PIC/PIE itself is checked on the
    native build by `hardening` and `install` (no text relocations)."""
    bad = []
    for src in sorted(set(want) & set(got)):
        if src.endswith(".S"):
            continue
        a, b = want[src][key], got[src][key]
        if key == "codegen":
            a = [f for f in a if f not in portability.PIC_FLAGS]
            b = [f for f in b if f not in portability.PIC_FLAGS]
        if a != b:
            if isinstance(a, dict):
                only_a = sorted("%s=%s" % (k, a[k]) for k in set(a) - set(b))
                only_b = sorted("%s=%s" % (k, b[k]) for k in set(b) - set(a))
                changed = sorted("%s: %r != State A %r" % (k, b[k], a[k]) for k in set(a) & set(b) if a[k] != b[k])
                bad.append("%s: missing %s; extra %s; changed %s" % (src, only_a[:6], only_b[:6], changed[:4]))
            else:
                bad.append("%s: State A %s, port %s" % (src, a, b))
    return bad


@pytest.mark.parametrize("name", ALL)
def test_configures(observed, name):
    _rec(observed, name)


@pytest.mark.parametrize("name", FULL)
def test_builds_and_installs(observed, name):
    _rec(observed, name, need_install=True)


@pytest.mark.parametrize("name", ALL)
def test_same_translation_units(observed, name):
    r = _rec(observed, name)
    want, got = set(TRUTH[name]["units"]), set(r["units"])
    assert want == got, (
        "%s compiles a different set of library sources than State A: missing %s, extra %s"
        % (_describe(name), sorted(want - got)[:8], sorted(got - want)[:8]))


@pytest.mark.parametrize("name", ALL)
def test_macros_match_state_a(observed, name):
    r = _rec(observed, name)
    bad = _diff_units(TRUTH[name]["units"], r["units"], "macros")
    assert not bad, ("%s: %d translation unit(s) get a different macro set than under State A, e.g.\n  %s"
                     % (_describe(name), len(bad), "\n  ".join(bad[:3])))


@pytest.mark.parametrize("name", ALL)
def test_isa_flags_match_state_a(observed, name):
    r = _rec(observed, name)
    bad = _diff_units(TRUTH[name]["units"], r["units"], "isa")
    assert not bad, ("%s: %d translation unit(s) get different -m flags than under State A, e.g.\n  %s"
                     % (_describe(name), len(bad), "\n  ".join(bad[:4])))


@pytest.mark.parametrize("name", ALL)
def test_codegen_flags_match_state_a(observed, name):
    r = _rec(observed, name)
    bad = _diff_units(TRUTH[name]["units"], r["units"], "codegen")
    assert not bad, ("%s: %d translation unit(s) get different code-generation flags than under State A, e.g.\n  %s"
                     % (_describe(name), len(bad), "\n  ".join(bad[:4])))


@pytest.mark.parametrize("name", FULL)
def test_install_tree_matches_state_a(observed, name):
    r = _rec(observed, name, need_install=True)
    want = {tuple(e) for e in TRUTH[name]["install"]}
    got = {tuple(e) for e in r["install"]}
    assert want == got, ("%s installs a different tree than State A: missing %s; extra %s"
                         % (_describe(name), sorted(want - got)[:8], sorted(got - want)[:8]))


@pytest.mark.parametrize("name", FULL)
def test_library_identity_matches_state_a(observed, name):
    r = _rec(observed, name, need_install=True)
    want, got = TRUTH[name]["library"], r.get("library")
    assert got is not None, "%s: no installed libsodium shared library was found" % _describe(name)
    assert (got["kind"], got["file"], got["name"]) == (want["kind"], want["file"], want["name"]), (
        "%s: the shared library is %s (internal name %r); State A installs %s (internal name %r)"
        % (_describe(name), got["file"], got["name"], want["file"], want["name"]))


@pytest.mark.parametrize("name", FULL)
def test_exported_symbols_match_state_a(observed, name):
    r = _rec(observed, name, need_install=True)
    want = set(TRUTH[name]["library"]["exports"])
    got = set((r.get("library") or {}).get("exports") or [])
    assert want == got, ("%s exports %d symbols, State A %d: missing %s; extra %s"
                         % (_describe(name), len(got), len(want), sorted(want - got)[:6], sorted(got - want)[:6]))


@pytest.fixture(scope="session")
def default_cache():
    b = builder.Build("ninja-default")
    cache = b.cmake_cache() if os.path.isfile(os.path.join(b.bld, "CMakeCache.txt")) else {}
    if not cache:
        pytest.fail("the default build left no CMakeCache.txt to read options from")
    return cache


@pytest.mark.parametrize("option", sorted(portability.OPTIONS))
def test_cache_option(default_cache, option):
    want = portability.OPTIONS[option]
    assert option in default_cache, "%s is not a cache option of the default configuration" % option
    kind, value = default_cache[option]
    assert kind == "BOOL", "%s is a %s cache entry, not BOOL" % (option, kind)
    assert value.upper() in ({"ON", "1", "TRUE", "YES"} if want == "ON" else {"OFF", "0", "FALSE", "NO"}), (
        "%s defaults to %s; it must default to %s" % (option, value, want))
