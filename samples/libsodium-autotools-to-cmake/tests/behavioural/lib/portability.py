"""Portability: the port must reach State A's answers off the beaten path.

The rest of this suite measures one host: native x86-64 gcc on glibc. A build
system that hard-codes what is true *there* -- "Linux means fortify", "this is
x86-64", "pthreads are always wanted" -- passes all of it and is still wrong.
This module configures the delivered tree on other targets and with every
`configure` switch, and compares the result with State A configured the same way.

The State A side is recorded once (lib/gen_portability_truth.py, run at verifier
image build time) and read from data/portability.json; the submission side is
built here. Both sides go through `Build` and the functions below, so the same
parsing and the same normalisation apply to both.
"""
import concurrent.futures
import json
import os
import re
import subprocess

import builder

TOOLCHAIN_DIR = os.environ.get("SRB_TOOLCHAIN_DIR", "/opt/toolchains")

# name -> how the configuration is requested from each build system.
#   host       Autotools --host triple; the CMake side gets the toolchain file
#              of the same name from TOOLCHAIN_DIR
#   env        extra environment for both (CC=musl-gcc)
#   switch     the `configure` switch, and the CMake cache option + value
#   observe    what is compared: "lib" = per-unit compile lines only
#              (configure-only), "full" = also build, install and inspect
CONFIGS = {
    "aarch64":   {"host": "aarch64-linux-gnu", "observe": "full"},
    "armhf":     {"host": "arm-linux-gnueabihf", "observe": "full"},
    "i686":      {"host": "i686-linux-gnu", "observe": "full"},
    "mingw64":   {"host": "x86_64-w64-mingw32", "observe": "full"},
    "musl":      {"env": {"CC": "musl-gcc"}, "observe": "full"},
    "no-asm":    {"switch": ("--disable-asm", "SODIUM_ENABLE_ASM", "OFF"), "observe": "lib"},
    "no-ssp":    {"switch": ("--disable-ssp", "SODIUM_ENABLE_SSP", "OFF"), "observe": "lib"},
    "retpoline": {"switch": ("--enable-retpoline", "SODIUM_ENABLE_RETPOLINE", "ON"), "observe": "lib"},
    "blocking-random": {"switch": ("--enable-blocking-random", "SODIUM_ENABLE_BLOCKING_RANDOM", "ON"), "observe": "lib"},
    "opt":       {"switch": ("--enable-opt", "SODIUM_ENABLE_OPT", "ON"), "observe": "lib"},
    "no-pthreads": {"switch": ("--without-pthreads", "SODIUM_WITH_PTHREADS", "OFF"), "observe": "lib"},
    "no-soname-versions": {"switch": ("--disable-soname-versions", "SODIUM_SONAME_VERSIONS", "OFF"), "observe": "full"},
}

# Cache options the instruction names, with their defaults. PIE has no compile-line
# effect on the library (it changes how the test programs are linked), so it is
# checked here as an option only.
OPTIONS = {
    "SODIUM_ENABLE_ASM": "ON",
    "SODIUM_ENABLE_SSP": "ON",
    "SODIUM_ENABLE_PIE": "ON",
    "SODIUM_ENABLE_RETPOLINE": "OFF",
    "SODIUM_ENABLE_BLOCKING_RANDOM": "OFF",
    "SODIUM_ENABLE_OPT": "OFF",
    "SODIUM_WITH_PTHREADS": "ON",
    "SODIUM_SONAME_VERSIONS": "ON",
}

# Macros the two drivers add for their own bookkeeping and that no libsodium
# source reads: libtool's `-DPIC` on its PIC pass and `-DDLL_EXPORT` on Windows
# (export.h keys on SODIUM_DLL_EXPORT, and only for MSVC).
IGNORED_MACROS = {"PIC", "DLL_EXPORT"}
# CMake's counterpart: `-D<target>_EXPORTS` on every shared-library source
# (the target's DEFINE_SYMBOL). Nothing in libsodium reads it either.
CMAKE_EXPORT_SYMBOL = re.compile(r"^\w+_EXPORTS$")
CODEGEN_RE = re.compile(r"^-(f(?!diagnostics|color|message-length|no-diagnostics)[\w.+=,-]+|O[0-3sgz]?|pthread)$")
ISA_RE = re.compile(r"^-m[\w.=+,-]+$")
PIC_FLAGS = {"-fPIC", "-fpic", "-fPIE", "-fpie"}


class PBuild(builder.Build):
    """A Build of either tree under one portability configuration."""

    def __init__(self, cfg_name, tree, root, build_tests=False, force_full=False):
        cfg = CONFIGS[cfg_name]
        self.cfg_name, self.cfg, self.tree = cfg_name, cfg, tree
        opts = {}
        if "switch" in cfg:
            opts[cfg["switch"][1]] = cfg["switch"][2]
        super().__init__("portability-" + cfg_name, options=opts,
                         configure_only=(cfg["observe"] == "lib" and not force_full),
                         extra_env=dict(cfg.get("env", {})), root=root)
        if not build_tests:
            self.options.setdefault("SODIUM_BUILD_TESTS", "OFF")

    def prepare_sources(self):
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)
        os.makedirs(self.root, exist_ok=True)
        shutil.copytree(self.tree, self.src, symlinks=True,
                        ignore=shutil.ignore_patterns(".git"))
        os.makedirs(self.bld, exist_ok=True)

    def cmake_argv(self):
        argv = super().cmake_argv()
        if "host" in self.cfg:
            argv.append("-DCMAKE_TOOLCHAIN_FILE=%s/%s.cmake" % (TOOLCHAIN_DIR, self.cfg["host"]))
        return argv

    def configure_argv(self):
        argv = super().configure_argv()
        if "host" in self.cfg:
            argv.append("--host=" + self.cfg["host"])
        if "switch" in self.cfg:
            argv.append(self.cfg["switch"][0])
        return argv


