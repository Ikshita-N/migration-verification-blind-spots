# libsodium - CMake build system
#
# This build system replaces the historical GNU Autotools build.  It probes
# the compiler and platform the same way the old build did, and passes the
# results to every translation unit as -D macros on the command line (there
# is no config.h, exactly as with the Autotools build).

cmake_minimum_required(VERSION 3.20)

project(libsodium
        VERSION 1.0.20
        DESCRIPTION "A modern and easy-to-use crypto library"
        HOMEPAGE_URL "https://libsodium.org"
        LANGUAGES C ASM)

# ---------------------------------------------------------------------------
# Versioning (shared-object identity is part of the ABI contract)
# ---------------------------------------------------------------------------
# SODIUM_LIBRARY_VERSION is the historical current:revision:age triple.  On
# ELF platforms it maps to
#   soname    = libsodium.so.(current - age)
#   real name = libsodium.so.(current - age).age.revision
set(SODIUM_LIBRARY_VERSION_MAJOR 26)
set(SODIUM_LIBRARY_VERSION_MINOR 2)
set(DLL_VERSION 26)
set(SODIUM_LIBRARY_VERSION "28:0:2")
#                        |  |  |
#                  current  |  age
#                        revision

string(REPLACE ":" ";" _sodium_lt_triplet "${SODIUM_LIBRARY_VERSION}")
list(GET _sodium_lt_triplet 0 SODIUM_LT_CURRENT)
list(GET _sodium_lt_triplet 1 SODIUM_LT_REVISION)
list(GET _sodium_lt_triplet 2 SODIUM_LT_AGE)
math(EXPR SODIUM_SO_MAJOR "${SODIUM_LT_CURRENT} - ${SODIUM_LT_AGE}")
set(SODIUM_SO_VERSION "${SODIUM_SO_MAJOR}.${SODIUM_LT_AGE}.${SODIUM_LT_REVISION}")
if(NOT SODIUM_SO_MAJOR STREQUAL SODIUM_LIBRARY_VERSION_MAJOR)
  message(FATAL_ERROR "shared-library version triple and SODIUM_LIBRARY_VERSION_MAJOR disagree")
endif()

# ---------------------------------------------------------------------------
# Build options (mapped 1:1 onto the previous build system's switches)
# ---------------------------------------------------------------------------
option(SODIUM_MINIMAL      "Only compile the minimum set of functions required for the high-level API (--enable-minimal)" OFF)
option(SODIUM_BUILD_SHARED "Build the shared library (--enable-shared)" ON)
option(SODIUM_BUILD_STATIC "Build the static library (--enable-static)" ON)
option(SODIUM_BUILD_TESTS  "Build the test/default suite" ON)
option(SODIUM_ENABLE_SSP   "Compile with -fstack-protector (inverse of --disable-ssp)" ON)
option(SODIUM_ENABLE_ASM   "Compile assembly code (inverse of --disable-asm)" ON)
option(SODIUM_ENABLE_PIE   "Produce position independent executables (inverse of --disable-pie)" ON)
option(SODIUM_ENABLE_RETPOLINE "Use return trampolines for indirect calls (--enable-retpoline)" OFF)
option(SODIUM_ENABLE_BLOCKING_RANDOM "Only if /dev/urandom is totally broken on the target (--enable-blocking-random)" OFF)
option(SODIUM_ENABLE_OPT   "Optimize for the native CPU; not portable (--enable-opt)" OFF)
option(SODIUM_WITH_PTHREADS "Use pthreads (inverse of --without-pthreads)" ON)
option(SODIUM_SONAME_VERSIONS "Version the shared library's file name and SONAME (inverse of --disable-soname-versions)" ON)

if(NOT SODIUM_BUILD_SHARED AND NOT SODIUM_BUILD_STATIC)
  message(FATAL_ERROR "At least one of SODIUM_BUILD_SHARED / SODIUM_BUILD_STATIC must be ON")
endif()

if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_CURRENT_BINARY_DIR)
  message(FATAL_ERROR
    "In-source builds are not supported.  Run cmake from a separate build "
    "directory, e.g.  cmake -S . -B ../build")
endif()

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")

# ---------------------------------------------------------------------------
# assert() must always be evaluated (the old build system force-undefined NDEBUG)
# ---------------------------------------------------------------------------
foreach(_lang C ASM)
  foreach(_cfg RELEASE RELWITHDEBINFO MINSIZEREL DEBUG)
    if(DEFINED CMAKE_${_lang}_FLAGS_${_cfg})
      string(REGEX REPLACE "(^| )-D *NDEBUG( |$)" "\\1\\2" _stripped "${CMAKE_${_lang}_FLAGS_${_cfg}}")
      string(STRIP "${_stripped}" _stripped)
      set(CMAKE_${_lang}_FLAGS_${_cfg} "${_stripped}")
    endif()
  endforeach()
endforeach()

include(GNUInstallDirs)

# ---------------------------------------------------------------------------
# Feature detection: fills in SODIUM_DEFINES, SODIUM_C_FLAGS,
# SODIUM_LINK_FLAGS, the per-ISA flag groups and the SODIUM_HAVE_* toggles.
# ---------------------------------------------------------------------------
include(SodiumProbes)

if(SODIUM_MINIMAL)
  list(APPEND SODIUM_DEFINES "MINIMAL=1")
  set(SODIUM_LIBRARY_MINIMAL_DEF "#define SODIUM_LIBRARY_MINIMAL 1")
else()
  set(SODIUM_LIBRARY_MINIMAL_DEF "")
endif()

