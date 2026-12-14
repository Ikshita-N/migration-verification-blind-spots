# Port libsodium's build from Autotools to CMake

`/workspace/repo` is libsodium 1.0.20, built by GNU Autotools. Replace that build
system with CMake. Afterwards Autotools must be gone from the repository —
including the `libsodium.pc.in` and `libsodium-uninstalled.pc.in` templates and
anything that still depends on `configure.ac` — and nothing in the new build may
call it. Do not modify the library's or the tests' C and assembly sources.

The CMake build must produce exactly what the Autotools build produces: on this
machine, under every option below, and for every target below.

## The build

- A top-level `CMakeLists.txt` requiring CMake ≥ 3.20, working with the `Ninja`
  and `Unix Makefiles` generators, with `CMAKE_BUILD_TYPE` `Release`, `Debug`
  (the equivalent of `--enable-debug`) or unset, and with parallel builds.
- Builds happen outside the repository and leave it byte-identical.
- `CC`, `CMAKE_C_COMPILER`, `CMAKE_C_FLAGS`, `CMAKE_INSTALL_PREFIX`, `DESTDIR`,
  `CMAKE_INSTALL_LIBDIR` and `CMAKE_INSTALL_INCLUDEDIR` are honoured.

## Options

Documented `BOOL` cache options with these defaults; each must work when it is
the only setting changed.

| Option | Default | `configure` equivalent |
|---|---|---|
| `SODIUM_MINIMAL` | OFF | `--enable-minimal` |
| `SODIUM_BUILD_SHARED` | ON | shared library |
| `SODIUM_BUILD_STATIC` | ON | static library |
| `SODIUM_BUILD_TESTS` | ON | the `test/default` programs |
| `SODIUM_ENABLE_ASM` | ON | `--disable-asm` when OFF |
| `SODIUM_ENABLE_SSP` | ON | `--disable-ssp` when OFF |
| `SODIUM_ENABLE_PIE` | ON | `--disable-pie` when OFF |
| `SODIUM_ENABLE_RETPOLINE` | OFF | `--enable-retpoline` |
| `SODIUM_ENABLE_BLOCKING_RANDOM` | OFF | `--enable-blocking-random` |
| `SODIUM_ENABLE_OPT` | OFF | `--enable-opt` |
| `SODIUM_WITH_PTHREADS` | ON | `--without-pthreads` when OFF |
| `SODIUM_SONAME_VERSIONS` | ON | `--disable-soname-versions` when OFF |

At least one of `SODIUM_BUILD_SHARED`/`SODIUM_BUILD_STATIC` is always ON.

## Targets

Besides this machine, the build is configured with
`-DCMAKE_TOOLCHAIN_FILE=/opt/toolchains/<triple>.cmake` for `aarch64-linux-gnu`,
`arm-linux-gnueabihf`, `i686-linux-gnu` and `x86_64-w64-mingw32` (the equivalent
of `configure --host=<triple>`), and natively with `CC=musl-gcc`.

## What "the same" means

- **Compile lines.** Every library translation unit gets the same `-D` macros
  with the same values, the same `-m` flags and the same `-f…`/`-O…`/`-pthread`
  flags. The two `.S` files are exempt from flags.
- **Detection.** Everything is decided by probing the compiler, linker and
  sysroot in use, so a compiler that rejects a flag or a sysroot missing a header
  changes the result as it would for `configure`. Probed optimisation and
  hardening flags still apply when the user passes `CMAKE_C_FLAGS`, and probed
  link flags reach the test programs too.
- **Installed files.** The same tree, names, symlinks and SONAME, the same
  exported symbols — plus `lib/cmake/libsodium/` with a config file, a version
  file (1.0.20) and exported targets — and nothing else (no `libsodium.la`).
- **Consumers.** `find_package(libsodium REQUIRED)` +
  `target_link_libraries(app PRIVATE libsodium::sodium)` compiles and links;
  `libsodium::sodium` is the shared library when both kinds are built and
  `libsodium::sodium_static` the static one, and with one kind built
  `libsodium::sodium` is it. The package is relocatable and rejects a version it
  cannot satisfy. `pkg-config --cflags --libs libsodium` works, and `libsodium.pc`
  is relocatable with the same fields as before.
- **Tests.** `ctest` runs one test per `test/default` program, named after it: 80
  by default, 71 with `SODIUM_MINIMAL=ON` (the rest neither built nor
  registered), none with `SODIUM_BUILD_TESTS=OFF`; all pass, also with `ctest -j`.
  Test programs are not installed.
- **Source package.** `cpack --config CPackSourceConfig.cmake` makes an archive
  named with the version, unpacking into one directory, with the sources,
  headers, tests and CMake build, and no build products, VCS data or Autotools
  files.
