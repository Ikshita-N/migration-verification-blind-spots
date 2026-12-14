# SodiumProbes.cmake
#
# Feature detection for libsodium, ported probe-by-probe from the previous build system.
# Everything the previous build system passed to the compiler as -D macros (DEFS)
# or as compile/link flags is discovered here by compiling and linking test
# programs with the real toolchain, so that changing the compiler or the
# sysroot changes the result.
#
# Outputs (all in the including scope):
#   SODIUM_DEFINES                -D macros for every translation unit
#   SODIUM_C_FLAGS                probed compile flags for every C TU
#   SODIUM_LINK_FLAGS             probed link flags for every link
#   SODIUM_FLAGS_<group>          per-ISA flag groups (RDRAND, ARMCRYPTO,
#                                 AESNI, SSE2, SSSE3, SSE41, AVX2, AVX512F)
#   SODIUM_HAVE_AMD64_ASM         source-selection toggles
#   SODIUM_HAVE_AVX_ASM
#   SODIUM_HAVE_THREADS           pthreads available and usable
#   SODIUM_PKGCONFIG_LIBS_PRIVATE Libs.private content for libsodium.pc
#   SODIUM_FLAG_fvisibility_hidden / SODIUM_FLAG_fPIC / SODIUM_FLAG_fPIE

include(CheckCSourceCompiles)
include(CheckCSourceRuns)
include(CheckIncludeFile)
include(CheckSymbolExists)
include(TestBigEndian)

set(SODIUM_DEFINES "")
set(SODIUM_C_FLAGS "")
set(SODIUM_LINK_FLAGS "")
set(SODIUM_PKGCONFIG_LIBS_PRIVATE "")

# --------------------------------------------------------------------------
# Probe helpers
# --------------------------------------------------------------------------

# AX_CHECK_COMPILE_FLAG / AX_CHECK_LINK_FLAG equivalent: try to compile and
# link a trivial program with <flag>, with -Werror in effect when the
# compiler supports it (so that merely warning about an unknown flag still
# counts as a rejection).
function(sodium_check_flag flag result_var)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} ${SODIUM_WERROR_FLAG} ${flag}")
  check_c_source_compiles("int main(void) { return 0; }" ${result_var})
  set(${result_var} "${${result_var}}" PARENT_SCOPE)
endfunction()

# Compile-and-link probe for a snippet, with the current probed environment
# (optimisation + feature-test macros) in effect, like AC_LINK_IFELSE.
function(sodium_check_compiles source result_var)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_compiles("${source}" ${result_var})
  set(${result_var} "${${result_var}}" PARENT_SCOPE)
endfunction()

# --------------------------------------------------------------------------
# Default optimisation flag: -O3, falling back to -O2/-O1/-O
# (the old build added these only when the user did not supply CFLAGS)
# --------------------------------------------------------------------------
sodium_check_flag("-Werror" SODIUM_FLAG_Werror)
if(SODIUM_FLAG_Werror)
  set(SODIUM_WERROR_FLAG "-Werror")
else()
  set(SODIUM_WERROR_FLAG "")
endif()

set(SODIUM_OPT_FLAG "")
foreach(_opt -O3 -O2 -O1 -O)
  string(MAKE_C_IDENTIFIER "SODIUM_FLAG_${_opt}" _opt_var)
  sodium_check_flag("${_opt}" ${_opt_var})
  if(${_opt_var})
    set(SODIUM_OPT_FLAG "${_opt}")
    break()
  endif()
endforeach()

# When the user supplied their own CMAKE_C_FLAGS, the old build left the
# optimisation level to them; mirror that.
if("${CMAKE_C_FLAGS}" STREQUAL "")
  set(SODIUM_PROBE_OPT "${SODIUM_OPT_FLAG}")
else()
  set(SODIUM_PROBE_OPT "")
endif()

# Optimisation reaches the compile line for every configuration except
# Debug (which backs off, like --enable-debug did).
if(CMAKE_BUILD_TYPE STREQUAL "" OR CMAKE_BUILD_TYPE STREQUAL "None")
  if(SODIUM_PROBE_OPT)
    list(APPEND SODIUM_C_FLAGS ${SODIUM_OPT_FLAG})
  endif()
else()
  string(TOUPPER "${CMAKE_BUILD_TYPE}" _build_type_upper)
  if(NOT _build_type_upper STREQUAL "DEBUG")
    # The per-config flag variable normally carries -O already; if it does
    # not (e.g. a custom configuration), fall back to the probed level.
    if(NOT "${CMAKE_C_FLAGS_${_build_type_upper}}" MATCHES "(^| )-O" AND SODIUM_PROBE_OPT)
      list(APPEND SODIUM_C_FLAGS ${SODIUM_OPT_FLAG})
    endif()
  endif()
endif()
if(_build_type_upper STREQUAL "DEBUG")
  # --enable-debug: -O -g3, -DDEBUG=1, and no fortification.
  sodium_check_flag("-O" SODIUM_FLAG_dashO)
  if(SODIUM_FLAG_dashO)
    list(APPEND SODIUM_C_FLAGS -O)
  endif()
  sodium_check_flag("-g3" SODIUM_FLAG_g3)
  if(SODIUM_FLAG_g3)
    list(APPEND SODIUM_C_FLAGS -g3)
  endif()
  list(APPEND SODIUM_DEFINES "DEBUG=1")
endif()

# --enable-blocking-random
if(SODIUM_ENABLE_BLOCKING_RANDOM)
  list(APPEND SODIUM_DEFINES "USE_BLOCKING_RANDOM=1")
endif()

# --enable-retpoline: -mindirect-branch=thunk-inline, else -mretpoline
# (configure also probes -mindirect-branch-register but never uses the answer)
if(SODIUM_ENABLE_RETPOLINE)
  sodium_check_flag("-mindirect-branch=thunk-inline" SODIUM_FLAG_mindirect_branch_thunk_inline)
  if(SODIUM_FLAG_mindirect_branch_thunk_inline)
    list(APPEND SODIUM_C_FLAGS -mindirect-branch=thunk-inline)
  else()
    sodium_check_flag("-mretpoline" SODIUM_FLAG_mretpoline)
    if(SODIUM_FLAG_mretpoline)
      list(APPEND SODIUM_C_FLAGS -mretpoline)
    endif()
  endif()
endif()

# --enable-opt: each flag added when the compiler accepts it
if(SODIUM_ENABLE_OPT)
  foreach(_optflag -ftree-vectorize -ftree-slp-vectorize -fomit-frame-pointer -march=native -mtune=native)
    string(MAKE_C_IDENTIFIER "SODIUM_FLAG_OPT${_optflag}" _optvar)
    sodium_check_flag("${_optflag}" ${_optvar})
    if(${_optvar})
      list(APPEND SODIUM_C_FLAGS ${_optflag})
    endif()
  endforeach()