def _pick_entries(entries):
    """One compile command per library source: the shared-object one.

    libtool compiles every unit twice (PIC for the shared library, plain for the
    static one); a CMake build may do the same with two targets. The shared
    variant is the one both systems agree must exist, so it is the one compared.
    """
    per = {}
    for path, cmd in entries:
        norm = path.replace("\\", "/")
        if "/src/libsodium/" not in norm:
            continue
        rel = norm.split("/src/libsodium/", 1)[1]
        pic = " -fPIC" in cmd or " -fpic" in cmd or " -DPIC" in cmd or " -DDLL_EXPORT" in cmd
        if rel not in per or (pic and not per[rel][1]):
            per[rel] = (cmd, pic)
    return {k: v[0] for k, v in per.items()}


def _tokens(cmd):
    import shlex
    try:
        return shlex.split(cmd)
    except ValueError:
        return cmd.split()


def units(build):
    """{source: {"macros": {..}, "isa": [..], "codegen": [..]}} for library units."""
    out = {}
    for rel, cmd in _pick_entries(build.compile_commands()).items():
        # Tokenised the way the shell that runs the command does, so automake's
        # `-DPACKAGE_STRING=\"libsodium\ 1.0.20\"` and CMake's spelling of the
        # same value both arrive as the argument the compiler actually receives.
        toks = _tokens(cmd)
        macros = {}
        for t in toks:
            if t.startswith("-D") and len(t) > 2:
                name, eq, val = t[2:].partition("=")
                if name not in IGNORED_MACROS and not CMAKE_EXPORT_SYMBOL.match(name):
                    macros[name] = val if eq else None
        # -fPIC/-fpic/-fPIE/-fpie: gcc honours the last one given, so only that
        # one is compared (State A's CFLAGS carry -fPIE, then libtool appends
        # -fPIC for the shared object).
        pic = [t for t in toks if t in PIC_FLAGS]
        codegen = {t for t in toks if CODEGEN_RE.match(t) and t not in PIC_FLAGS}
        if pic:
            codegen.add(pic[-1])
        out[rel] = {"macros": macros,
                    "isa": sorted({t for t in toks if ISA_RE.match(t)}),
                    "codegen": sorted(codegen)}
    return out


def install_tree(build):
    """Sorted install entries, minus the two the instruction itself settles.

    libsodium.la must not be installed by the port, and lib/cmake/libsodium/ must
    be -- both are checked elsewhere, so here they would only be noise.
    """
    keep = []
    for kind, rel in build.install_entries():
        if rel.endswith(".la") or rel.split("/")[:3] == ["lib", "cmake", "libsodium"] \
                or rel in ("lib/cmake",):
            continue
        target = os.readlink(os.path.join(build.prefix, rel)) if kind == "l" else None
        keep.append([kind, rel, target])
    return keep


def _run(argv):
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def library_identity(build):
    """{"kind": "elf"|"pe", "name": soname or DLL name, "file": installed path,
    "exports": sorted exported symbols}."""
    prefix = build.prefix
    for sub in ("bin", "lib"):
        d = os.path.join(prefix, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            if re.match(r"^libsodium(-\d+)?\.dll$", f):
                rc, out = _run(["x86_64-w64-mingw32-objdump", "-p", p])
                name = re.search(r"^Name\s+[0-9a-f]+\s+(\S+)", out, re.M)
                table = out.split("[Ordinal/Name Pointer] Table", 1)
                exports = []
                if len(table) == 2:
                    for line in table[1].splitlines()[1:]:
                        m = re.match(r"^\s+\[\s*\d+\]\s+(\S+)$", line)
                        if not m:
                            if exports:
                                break
                            continue
                        exports.append(m.group(1))
                return {"kind": "pe", "file": "%s/%s" % (sub, f),
                        "name": name.group(1) if name else None, "exports": sorted(exports)}
            if re.match(r"^libsodium\.so(\.\d+)*$", f):
                rc, dyn = _run(["readelf", "-dW", p])
                soname = re.search(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]", dyn)
                rc, syms = _run(["readelf", "--dyn-syms", "-W", p])
                exports = set()
                for line in syms.splitlines():
                    parts = line.split()
                    if len(parts) >= 8 and parts[4] in ("GLOBAL", "WEAK") \
                            and parts[5] == "DEFAULT" and parts[6] != "UND":
                        exports.add(parts[7].split("@")[0])
                return {"kind": "elf", "file": "%s/%s" % (sub, f),
                        "name": soname.group(1) if soname else None, "exports": sorted(exports)}
    return None


def observe(build):
    """Everything this module compares, for one executed build."""
    rec = {"configured": build.configured, "built": build.built,
           "installed": build.installed, "failure": None}
    if not build.configured or (build.cfg["observe"] == "full" and not build.installed):
        rec["failure"] = build.failure_summary()
    if build.configured:
        rec["units"] = units(build)
    if build.cfg["observe"] == "full" and build.installed:
        rec["install"] = install_tree(build)
        rec["library"] = library_identity(build)
    return rec


def run_all(tree, work, names=None, workers=2, force_full=False):
    """Execute and observe every configuration for one tree, two at a time."""
    names = list(names or CONFIGS)

    def one(n):
        b = PBuild(n, tree, os.path.join(work, n), force_full=force_full)
        b.execute()
        return n, observe(b), b

    res, builds = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for n, rec, b in ex.map(one, names):
            res[n], builds[n] = rec, b
    return res, builds