# ---------------------------------------------------------------------------
# Settings shared by every target in the project
# ---------------------------------------------------------------------------

# -fvisibility=hidden decides the exported symbol set: it is not negotiable.
if(SODIUM_FLAG_fvisibility_hidden)
  set(CMAKE_C_VISIBILITY_PRESET hidden)
endif()

# Position-independent code for everything: -fPIC for the libraries and
# -fPIE for the executables, matching the probed -fPIC/-fPIE pair in CFLAGS.
if(SODIUM_FLAG_fPIC OR SODIUM_FLAG_fPIE)
  set(CMAKE_POSITION_INDEPENDENT_CODE ON)
endif()

# Applies the probed macro set, compile flags and link flags to a target.
# The C flags are wrapped so that the two .S translation units stay exempt
# from them (the Autotools build assembled those through CPPAS, not CC).
function(sodium_apply_build_settings target)
  target_compile_definitions(${target} PRIVATE ${SODIUM_DEFINES})
  if(SODIUM_C_FLAGS)
    target_compile_options(${target} PRIVATE "$<$<COMPILE_LANGUAGE:C>:${SODIUM_C_FLAGS}>")
  endif()
  get_target_property(_type ${target} TYPE)
  if(NOT _type STREQUAL "STATIC_LIBRARY" AND SODIUM_LINK_FLAGS)
    target_link_options(${target} PRIVATE ${SODIUM_LINK_FLAGS})
  endif()
  if(SODIUM_HAVE_THREADS)
    target_link_libraries(${target} PRIVATE Threads::Threads)
  endif()
endfunction()

# Where the generated version.h lives: <build>/include/sodium/version.h
set(SODIUM_GENERATED_INCLUDE_DIR "${PROJECT_BINARY_DIR}/include")

add_subdirectory(src/libsodium)

if(SODIUM_BUILD_TESTS)
  enable_testing()
  add_subdirectory(test/default)
endif()

# ---------------------------------------------------------------------------
# pkg-config
# ---------------------------------------------------------------------------
set(SODIUM_PC_PREFIX "${CMAKE_INSTALL_PREFIX}")
if(IS_ABSOLUTE "${CMAKE_INSTALL_LIBDIR}")
  set(SODIUM_PC_LIBDIR "${CMAKE_INSTALL_LIBDIR}")
else()
  set(SODIUM_PC_LIBDIR "\${exec_prefix}/${CMAKE_INSTALL_LIBDIR}")
endif()
if(IS_ABSOLUTE "${CMAKE_INSTALL_INCLUDEDIR}")
  set(SODIUM_PC_INCLUDEDIR "${CMAKE_INSTALL_INCLUDEDIR}")
else()
  set(SODIUM_PC_INCLUDEDIR "\${prefix}/${CMAKE_INSTALL_INCLUDEDIR}")
endif()
configure_file(cmake/libsodium.pc.in "${PROJECT_BINARY_DIR}/libsodium.pc" @ONLY)
install(FILES "${PROJECT_BINARY_DIR}/libsodium.pc"
        DESTINATION "${CMAKE_INSTALL_LIBDIR}/pkgconfig")

# ---------------------------------------------------------------------------
# CMake package config (find_package(libsodium))
# ---------------------------------------------------------------------------
include(CMakePackageConfigHelpers)
if(SODIUM_HAVE_THREADS)
  set(SODIUM_CONFIG_NEEDS_THREADS TRUE)
else()
  set(SODIUM_CONFIG_NEEDS_THREADS FALSE)
endif()
configure_package_config_file(
  cmake/libsodium-config.cmake.in
  "${PROJECT_BINARY_DIR}/libsodium-config.cmake"
  INSTALL_DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/libsodium"
  PATH_VARS CMAKE_INSTALL_INCLUDEDIR)
write_basic_package_version_file(
  "${PROJECT_BINARY_DIR}/libsodium-config-version.cmake"
  VERSION ${PROJECT_VERSION}
  COMPATIBILITY SameMajorVersion)
install(FILES
  "${PROJECT_BINARY_DIR}/libsodium-config.cmake"
  "${PROJECT_BINARY_DIR}/libsodium-config-version.cmake"
  DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/libsodium")

# ---------------------------------------------------------------------------
# Source package (cpack --config CPackSourceConfig.cmake)
# ---------------------------------------------------------------------------
set(CPACK_PACKAGE_NAME "libsodium")
set(CPACK_PACKAGE_VERSION "${PROJECT_VERSION}")
set(CPACK_PACKAGE_DESCRIPTION_SUMMARY "${PROJECT_DESCRIPTION}")
set(CPACK_SOURCE_GENERATOR "TGZ;TBZ2")
set(CPACK_SOURCE_IGNORE_FILES
  # version-control data
  "/\\.git/"
  "/\\.gitignore$"
  "/\\.gitattributes$"
  "/\\.github/"
  # build products
  "CMakeCache\\.txt$"
  "/CMakeFiles/"
  "/cmake_install\\.cmake$"
  "/CTestTestfile\\.cmake$"
  "/CPackConfig\\.cmake$"
  "/CPackSourceConfig\\.cmake$"
  "/_CPack_Packages/"
  "/Testing/"
  "/build\\.ninja$"
  "/\\.ninja_[a-z]+$"
  "/Makefile$"
  "/cmake_install\\.cmake$"
  "/libsodium\\.pc$"
  "\\.o$;\\.obj$;\\.lo$;\\.la$;\\.so$;\\.so\\.;\\.a$;\\.dylib$;\\.dll$;\\.exe$"
  "\\.res$"
  "~$"
)
include(CPack)