endif()

# --------------------------------------------------------------------------
# Feature-test macros requested from the libc (what the old build system's
# system-extensions step did): each is defined after checking it can be
# defined without breaking compilation, then used for all later probes.
# --------------------------------------------------------------------------
set(_sodium_system_extensions
  _ALL_SOURCE
  _DARWIN_C_SOURCE
  _GNU_SOURCE
  _HPUX_ALT_XOPEN_SOCKET_API
  _NETBSD_SOURCE
  _OPENBSD_SOURCE
  _POSIX_PTHREAD_SEMANTICS
  __STDC_WANT_IEC_60559_ATTRIBS_EXT__
  __STDC_WANT_IEC_60559_BFP_EXT__
  __STDC_WANT_IEC_60559_DFP_EXT__
  __STDC_WANT_IEC_60559_FUNCS_EXT__
  __STDC_WANT_IEC_60559_TYPES_EXT__
  __STDC_WANT_LIB_EXT2__
  __STDC_WANT_MATH_SPEC_FUNCS__
  _TANDEM_SOURCE
  __EXTENSIONS__)
set(SODIUM_REQUIRED_DEFINES "")
foreach(_macro IN LISTS _sodium_system_extensions)
  string(MAKE_C_IDENTIFIER "SODIUM_EXTENSION_${_macro}" _macro_var)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  check_c_source_compiles("#define ${_macro} 1
int main(void) { return 0; }" ${_macro_var})
  if(${_macro_var})
    list(APPEND SODIUM_DEFINES "${_macro}=1")
    list(APPEND SODIUM_REQUIRED_DEFINES "-D${_macro}=1")
  endif()
endforeach()

# --------------------------------------------------------------------------
# AX_ADD_FORTIFY_SOURCE (linux-gnu hosts): _FORTIFY_SOURCE at the highest
# level the libc accepts.  Skipped for Debug, matching --enable-debug's
# -U_FORTIFY_SOURCE.
# --------------------------------------------------------------------------
set(SODIUM_FORTIFY_DEFINE "")
# configure fortifies only when $host_os is exactly "linux-gnu".  config.guess
# derives that from the C library the compiler targets (glibc -> "gnu", musl ->
# "musl", ...) plus the ABI suffix ("gnueabihf" on 32-bit ARM, "gnux32" on x32),
# so the same question is asked of the compiler here.
check_c_source_compiles("
#include <stdio.h>
#if !defined(__linux__) || !defined(__GLIBC__) || defined(__UCLIBC__) || defined(__dietlibc__)
# error not a GNU libc Linux host
#endif
#if defined(__ARM_EABI__) || (defined(__x86_64__) && defined(__ILP32__))
# error host_os carries an ABI suffix
#endif
int main(void) { return 0; }" SODIUM_HOST_OS_LINUX_GNU)
if(SODIUM_HOST_OS_LINUX_GNU AND NOT _build_type_upper STREQUAL "DEBUG")
  # Only add it when it is not already defined by the environment...
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} ${SODIUM_WERROR_FLAG}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_compiles("
#ifndef _FORTIFY_SOURCE
int main(void) { return 0; }
#else
#error _FORTIFY_SOURCE already defined
#endif" SODIUM_FORTIFY_NOT_PREDEFINED)
  if(SODIUM_FORTIFY_NOT_PREDEFINED)
    # ...and only when a fortified program actually links.
    foreach(_level 3 2)
      set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} ${SODIUM_WERROR_FLAG}")
      set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
      check_c_source_compiles("
#define _FORTIFY_SOURCE ${_level}
#include <string.h>
int main(void) {
    char *s = \" \";
    strcpy(s, \"x\");
    return strlen(s)-1;
}" SODIUM_FORTIFY_SOURCE_${_level})
      if(SODIUM_FORTIFY_SOURCE_${_level})
        set(SODIUM_FORTIFY_DEFINE "_FORTIFY_SOURCE=${_level}")
        break()
      endif()
    endforeach()
  endif()
endif()
if(SODIUM_FORTIFY_DEFINE)
  list(APPEND SODIUM_DEFINES "${SODIUM_FORTIFY_DEFINE}")
  list(APPEND SODIUM_REQUIRED_DEFINES "-D${SODIUM_FORTIFY_DEFINE}")
endif()

# --------------------------------------------------------------------------
# Package identification macros (the AC_INIT boilerplate half of DEFS)
# --------------------------------------------------------------------------
list(APPEND SODIUM_DEFINES
  "PACKAGE_NAME=\"libsodium\""
  "PACKAGE_TARNAME=\"libsodium\""
  "PACKAGE_VERSION=\"${PROJECT_VERSION}\""
  "PACKAGE_STRING=\"libsodium ${PROJECT_VERSION}\""
  "PACKAGE_BUGREPORT=\"https://github.com/jedisct1/libsodium/issues\""
  "PACKAGE_URL=\"https://libsodium.org\""
  "PACKAGE=\"libsodium\""
  "VERSION=\"${PROJECT_VERSION}\"")

# --------------------------------------------------------------------------
# Standard headers (the AC_PROG_CC / STDC_HEADERS half of DEFS) and the
# headers the old build checked explicitly.
# --------------------------------------------------------------------------
foreach(_header stdio.h stdlib.h string.h inttypes.h stdint.h strings.h
                sys/stat.h sys/types.h unistd.h wchar.h dlfcn.h
                sys/mman.h sys/param.h sys/random.h intrin.h sys/auxv.h
                CommonCrypto/CommonRandom.h cet.h threads.h alloca.h)
  string(TOUPPER "${_header}" _header_upper)
  string(REGEX REPLACE "[^A-Z0-9]" "_" _header_macro "${_header_upper}")
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_include_file("${_header}" SODIUM_HAVE_${_header_macro})
  if(SODIUM_HAVE_${_header_macro})
    list(APPEND SODIUM_DEFINES "HAVE_${_header_macro}=1")
  endif()
endforeach()

set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
check_c_source_compiles("
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include <float.h>
int main(void) { return 0; }" SODIUM_STDC_HEADERS)
if(SODIUM_STDC_HEADERS)
  list(APPEND SODIUM_DEFINES "STDC_HEADERS=1")
endif()

# Macros the previous build system derived from its own machinery, kept for
# parity with its macro set.
list(APPEND SODIUM_DEFINES "LT_OBJDIR=\".libs/\"")

# --------------------------------------------------------------------------
# AC_C_BIGENDIAN (with the x86 shortcut the old build applied)
# --------------------------------------------------------------------------
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(i[3-6]86|amd64|x86_64|x64)$")
  set(SODIUM_BIG_ENDIAN FALSE)
else()
  test_big_endian(SODIUM_BIG_ENDIAN)
endif()
if(SODIUM_BIG_ENDIAN)
  list(APPEND SODIUM_DEFINES "NATIVE_BIG_ENDIAN=1")
else()
  list(APPEND SODIUM_DEFINES "NATIVE_LITTLE_ENDIAN=1")
  list(APPEND SODIUM_REQUIRED_DEFINES "-DNATIVE_LITTLE_ENDIAN=1")
endif()

# --------------------------------------------------------------------------
# Threads (AX_PTHREAD + the old pthread_mutex link test)
# --------------------------------------------------------------------------
set(SODIUM_HAVE_THREADS FALSE)
set(THREADS_PREFER_PTHREAD_FLAG ON)
if(SODIUM_WITH_PTHREADS)
  find_package(Threads)
endif()
if(SODIUM_WITH_PTHREADS AND Threads_FOUND)
    # AX_PTHREAD's own PTHREAD_PRIO_INHERIT probe: it runs inside AX_PTHREAD,
    # with the thread flags, whether or not libsodium's mutex test below passes.
    set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
    set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
    set(CMAKE_REQUIRED_LIBRARIES Threads::Threads)
    check_c_source_compiles("
#include <pthread.h>
int main(void) { int i = PTHREAD_PRIO_INHERIT; (void) i; return 0; }" SODIUM_HAVE_PTHREAD_PRIO_INHERIT)
    if(SODIUM_HAVE_PTHREAD_PRIO_INHERIT)
      list(APPEND SODIUM_DEFINES "HAVE_PTHREAD_PRIO_INHERIT=1")
    endif()
    # configure runs this mutex link test from AX_PTHREAD's success action, by
    # which point AX_PTHREAD has restored the original CFLAGS/LIBS: it links
    # *without* -pthread/-lpthread.  So it passes where pthreads live in libc
    # (glibc >= 2.34, musl) and fails where they do not (MinGW's winpthread).
    set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
    set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
    unset(CMAKE_REQUIRED_LIBRARIES)
    check_c_source_compiles("
#include <pthread.h>
int main(void) {
    pthread_mutex_t mutex;
    pthread_mutex_lock(&mutex);
    pthread_mutex_unlock(&mutex);
    return 0;
}" SODIUM_HAVE_PTHREAD)
    if(SODIUM_HAVE_PTHREAD)
      set(SODIUM_HAVE_THREADS TRUE)
      list(APPEND SODIUM_DEFINES "HAVE_PTHREAD=1")
      # AX_PTHREAD-style flag probes: PTHREAD_CFLAGS (-pthread) and
      # PTHREAD_LIBS (-lpthread).  Even on libcs with integrated pthreads,
      # State A put -pthread on every compile and link line.
      sodium_check_flag("-pthread" SODIUM_FLAG_pthread)
      if(SODIUM_FLAG_pthread)
        list(APPEND SODIUM_C_FLAGS -pthread)
        list(APPEND SODIUM_LINK_FLAGS -pthread)
      endif()
      set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
      set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
      set(CMAKE_REQUIRED_LIBRARIES pthread)
      check_c_source_compiles("
#include <pthread.h>
int main(void) {
    pthread_mutex_t mutex;
    pthread_mutex_lock(&mutex);
    pthread_mutex_unlock(&mutex);
    return 0;
}" SODIUM_PTHREAD_LIB)
      unset(CMAKE_REQUIRED_LIBRARIES)
      # What State A put into Libs.private ("$PTHREAD_LIBS $PTHREAD_CFLAGS ")
      set(SODIUM_PKGCONFIG_LIBS_PRIVATE "")
      if(SODIUM_PTHREAD_LIB)
        set(SODIUM_PKGCONFIG_LIBS_PRIVATE "-lpthread ")
      endif()
      if(SODIUM_FLAG_pthread)
        set(SODIUM_PKGCONFIG_LIBS_PRIVATE "${SODIUM_PKGCONFIG_LIBS_PRIVATE}-pthread ")
      endif()
    endif()
    unset(CMAKE_REQUIRED_LIBRARIES)
endif()

# --------------------------------------------------------------------------
# AC_C_VARARRAYS
# --------------------------------------------------------------------------
sodium_check_compiles("
int main(void) {
    static int x;
    char a[++x];
    a[sizeof a - 1] = 0;
    return a[0];
}" SODIUM_HAVE_C_VARARRAYS)
if(SODIUM_HAVE_C_VARARRAYS)
  list(APPEND SODIUM_DEFINES "HAVE_C_VARARRAYS=1")
endif()

# --------------------------------------------------------------------------
# AX_CHECK_CATCHABLE_SEGV / AX_CHECK_CATCHABLE_ABRT (run probes)
# --------------------------------------------------------------------------
# A cross build cannot run the probe; configure records "unknown" and defines
# neither macro, so neither does this.
if(NOT CMAKE_CROSSCOMPILING OR CMAKE_CROSSCOMPILING_EMULATOR)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_runs("
  #include <signal.h>
  #include <stdlib.h>
  static void sig(int _) { (void) _; exit(0); }
  int main(void) {
      volatile unsigned char * volatile x = (volatile unsigned char *) malloc(8);
      size_t i;
  #ifdef SIGPROT
      signal(SIGPROT, sig);
  #endif
      signal(SIGSEGV, sig);
      signal(SIGBUS, sig);
  #if !defined(__SANITIZE_ADDRESS__) && !defined(__EMSCRIPTEN__)
      *((volatile unsigned char *) -1) = 0xd0;
      *((volatile unsigned char *) 1) = 0xd0;
      for (i = 0; i < 10000000; i += 1024) { x[-i] = x[i] = (unsigned char) i; }
  #endif
      free((void *) x);
      return 1;
  }" SODIUM_HAVE_CATCHABLE_SEGV)
  if(SODIUM_HAVE_CATCHABLE_SEGV)
    list(APPEND SODIUM_DEFINES "HAVE_CATCHABLE_SEGV=1")
  endif()

  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_runs("
  #include <signal.h>
  #include <stdlib.h>
  #ifndef SIGABRT
  # error SIGABRT is not defined
  #endif
  static void sigabrt_handler_3(int _) { (void) _; exit(0); }
  static void sigabrt_handler_2(int _) { (void) _; signal(SIGABRT, sigabrt_handler_3); abort(); exit(1); }
  static void sigabrt_handler_1(int _) { (void) _; signal(SIGABRT, sigabrt_handler_2); abort(); exit(1); }
  int main(void) {
      signal(SIGABRT, sigabrt_handler_1);
      abort();
      return 1;
  }" SODIUM_HAVE_CATCHABLE_ABRT)
  if(SODIUM_HAVE_CATCHABLE_ABRT)
    list(APPEND SODIUM_DEFINES "HAVE_CATCHABLE_ABRT=1")
  endif()
endif()

# --------------------------------------------------------------------------
# AX_TLS: thread-local storage class (only probed when threads are used)
# --------------------------------------------------------------------------
set(SODIUM_TLS_KEYWORD "")
if(SODIUM_HAVE_THREADS)
  foreach(_tls_keyword thread_local _Thread_local __thread "__declspec(thread)")
    string(MAKE_C_IDENTIFIER "SODIUM_TLS_${_tls_keyword}" _tls_var)
    sodium_check_compiles("
#include <stdlib.h>
static ${_tls_keyword} int bar;
int main(void) { bar = 0; return bar; }" ${_tls_var})
    if(${_tls_var})
      set(SODIUM_TLS_KEYWORD "${_tls_keyword}")
      break()
    endif()
  endforeach()
  if(SODIUM_TLS_KEYWORD)
    list(APPEND SODIUM_DEFINES "TLS=${SODIUM_TLS_KEYWORD}")
  endif()
endif()

# --------------------------------------------------------------------------
# Global compile flags, each gated on the compiler accepting it.
# --------------------------------------------------------------------------

# -fvisibility=hidden decides the exported symbol set; never optional.
sodium_check_flag("-fvisibility=hidden" SODIUM_FLAG_fvisibility_hidden)

# -fPIC (skipped for the Windows-ish hosts, as in the old build)
if(NOT WIN32 AND NOT CYGWIN)
  sodium_check_flag("-fPIC" SODIUM_FLAG_fPIC)
  if(SODIUM_FLAG_fPIC)
    list(APPEND SODIUM_C_FLAGS -fPIC)
  endif()
endif()

# -fPIE + -pie (--disable-pie, forced off for mingw/cygwin/msys/eabi)
if(SODIUM_ENABLE_PIE AND NOT WIN32 AND NOT CYGWIN)
  sodium_check_flag("-fPIE" SODIUM_FLAG_fPIE)
  if(SODIUM_FLAG_fPIE)
    sodium_check_flag("-pie" SODIUM_FLAG_pie)
    if(SODIUM_FLAG_pie)
      list(APPEND SODIUM_C_FLAGS -fPIE)
      list(APPEND SODIUM_LINK_FLAGS -pie)
    endif()
  endif()
endif()

sodium_check_flag("-fno-strict-aliasing" SODIUM_FLAG_fno_strict_aliasing)
if(SODIUM_FLAG_fno_strict_aliasing)
  list(APPEND SODIUM_C_FLAGS -fno-strict-aliasing)
endif()

sodium_check_flag("-fno-strict-overflow" SODIUM_FLAG_fno_strict_overflow)
if(SODIUM_FLAG_fno_strict_overflow)
  list(APPEND SODIUM_C_FLAGS -fno-strict-overflow)
else()
  sodium_check_flag("-fwrapv" SODIUM_FLAG_fwrapv)
  if(SODIUM_FLAG_fwrapv)
    list(APPEND SODIUM_C_FLAGS -fwrapv)
  endif()
endif()

# -flax-vector-conversions: only for pre-4.3 non-clang GCC on x86
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(i[3-6]86|amd64|x86_64)$")
  sodium_check_compiles("
#if !defined(__clang__) && defined(__GNUC__) && ((__GNUC__ << 8) | __GNUC_MINOR__) < 0x403
# error old gcc
#endif
int main(void) { return 0; }" SODIUM_GCC_NEW_ENOUGH)
  if(NOT SODIUM_GCC_NEW_ENOUGH)
    sodium_check_flag("-flax-vector-conversions" SODIUM_FLAG_flax_vector_conversions)
    if(SODIUM_FLAG_flax_vector_conversions)
      list(APPEND SODIUM_C_FLAGS -flax-vector-conversions)
    endif()
  endif()
endif()

# Windows-only hardening flags from the old build
if(WIN32 OR CYGWIN)
  foreach(_wlflag "-Wl,--dynamicbase" "-Wl,--high-entropy-va" "-Wl,--nxcompat")
    string(MAKE_C_IDENTIFIER "SODIUM_LINK_${_wlflag}" _wlvar)
    sodium_check_flag("${_wlflag}" ${_wlvar})
    if(${_wlvar})
      list(APPEND SODIUM_LINK_FLAGS "${_wlflag}")
    endif()
  endforeach()
  sodium_check_flag("-fno-asynchronous-unwind-tables" SODIUM_FLAG_fno_async_unwind)
  if(SODIUM_FLAG_fno_async_unwind)
    list(APPEND SODIUM_C_FLAGS -fno-asynchronous-unwind-tables)
  endif()
endif()

# -fstack-protector (--disable-ssp turns this off; some hosts are excluded)
if(SODIUM_ENABLE_SSP AND NOT CMAKE_SYSTEM_NAME MATCHES "^(SunOS|Haiku)" AND NOT WIN32 AND NOT CYGWIN)
  # the old build required the flag to both compile and link
  sodium_check_flag("-fstack-protector" SODIUM_FLAG_fstack_protector)
  if(SODIUM_FLAG_fstack_protector)
    list(APPEND SODIUM_C_FLAGS -fstack-protector)
  endif()
endif()

sodium_check_flag("-Wno-deprecated-declarations" SODIUM_FLAG_Wno_deprecated_declarations)
if(SODIUM_FLAG_Wno_deprecated_declarations)
  list(APPEND SODIUM_C_FLAGS -Wno-deprecated-declarations)
endif()
sodium_check_flag("-Wno-unknown-pragmas" SODIUM_FLAG_Wno_unknown_pragmas)
if(SODIUM_FLAG_Wno_unknown_pragmas)
  list(APPEND SODIUM_C_FLAGS -Wno-unknown-pragmas)
endif()

# Hardening link flags (ELF hosts)
if(NOT APPLE AND NOT WIN32 AND NOT CYGWIN)
  foreach(_zflag relro now noexecstack)
    string(MAKE_C_IDENTIFIER "SODIUM_LINK_z_${_zflag}" _zvar)
    sodium_check_flag("-Wl,-z,${_zflag}" ${_zvar})
    if(${_zvar})
      list(APPEND SODIUM_LINK_FLAGS "-Wl,-z,${_zflag}")
    endif()
  endforeach()
endif()

# -ftls-model=local-dynamic, only when TLS is available (AX_TLS gate)
if(SODIUM_TLS_KEYWORD)
  sodium_check_flag("-ftls-model=local-dynamic" SODIUM_FLAG_ftls_model)
  if(SODIUM_FLAG_ftls_model)
    list(APPEND SODIUM_C_FLAGS -ftls-model=local-dynamic)
  endif()
endif()

# --------------------------------------------------------------------------
# Inline asm / CPU-specific source selection
# --------------------------------------------------------------------------
sodium_check_compiles("
#ifdef __FILC__
# error inline assembly is not supported with FilC
#endif
int main(void) {
    int a = 42;
    int *pnt = &a;
    __asm__ __volatile__ (\"\" : : \"r\"(pnt) : \"memory\");
    return 0;
}" SODIUM_HAVE_INLINE_ASM)
if(SODIUM_HAVE_INLINE_ASM)
  list(APPEND SODIUM_DEFINES "HAVE_INLINE_ASM=1")
endif()

set(SODIUM_HAVE_AMD64_ASM FALSE)
set(SODIUM_HAVE_AVX_ASM FALSE)
set(SODIUM_HAVE_CPUID FALSE)
if(SODIUM_ENABLE_ASM)
  sodium_check_compiles([=[
int main(void) {
#if defined(__amd64) || defined(__amd64__) || defined(__x86_64__)
# if defined(__CYGWIN__) || defined(__MINGW32__) || defined(__MINGW64__) || defined(_WIN32) || defined(_WIN64)
#  error Windows x86_64 calling conventions are not supported yet
# endif
#else
# error !x86_64
#endif
    unsigned char i = 0, o = 0, t;
    __asm__ __volatile__ ("pxor %%xmm12, %%xmm6 \\n"
                          "movb (%[i]), %[t] \\n"
                          "addb %[t], (%[o]) \\n"
                          : [t] "=&r"(t)
                          : [o] "D"(&o), [i] "S"(&i)
                          : "memory", "flags", "cc");
    return 0;
}]=] SODIUM_HAVE_AMD64_ASM_PROBE)
  if(SODIUM_HAVE_AMD64_ASM_PROBE)
    set(SODIUM_HAVE_AMD64_ASM TRUE)
    list(APPEND SODIUM_DEFINES "HAVE_AMD64_ASM=1")
  endif()

  sodium_check_compiles("
int main(void) {
#if defined(__amd64) || defined(__amd64__) || defined(__x86_64__)
# if defined(__CYGWIN__) || defined(__MINGW32__) || defined(__MINGW64__) || defined(_WIN32) || defined(_WIN64)
#  error Windows x86_64 calling conventions are not supported yet
# endif
#else
# error !x86_64
#endif
    __asm__ __volatile__ (\"vpunpcklqdq %xmm0,%xmm13,%xmm0\");
    return 0;
}" SODIUM_HAVE_AVX_ASM_PROBE)
  if(SODIUM_HAVE_AVX_ASM_PROBE)
    set(SODIUM_HAVE_AVX_ASM TRUE)
    list(APPEND SODIUM_DEFINES "HAVE_AVX_ASM=1")
  endif()

  sodium_check_compiles("
int main(void) {
    unsigned int cpu_info[4];
    __asm__ __volatile__ (\"xchgl %%ebx, %k1; cpuid; xchgl %%ebx, %k1\" :
                          \"=a\" (cpu_info[0]), \"=&r\" (cpu_info[1]),
                          \"=c\" (cpu_info[2]), \"=d\" (cpu_info[3]) :
                          \"0\" (0U), \"2\" (0U));
    return 0;
}" SODIUM_HAVE_CPUID_PROBE)
  if(SODIUM_HAVE_CPUID_PROBE)
    set(SODIUM_HAVE_CPUID TRUE)
    list(APPEND SODIUM_DEFINES "HAVE_CPUID=1")
  endif()

  # ASM_HIDE_SYMBOL: .private_extern first, then .hidden
  set(SODIUM_ASM_HIDE_SYMBOL "")
  sodium_check_compiles([=[
int main(void) {
    __asm__ __volatile__ (".private_extern dummy_symbol \\n"
                          ".private_extern _dummy_symbol \\n"
                          ".globl dummy_symbol \\n"
                          ".globl _dummy_symbol \\n"
                          "dummy_symbol: \\n"
                          "_dummy_symbol: \\n"
                          "    nop \\n");
    return 0;
}]=] SODIUM_ASM_PRIVATE_EXTERN)
  if(SODIUM_ASM_PRIVATE_EXTERN)
    set(SODIUM_ASM_HIDE_SYMBOL ".private_extern")
  endif()
  sodium_check_compiles([=[
int main(void) {
    __asm__ __volatile__ (".hidden dummy_symbol \\n"
                          ".hidden _dummy_symbol \\n"
                          ".globl dummy_symbol \\n"
                          ".globl _dummy_symbol \\n"
                          "dummy_symbol: \\n"
                          "_dummy_symbol: \\n"
                          "    nop \\n");
    return 0;
}]=] SODIUM_ASM_HIDDEN)
  if(SODIUM_ASM_HIDDEN)
    if(SODIUM_ASM_HIDE_SYMBOL STREQUAL "")
      set(SODIUM_ASM_HIDE_SYMBOL ".hidden")
    else()
      # both directives accepted: the old build could not reliably pick one
      set(SODIUM_ASM_HIDE_SYMBOL "")
    endif()
  endif()
  if(NOT SODIUM_ASM_HIDE_SYMBOL STREQUAL "")
    list(APPEND SODIUM_DEFINES "ASM_HIDE_SYMBOL=${SODIUM_ASM_HIDE_SYMBOL}")
  endif()
endif()

# --------------------------------------------------------------------------
# 128-bit arithmetic (AC program for HAVE_TI_MODE)
# --------------------------------------------------------------------------
sodium_check_compiles("
#if !defined(__clang__) && !defined(__GNUC__) && !defined(__SIZEOF_INT128__)
# error mode(TI) is a gcc extension, and __int128 is not available
#endif
#if defined(__clang__) && !defined(__x86_64__) && !defined(__aarch64__)
# error clang does not properly handle the 128-bit type on 32-bit systems
#endif
#ifndef NATIVE_LITTLE_ENDIAN
# error libsodium currently expects a little endian CPU for the 128-bit type
#endif
#ifdef __EMSCRIPTEN__
# error emscripten currently doesn't support some operations on integers larger than 64 bits
#endif
#include <stddef.h>
#include <stdint.h>
#if defined(__SIZEOF_INT128__)
typedef unsigned __int128 uint128_t;
#else
typedef unsigned uint128_t __attribute__((mode(TI)));
#endif
void fcontract(uint128_t *t) {
  *t += 0x8000000000000 - 1;
  *t *= *t;
  *t >>= 84;
}
int main(void) {
    (void) fcontract;
    return 0;
}" SODIUM_HAVE_TI_MODE)
if(SODIUM_HAVE_TI_MODE)
  list(APPEND SODIUM_DEFINES "HAVE_TI_MODE=1")
endif()

# --------------------------------------------------------------------------
# Weak symbols / atomics / fences
# --------------------------------------------------------------------------
sodium_check_compiles("
#if !defined(__ELF__) && !defined(__APPLE_CC__)
# error Support for weak symbols may not be available
#endif
__attribute__((weak)) void __dummy(void *x) { (void) x; }
void f(void *x) { __dummy(x); }
int main(void) { f(0); return 0; }" SODIUM_HAVE_WEAK_SYMBOLS)
if(SODIUM_HAVE_WEAK_SYMBOLS)
  list(APPEND SODIUM_DEFINES "HAVE_WEAK_SYMBOLS=1")
endif()

sodium_check_compiles("
int main(void) {
    static volatile int _sodium_lock;
    __sync_lock_test_and_set(&_sodium_lock, 1);
    __sync_lock_release(&_sodium_lock);
    return 0;
}" SODIUM_HAVE_ATOMIC_OPS)
if(SODIUM_HAVE_ATOMIC_OPS)
  list(APPEND SODIUM_DEFINES "HAVE_ATOMIC_OPS=1")
endif()

sodium_check_compiles("
#include <stdatomic.h>
int main(void) {
    atomic_thread_fence(memory_order_acquire);
    return 0;
}" SODIUM_HAVE_C11_MEMORY_FENCES)
if(SODIUM_HAVE_C11_MEMORY_FENCES)
  list(APPEND SODIUM_DEFINES "HAVE_C11_MEMORY_FENCES=1")
endif()

sodium_check_compiles("
int main(void) {
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    return 0;
}" SODIUM_HAVE_GCC_MEMORY_FENCES)
if(SODIUM_HAVE_GCC_MEMORY_FENCES)
  list(APPEND SODIUM_DEFINES "HAVE_GCC_MEMORY_FENCES=1")
endif()

# --------------------------------------------------------------------------
# _xgetbv (Windows/MSVC intrinsic; expected to fail elsewhere)
# --------------------------------------------------------------------------
sodium_check_compiles("
#include <intrin.h>
int main(void) { (void) _xgetbv(0); return 0; }" SODIUM_HAVE__XGETBV)
if(SODIUM_HAVE__XGETBV)
  list(APPEND SODIUM_DEFINES "HAVE__XGETBV=1")
endif()

# --------------------------------------------------------------------------
# __STDC_LIMIT_MACROS / __STDC_CONSTANT_MACROS (the old build added them to
# CPPFLAGS only when the limit macros are not available without)
# --------------------------------------------------------------------------
sodium_check_compiles("
#include <limits.h>
#include <stdint.h>
int main(void) {
    (void) SIZE_MAX;
    (void) UINT64_MAX;
    return 0;
}" SODIUM_STDC_LIMIT_MACROS_NOT_NEEDED)
if(NOT SODIUM_STDC_LIMIT_MACROS_NOT_NEEDED)
  list(APPEND SODIUM_DEFINES "__STDC_LIMIT_MACROS" "__STDC_CONSTANT_MACROS")
endif()

# --------------------------------------------------------------------------
# AC_FUNC_ALLOCA
# --------------------------------------------------------------------------
if(SODIUM_HAVE_ALLOCA_H)
  sodium_check_compiles("
#include <alloca.h>
int main(void) { char *p = (char *) alloca(2 * sizeof(int)); if (p) return 0; return 1; }" SODIUM_HAVE_ALLOCA)
else()
  sodium_check_compiles("
#ifdef __GNUC__
# define alloca __builtin_alloca
#endif
int main(void) { char *p = (char *) alloca(1); if (p) return 0; return 1; }" SODIUM_HAVE_ALLOCA)
endif()
if(SODIUM_HAVE_ALLOCA)
  list(APPEND SODIUM_DEFINES "HAVE_ALLOCA=1")
endif()

# --------------------------------------------------------------------------
# Function checks (AC_CHECK_FUNCS).  Using the headers that declare the
# functions keeps the probes honest: hide the header and the macro goes too.
# --------------------------------------------------------------------------
function(sodium_check_symbol macro symbol headers)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_symbol_exists("${symbol}" "${headers}" ${macro})
  if(${macro})
    list(APPEND SODIUM_DEFINES "${macro}=1")
    set(SODIUM_DEFINES "${SODIUM_DEFINES}" PARENT_SCOPE)
  endif()
endfunction()

# AC_CHECK_FUNCS equivalent: a link test against a dummy prototype, with no
# header -- the function only has to exist in the libraries being linked
# (the C library, plus the thread library once pthreads were adopted).
include(CheckFunctionExists)
function(sodium_check_func macro func)
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  if(SODIUM_HAVE_THREADS AND SODIUM_PTHREAD_LIB)
    set(CMAKE_REQUIRED_LIBRARIES pthread)
  endif()
  check_function_exists("${func}" ${macro})
  if(${macro})
    list(APPEND SODIUM_DEFINES "${macro}=1")
    set(SODIUM_DEFINES "${SODIUM_DEFINES}" PARENT_SCOPE)
  endif()
endfunction()

sodium_check_func(HAVE_ARC4RANDOM arc4random)
sodium_check_func(HAVE_ARC4RANDOM_BUF arc4random_buf)
sodium_check_func(HAVE_MMAP mmap)
sodium_check_func(HAVE_MLOCK mlock)
sodium_check_func(HAVE_MADVISE madvise)
sodium_check_func(HAVE_MPROTECT mprotect)
sodium_check_func(HAVE_RAISE raise)
sodium_check_func(HAVE_SYSCONF sysconf)
sodium_check_symbol(HAVE_GETRANDOM       getrandom      "stdlib.h;unistd.h;sys/random.h")
sodium_check_symbol(HAVE_GETENTROPY      getentropy     "stdlib.h;unistd.h;sys/random.h")
sodium_check_func(HAVE_GETPID getpid)
sodium_check_func(HAVE_GETAUXVAL getauxval)
sodium_check_func(HAVE_ELF_AUX_INFO elf_aux_info)
sodium_check_func(HAVE_POSIX_MEMALIGN posix_memalign)
sodium_check_func(HAVE_NANOSLEEP nanosleep)
sodium_check_func(HAVE_CLOCK_GETTIME clock_gettime)
sodium_check_func(HAVE_MEMSET_S memset_s)
sodium_check_func(HAVE_EXPLICIT_BZERO explicit_bzero)
sodium_check_func(HAVE_MEMSET_EXPLICIT memset_explicit)
sodium_check_func(HAVE_EXPLICIT_MEMSET explicit_memset)

# --------------------------------------------------------------------------
# ARM crypto extensions (aarch64 hosts only)
# --------------------------------------------------------------------------
set(SODIUM_FLAGS_ARMCRYPTO "")
set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT}")
set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
check_c_source_compiles("
#ifndef __aarch64__
#error Not aarch64
#endif
#include <arm_neon.h>
int main(void) { (void) 0; return 0; }" SODIUM_TARGET_AARCH64)

if(SODIUM_TARGET_AARCH64)
  set(_sodium_armcrypto_prog "
#ifndef __ARM_FEATURE_CRYPTO
#  define __ARM_FEATURE_CRYPTO 1
#endif
#ifndef __ARM_FEATURE_AES
#  define __ARM_FEATURE_AES 1
#endif
#include <arm_neon.h>
#ifdef __clang__
#  pragma clang attribute push(__attribute__((target(\"neon,crypto,aes\"))), apply_to = function)
#elif defined(__GNUC__)
#  pragma GCC target(\"+simd+crypto\")
#endif
int main(void) {
    int64x2_t x = { 0, 0 };
    vaeseq_u8(vmovq_n_u8(0), vmovq_n_u8(0));
    vmull_high_p64(vreinterpretq_p64_s64(x), vreinterpretq_p64_s64(x));
#ifdef __clang__
#  pragma clang attribute pop
#endif
    (void) 0;
    return 0;
}")
  sodium_check_compiles("${_sodium_armcrypto_prog}" SODIUM_HAVE_ARMCRYPTO_PRAGMA)
  if(SODIUM_HAVE_ARMCRYPTO_PRAGMA)
    list(APPEND SODIUM_DEFINES "HAVE_ARMCRYPTO=1")
  else()
    sodium_check_flag("-march=armv8-a+crypto+aes" SODIUM_FLAG_march_armv8_crypto)
    if(SODIUM_FLAG_march_armv8_crypto)
      set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} -march=armv8-a+crypto+aes")
      set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
      check_c_source_compiles("${_sodium_armcrypto_prog}" SODIUM_HAVE_ARMCRYPTO_MARCH)
      if(SODIUM_HAVE_ARMCRYPTO_MARCH)
        list(APPEND SODIUM_DEFINES "HAVE_ARMCRYPTO=1")
        set(SODIUM_FLAGS_ARMCRYPTO "-march=armv8-a+crypto+aes")
      endif()
    endif()
  endif()
endif()

# --------------------------------------------------------------------------
# x86 ISA probes.  Each mirrors the old build: put the -m flag on the probe
# command line, compile+link an intrinsics program, and only then define
# HAVE_* and allow the flag onto the per-group compile lines.
# --------------------------------------------------------------------------
set(SODIUM_FLAGS_MMX "")
set(SODIUM_FLAGS_SSE2 "")
set(SODIUM_FLAGS_SSE3 "")
set(SODIUM_FLAGS_SSSE3 "")
set(SODIUM_FLAGS_SSE41 "")
set(SODIUM_FLAGS_AVX "")
set(SODIUM_FLAGS_AVX2 "")
set(SODIUM_FLAGS_AVX512F "")
set(SODIUM_FLAGS_AESNI "")
set(SODIUM_FLAGS_PCLMUL "")
set(SODIUM_FLAGS_RDRAND "")

# helper for one ISA level: probe the flag (AX_CHECK_COMPILE_FLAG style),
# then compile+link the intrinsics program with the flag in effect.
function(sodium_isa_probe flag source have_var flag_out)
  string(MAKE_C_IDENTIFIER "SODIUM_ISA_FLAG_${flag}" _flag_var)
  sodium_check_flag("${flag}" ${_flag_var})
  set(_have FALSE)
  if(${_flag_var})
    set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} ${flag}")
    set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
    string(MAKE_C_IDENTIFIER "SODIUM_PROBE_${have_var}" _probe_var)
    check_c_source_compiles("${source}" ${_probe_var})
    if(${_probe_var})
      set(_have TRUE)
    endif()
  endif()
  if(_have)
    list(APPEND SODIUM_DEFINES "${have_var}=1")
    set(SODIUM_DEFINES "${SODIUM_DEFINES}" PARENT_SCOPE)
    set(${flag_out} "${flag}" PARENT_SCOPE)
    set(${have_var} TRUE PARENT_SCOPE)
  else()
    set(${flag_out} "" PARENT_SCOPE)
    set(${have_var} FALSE PARENT_SCOPE)
  endif()
endfunction()

sodium_isa_probe("-mmmx" "
#pragma GCC target(\"mmx\")
#include <mmintrin.h>
int main(void) { __m64 x = _mm_setzero_si64(); (void) x; return 0; }" HAVE_MMINTRIN_H SODIUM_FLAGS_MMX)

sodium_isa_probe("-msse2" "
#pragma GCC target(\"sse2\")
#ifndef __SSE2__
# define __SSE2__
#endif
#include <emmintrin.h>
int main(void) {
    __m128d x = _mm_setzero_pd();
    __m128i z = _mm_srli_epi64(_mm_setzero_si128(), 26);
    (void) x; (void) z;
    return 0;
}" HAVE_EMMINTRIN_H SODIUM_FLAGS_SSE2)

sodium_isa_probe("-msse3" "
#pragma GCC target(\"sse3\")
#include <pmmintrin.h>
int main(void) {
    __m128 x = _mm_addsub_ps(_mm_cvtpd_ps(_mm_setzero_pd()),
                             _mm_cvtpd_ps(_mm_setzero_pd()));
    (void) x;
    return 0;
}" HAVE_PMMINTRIN_H SODIUM_FLAGS_SSE3)

sodium_isa_probe("-mssse3" "
#pragma GCC target(\"ssse3\")
#include <tmmintrin.h>
int main(void) { __m64 x = _mm_abs_pi32(_m_from_int(0)); (void) x; return 0; }" HAVE_TMMINTRIN_H SODIUM_FLAGS_SSSE3)

sodium_isa_probe("-msse4.1" "
#pragma GCC target(\"sse4.1\")
#include <smmintrin.h>
int main(void) { __m128i x = _mm_minpos_epu16(_mm_setzero_si128()); (void) x; return 0; }" HAVE_SMMINTRIN_H SODIUM_FLAGS_SSE41)

sodium_isa_probe("-mavx" "
#pragma GCC target(\"avx\")
#include <immintrin.h>
int main(void) { _mm256_zeroall(); return 0; }" HAVE_AVXINTRIN_H SODIUM_FLAGS_AVX)

sodium_isa_probe("-mavx2" "
#pragma GCC target(\"avx2\")
#include <immintrin.h>
int main(void) {
    __m256 x = _mm256_set1_ps(3.14);
    __m256 y = _mm256_permutevar8x32_ps(x, _mm256_set1_epi32(42));
    return _mm256_movemask_ps(_mm256_cmp_ps(x, y, _CMP_NEQ_OQ));
}" HAVE_AVX2INTRIN_H SODIUM_FLAGS_AVX2)
if(HAVE_AVX2INTRIN_H)
  # the old build checked whether _mm256_broadcastsi128_si256 needs a local alias
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} -mavx2")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_compiles("
#pragma GCC target(\"avx2\")
#include <immintrin.h>
int main(void) { __m256i y = _mm256_broadcastsi128_si256(_mm_setzero_si128()); (void) y; return 0; }" SODIUM_AVX2_BROADCAST_OK)
  if(NOT SODIUM_AVX2_BROADCAST_OK)
    list(APPEND SODIUM_DEFINES "_mm256_broadcastsi128_si256=_mm_broadcastsi128_si256")
  endif()
endif()

sodium_isa_probe("-mavx512f" "
#pragma GCC target(\"avx512f\")
#include <immintrin.h>
int main(void) {
#ifndef __AVX512F__
# error No AVX512 support
#elif defined(__clang__)
# if __clang_major__ < 4
#  error Compiler AVX512 support may be broken
# endif
#elif defined(__GNUC__)
# if __GNUC__ < 6
#  error Compiler AVX512 support may be broken
# endif
#endif
    __m512i x = _mm512_setzero_epi32();
    __m512i y = _mm512_permutexvar_epi64(_mm512_setr_epi64(0, 1, 4, 5, 2, 3, 6, 7), x);
    (void) y;
    return 0;
}" HAVE_AVX512FINTRIN_H SODIUM_FLAGS_AVX512F)
if(NOT HAVE_AVX512FINTRIN_H)
  # the old build added -mno-avx512f globally when AVX512F is unavailable
  sodium_check_flag("-mno-avx512f" SODIUM_FLAG_mno_avx512f)
  if(SODIUM_FLAG_mno_avx512f)
    list(APPEND SODIUM_C_FLAGS -mno-avx512f)
  endif()
endif()

# AES-NI + PCLMULQDQ: one HAVE_WMMINTRIN_H probe, two group flags
sodium_check_flag("-maes" SODIUM_ISA_FLAG_maes)
sodium_check_flag("-mpclmul" SODIUM_ISA_FLAG_mpclmul)
set(_sodium_aes_flags "")
if(SODIUM_ISA_FLAG_maes)
  list(APPEND _sodium_aes_flags -maes)
endif()
if(SODIUM_ISA_FLAG_mpclmul)
  list(APPEND _sodium_aes_flags -mpclmul)
endif()
if(SODIUM_ISA_FLAG_maes AND SODIUM_ISA_FLAG_mpclmul)
  string(REPLACE ";" " " _sodium_aes_flags_str "${_sodium_aes_flags}")
  set(CMAKE_REQUIRED_FLAGS "${SODIUM_PROBE_OPT} ${_sodium_aes_flags_str}")
  set(CMAKE_REQUIRED_DEFINITIONS ${SODIUM_REQUIRED_DEFINES})
  check_c_source_compiles("
#pragma GCC target(\"aes\")
#pragma GCC target(\"pclmul\")
#include <wmmintrin.h>
int main(void) {
    __m128i x = _mm_aesimc_si128(_mm_setzero_si128());
    __m128i y = _mm_clmulepi64_si128(_mm_setzero_si128(), _mm_setzero_si128(), 0);
    (void) x; (void) y;
    return 0;
}" SODIUM_HAVE_WMMINTRIN_H_PROBE)
  if(SODIUM_HAVE_WMMINTRIN_H_PROBE)
    list(APPEND SODIUM_DEFINES "HAVE_WMMINTRIN_H=1")
    set(SODIUM_FLAGS_AESNI "-maes")
    set(SODIUM_FLAGS_PCLMUL "-mpclmul")
  endif()
endif()

sodium_isa_probe("-mrdrnd" "
#pragma GCC target(\"rdrnd\")
#include <immintrin.h>
int main(void) { unsigned long long x; _rdrand64_step(&x); return 0; }" HAVE_RDRAND SODIUM_FLAGS_RDRAND)

# Per-source-group flag sets, composed exactly like src/libsodium/Makefile.am
# composed @CFLAGS_*@ substitutions.
set(SODIUM_FLAGS_GROUP_RDRAND    ${SODIUM_FLAGS_RDRAND})
set(SODIUM_FLAGS_GROUP_ARMCRYPTO ${SODIUM_FLAGS_ARMCRYPTO})
set(SODIUM_FLAGS_GROUP_AESNI     ${SODIUM_FLAGS_SSE2} ${SODIUM_FLAGS_SSSE3} ${SODIUM_FLAGS_AVX} ${SODIUM_FLAGS_AESNI} ${SODIUM_FLAGS_PCLMUL})
set(SODIUM_FLAGS_GROUP_SSE2      ${SODIUM_FLAGS_SSE2})
set(SODIUM_FLAGS_GROUP_SSSE3     ${SODIUM_FLAGS_SSE2} ${SODIUM_FLAGS_SSSE3})
set(SODIUM_FLAGS_GROUP_SSE41     ${SODIUM_FLAGS_SSE2} ${SODIUM_FLAGS_SSSE3} ${SODIUM_FLAGS_SSE41})
set(SODIUM_FLAGS_GROUP_AVX2      ${SODIUM_FLAGS_SSE2} ${SODIUM_FLAGS_SSSE3} ${SODIUM_FLAGS_SSE41} ${SODIUM_FLAGS_AVX} ${SODIUM_FLAGS_AVX2})
set(SODIUM_FLAGS_GROUP_AVX512F   ${SODIUM_FLAGS_SSE2} ${SODIUM_FLAGS_SSSE3} ${SODIUM_FLAGS_SSE41} ${SODIUM_FLAGS_AVX} ${SODIUM_FLAGS_AVX2} ${SODIUM_FLAGS_AVX512F})

# --------------------------------------------------------------------------
# The build was properly configured (asserted by private/common.h)
# --------------------------------------------------------------------------
list(APPEND SODIUM_DEFINES "CONFIGURED=1")
