# src/libsodium/CMakeLists.txt
#
# Library targets.  The source lists mirror src/libsodium/Makefile.am from
# the Autotools build, including the per-ISA source groups whose files are
# compiled with their own -m flags while the rest of the library is compiled
# with none of them.

# ---------------------------------------------------------------------------
# Generated version header (from the plain substitution template kept in the
# source tree; configure_file consumes it directly).
# ---------------------------------------------------------------------------
set(VERSION "${PROJECT_VERSION}")
configure_file(
  "${CMAKE_CURRENT_SOURCE_DIR}/include/sodium/version.h.in"
  "${SODIUM_GENERATED_INCLUDE_DIR}/sodium/version.h"
  @ONLY)

# ---------------------------------------------------------------------------
# Source lists
# ---------------------------------------------------------------------------

# Baseline group: compiled with no ISA-specific flags.
set(SODIUM_SOURCES
  crypto_aead/aegis128l/aead_aegis128l.c
  crypto_aead/aegis128l/aegis128l_soft.c
  crypto_aead/aegis256/aead_aegis256.c
  crypto_aead/aegis256/aegis256_soft.c
  crypto_aead/aes256gcm/aead_aes256gcm.c
  crypto_aead/chacha20poly1305/aead_chacha20poly1305.c
  crypto_aead/xchacha20poly1305/aead_xchacha20poly1305.c
  crypto_auth/crypto_auth.c
  crypto_auth/hmacsha256/auth_hmacsha256.c
  crypto_auth/hmacsha512/auth_hmacsha512.c
  crypto_auth/hmacsha512256/auth_hmacsha512256.c
  crypto_box/crypto_box.c
  crypto_box/crypto_box_easy.c
  crypto_box/crypto_box_seal.c
  crypto_box/curve25519xsalsa20poly1305/box_curve25519xsalsa20poly1305.c
  crypto_core/ed25519/ref10/ed25519_ref10.c
  crypto_core/hchacha20/core_hchacha20.c
  crypto_core/hsalsa20/ref2/core_hsalsa20_ref2.c
  crypto_core/hsalsa20/core_hsalsa20.c
  crypto_core/salsa/ref/core_salsa_ref.c
  crypto_core/softaes/softaes.c
  crypto_generichash/crypto_generichash.c
  crypto_generichash/blake2b/generichash_blake2.c
  crypto_generichash/blake2b/ref/blake2b-compress-ref.c
  crypto_generichash/blake2b/ref/blake2b-ref.c
  crypto_generichash/blake2b/ref/generichash_blake2b.c
  crypto_hash/crypto_hash.c
  crypto_hash/sha256/hash_sha256.c
  crypto_hash/sha256/cp/hash_sha256_cp.c
  crypto_hash/sha512/hash_sha512.c
  crypto_hash/sha512/cp/hash_sha512_cp.c
  crypto_kdf/blake2b/kdf_blake2b.c
  crypto_kdf/crypto_kdf.c
  crypto_kdf/hkdf/kdf_hkdf_sha256.c
  crypto_kdf/hkdf/kdf_hkdf_sha512.c
  crypto_kx/crypto_kx.c
  crypto_onetimeauth/crypto_onetimeauth.c
  crypto_onetimeauth/poly1305/onetimeauth_poly1305.c
  crypto_onetimeauth/poly1305/donna/poly1305_donna.c
  crypto_pwhash/argon2/argon2-core.c
  crypto_pwhash/argon2/argon2-encoding.c
  crypto_pwhash/argon2/argon2-fill-block-ref.c
  crypto_pwhash/argon2/argon2.c
  crypto_pwhash/argon2/blake2b-long.c
  crypto_pwhash/argon2/pwhash_argon2i.c
  crypto_pwhash/argon2/pwhash_argon2id.c
  crypto_pwhash/crypto_pwhash.c
  crypto_scalarmult/crypto_scalarmult.c
  crypto_scalarmult/curve25519/ref10/x25519_ref10.c
  crypto_scalarmult/curve25519/scalarmult_curve25519.c
  crypto_secretbox/crypto_secretbox.c
  crypto_secretbox/crypto_secretbox_easy.c
  crypto_secretbox/xsalsa20poly1305/secretbox_xsalsa20poly1305.c
  crypto_secretstream/xchacha20poly1305/secretstream_xchacha20poly1305.c
  crypto_shorthash/crypto_shorthash.c
  crypto_shorthash/siphash24/shorthash_siphash24.c
  crypto_shorthash/siphash24/ref/shorthash_siphash24_ref.c
  crypto_sign/crypto_sign.c
  crypto_sign/ed25519/sign_ed25519.c
  crypto_sign/ed25519/ref10/keypair.c
  crypto_sign/ed25519/ref10/open.c
  crypto_sign/ed25519/ref10/sign.c
  crypto_stream/chacha20/stream_chacha20.c
  crypto_stream/chacha20/ref/chacha20_ref.c
  crypto_stream/crypto_stream.c
  crypto_stream/salsa20/stream_salsa20.c
  crypto_stream/xsalsa20/stream_xsalsa20.c
  crypto_verify/verify.c
  randombytes/randombytes.c
  randombytes/sysrandom/randombytes_sysrandom.c
  sodium/codecs.c
  sodium/core.c
  sodium/runtime.c
  sodium/utils.c
  sodium/version.c)

# HAVE_AMD64_ASM selects the xmm6 assembly salsa20 over the reference C.
if(SODIUM_HAVE_AMD64_ASM)
  list(APPEND SODIUM_SOURCES
    crypto_stream/salsa20/xmm6/salsa20_xmm6-asm.S
    crypto_stream/salsa20/xmm6/salsa20_xmm6.c)
else()
  list(APPEND SODIUM_SOURCES
    crypto_stream/salsa20/ref/salsa20_ref.c)
endif()

# HAVE_AVX_ASM selects the sandy2x curve25519 implementation.
if(SODIUM_HAVE_AVX_ASM)
  list(APPEND SODIUM_SOURCES
    crypto_scalarmult/curve25519/sandy2x/curve25519_sandy2x.c
    crypto_scalarmult/curve25519/sandy2x/fe51_invert.c
    crypto_scalarmult/curve25519/sandy2x/fe_frombytes_sandy2x.c
    crypto_scalarmult/curve25519/sandy2x/sandy2x.S)
endif()

# Sources excluded from a minimal build (Makefile.am: if !MINIMAL).
if(NOT SODIUM_MINIMAL)
  list(APPEND SODIUM_SOURCES
    crypto_box/curve25519xchacha20poly1305/box_curve25519xchacha20poly1305.c
    crypto_box/curve25519xchacha20poly1305/box_seal_curve25519xchacha20poly1305.c
    crypto_core/ed25519/core_ed25519.c
    crypto_core/ed25519/core_ristretto255.c
    crypto_pwhash/scryptsalsa208sha256/crypto_scrypt-common.c
    crypto_pwhash/scryptsalsa208sha256/scrypt_platform.c
    crypto_pwhash/scryptsalsa208sha256/pbkdf2-sha256.c
    crypto_pwhash/scryptsalsa208sha256/pwhash_scryptsalsa208sha256.c
    crypto_pwhash/scryptsalsa208sha256/nosse/pwhash_scryptsalsa208sha256_nosse.c
    crypto_scalarmult/ed25519/ref10/scalarmult_ed25519_ref10.c
    crypto_scalarmult/ristretto255/ref10/scalarmult_ristretto255_ref10.c
    crypto_secretbox/xchacha20poly1305/secretbox_xchacha20poly1305.c
    crypto_shorthash/siphash24/shorthash_siphashx24.c
    crypto_shorthash/siphash24/ref/shorthash_siphashx24_ref.c
    crypto_sign/ed25519/ref10/obsolete.c
    crypto_stream/salsa2012/ref/stream_salsa2012_ref.c
    crypto_stream/salsa2012/stream_salsa2012.c
    crypto_stream/salsa208/ref/stream_salsa208_ref.c
    crypto_stream/salsa208/stream_salsa208.c
    crypto_stream/xchacha20/stream_xchacha20.c)
endif()

# ISA groups (the noinst lib*.la convenience libraries of the Autotools
# build).  The sources are always compiled; whether the ISA flag reaches
# their compile line depends on the probes, exactly as before.
set(SODIUM_SOURCES_RDRAND
  randombytes/internal/randombytes_internal_random.c)

set(SODIUM_SOURCES_ARMCRYPTO
  crypto_aead/aegis128l/aegis128l_armcrypto.c
  crypto_aead/aegis256/aegis256_armcrypto.c
  crypto_aead/aes256gcm/armcrypto/aead_aes256gcm_armcrypto.c)

set(SODIUM_SOURCES_AESNI
  crypto_aead/aegis128l/aegis128l_aesni.c
  crypto_aead/aegis256/aegis256_aesni.c
  crypto_aead/aes256gcm/aesni/aead_aes256gcm_aesni.c)

set(SODIUM_SOURCES_SSE2
  crypto_onetimeauth/poly1305/sse2/poly1305_sse2.c)
if(NOT SODIUM_MINIMAL)
  list(APPEND SODIUM_SOURCES_SSE2
    crypto_pwhash/scryptsalsa208sha256/sse/pwhash_scryptsalsa208sha256_sse.c)
endif()
if(NOT SODIUM_HAVE_AMD64_ASM)
  list(APPEND SODIUM_SOURCES_SSE2
    crypto_stream/salsa20/xmm6int/salsa20_xmm6int-sse2.c)
endif()

set(SODIUM_SOURCES_SSSE3
  crypto_generichash/blake2b/ref/blake2b-compress-ssse3.c
  crypto_pwhash/argon2/argon2-fill-block-ssse3.c
  crypto_stream/chacha20/dolbeau/chacha20_dolbeau-ssse3.c)

set(SODIUM_SOURCES_SSE41
  crypto_generichash/blake2b/ref/blake2b-compress-sse41.c)

set(SODIUM_SOURCES_AVX2
  crypto_generichash/blake2b/ref/blake2b-compress-avx2.c
  crypto_pwhash/argon2/argon2-fill-block-avx2.c
  crypto_stream/chacha20/dolbeau/chacha20_dolbeau-avx2.c
  crypto_stream/salsa20/xmm6int/salsa20_xmm6int-avx2.c)

set(SODIUM_SOURCES_AVX512F
  crypto_pwhash/argon2/argon2-fill-block-avx512f.c)

# Attach the probed per-group flags to the sources (empty when the ISA was
# not usable, in which case the files compile to nothing, as before).
set_source_files_properties(${SODIUM_SOURCES_RDRAND}    PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_RDRAND}")
set_source_files_properties(${SODIUM_SOURCES_ARMCRYPTO} PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_ARMCRYPTO}")
set_source_files_properties(${SODIUM_SOURCES_AESNI}     PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_AESNI}")
set_source_files_properties(${SODIUM_SOURCES_SSE2}      PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_SSE2}")
set_source_files_properties(${SODIUM_SOURCES_SSSE3}     PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_SSSE3}")
set_source_files_properties(${SODIUM_SOURCES_SSE41}     PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_SSE41}")
set_source_files_properties(${SODIUM_SOURCES_AVX2}      PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_AVX2}")
set_source_files_properties(${SODIUM_SOURCES_AVX512F}   PROPERTIES COMPILE_OPTIONS "${SODIUM_FLAGS_GROUP_AVX512F}")

set(SODIUM_ALL_SOURCES
  ${SODIUM_SOURCES}
  ${SODIUM_SOURCES_RDRAND}
  ${SODIUM_SOURCES_ARMCRYPTO}
  ${SODIUM_SOURCES_AESNI}
  ${SODIUM_SOURCES_SSE2}
  ${SODIUM_SOURCES_SSSE3}
  ${SODIUM_SOURCES_SSE41}
  ${SODIUM_SOURCES_AVX2}
  ${SODIUM_SOURCES_AVX512F})

# ---------------------------------------------------------------------------
# Target configuration shared by the shared and static libraries
# ---------------------------------------------------------------------------
function(sodium_configure_library target)
  target_include_directories(${target}
    PUBLIC
      $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
      $<BUILD_INTERFACE:${SODIUM_GENERATED_INCLUDE_DIR}>
      $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
    PRIVATE
      "${CMAKE_CURRENT_SOURCE_DIR}/include/sodium"
      "${SODIUM_GENERATED_INCLUDE_DIR}/sodium")
  sodium_apply_build_settings(${target})
endfunction()

set(SODIUM_EXPORT_TARGETS "")

if(SODIUM_BUILD_SHARED)
  add_library(sodium SHARED ${SODIUM_ALL_SOURCES})
  add_library(libsodium::sodium ALIAS sodium)
  set_target_properties(sodium PROPERTIES OUTPUT_NAME sodium)
  if(WIN32 OR CYGWIN)
    # libtool names a Windows DLL lib<name>-<current - age>.dll (with
    # --disable-soname-versions, just lib<name>.dll) next to the
    # lib<name>.dll.a import library.
    if(SODIUM_SONAME_VERSIONS)
      set_target_properties(sodium PROPERTIES RUNTIME_OUTPUT_NAME "sodium-${DLL_VERSION}")
    endif()
  elseif(SODIUM_SONAME_VERSIONS)
    set_target_properties(sodium PROPERTIES
      VERSION ${SODIUM_SO_VERSION}
      SOVERSION ${SODIUM_SO_MAJOR})
  endif()
  # Makefile.am: when the linker can write one (HAVE_LD_OUTPUT_DEF), the export
  # list goes to libsodium-$(DLL_VERSION).def and is installed with the DLL.
  include(CheckCSourceCompiles)
  set(CMAKE_REQUIRED_LINK_OPTIONS "-Wl,--output-def,${CMAKE_CURRENT_BINARY_DIR}/conftest.def")
  check_c_source_compiles("int main(void) { return 0; }" SODIUM_HAVE_LD_OUTPUT_DEF)
  unset(CMAKE_REQUIRED_LINK_OPTIONS)
  if(SODIUM_HAVE_LD_OUTPUT_DEF)
    set(SODIUM_DEF_FILE "${CMAKE_CURRENT_BINARY_DIR}/libsodium-${DLL_VERSION}.def")
    target_link_options(sodium PRIVATE "-Wl,--output-def,${SODIUM_DEF_FILE}")
  endif()
  sodium_configure_library(sodium)
  if(SODIUM_FLAG_fPIC)
    # CFLAGS carry "-fPIC -fPIE" and, exactly as the previous build system's
    # PIC compile did, a final -fPIC makes PIC the effective model for the
    # shared objects (-fPIE-effective objects would emit local-exec TLS
    # relocations that cannot be linked into a shared object).  The SHELL:
    # form keeps the option from being de-duplicated against the identical
    # flag in SODIUM_C_FLAGS.
    target_compile_options(sodium PRIVATE "$<$<COMPILE_LANGUAGE:C>:SHELL:-fPIC>")
  endif()
  list(APPEND SODIUM_EXPORT_TARGETS sodium)
endif()

if(SODIUM_BUILD_STATIC)
  add_library(sodium_static STATIC ${SODIUM_ALL_SOURCES})
  set_target_properties(sodium_static PROPERTIES OUTPUT_NAME sodium)
  if(NOT SODIUM_BUILD_SHARED)
    # With a single library kind, libsodium::sodium is that one.
    set_target_properties(sodium_static PROPERTIES EXPORT_NAME sodium)
    add_library(libsodium::sodium ALIAS sodium_static)
  else()
    add_library(libsodium::sodium_static ALIAS sodium_static)
  endif()
  sodium_configure_library(sodium_static)
  # With no per-target override, the -fPIE that comes last in the probed
  # CFLAGS is the effective model here, as it was for the non-PIC objects
  # that landed in libsodium.a.
  # Consumers of the static archive need the thread library at link time.
  if(SODIUM_HAVE_THREADS)
    target_link_libraries(sodium_static PUBLIC Threads::Threads)
  endif()
  list(APPEND SODIUM_EXPORT_TARGETS sodium_static)
endif()

# The library the in-tree tests link against (the shared one when both exist,
# matching the Autotools build linking tests against libsodium.la).
if(SODIUM_BUILD_SHARED)
  set(SODIUM_TEST_LIBRARY sodium)
else()
  set(SODIUM_TEST_LIBRARY sodium_static)
endif()
set(SODIUM_TEST_LIBRARY "${SODIUM_TEST_LIBRARY}" PARENT_SCOPE)

# ---------------------------------------------------------------------------
# Public headers (include/Makefile.am's SODIUM_EXPORT + generated version.h)
# ---------------------------------------------------------------------------
set(SODIUM_PUBLIC_HEADERS
  sodium/core.h
  sodium/crypto_aead_aes256gcm.h
  sodium/crypto_aead_aegis128l.h
  sodium/crypto_aead_aegis256.h
  sodium/crypto_aead_chacha20poly1305.h
  sodium/crypto_aead_xchacha20poly1305.h
  sodium/crypto_auth.h
  sodium/crypto_auth_hmacsha256.h
  sodium/crypto_auth_hmacsha512.h
  sodium/crypto_auth_hmacsha512256.h
  sodium/crypto_box.h
  sodium/crypto_box_curve25519xchacha20poly1305.h
  sodium/crypto_box_curve25519xsalsa20poly1305.h
  sodium/crypto_core_ed25519.h
  sodium/crypto_core_ristretto255.h
  sodium/crypto_core_hchacha20.h
  sodium/crypto_core_hsalsa20.h
  sodium/crypto_core_salsa20.h
  sodium/crypto_core_salsa2012.h
  sodium/crypto_core_salsa208.h
  sodium/crypto_generichash.h
  sodium/crypto_generichash_blake2b.h
  sodium/crypto_hash.h
  sodium/crypto_hash_sha256.h
  sodium/crypto_hash_sha512.h
  sodium/crypto_kdf.h
  sodium/crypto_kdf_hkdf_sha256.h
  sodium/crypto_kdf_hkdf_sha512.h
  sodium/crypto_kdf_blake2b.h
  sodium/crypto_kx.h
  sodium/crypto_onetimeauth.h
  sodium/crypto_onetimeauth_poly1305.h
  sodium/crypto_pwhash.h
  sodium/crypto_pwhash_argon2i.h
  sodium/crypto_pwhash_argon2id.h
  sodium/crypto_pwhash_scryptsalsa208sha256.h
  sodium/crypto_scalarmult.h
  sodium/crypto_scalarmult_curve25519.h
  sodium/crypto_scalarmult_ed25519.h
  sodium/crypto_scalarmult_ristretto255.h
  sodium/crypto_secretbox.h
  sodium/crypto_secretbox_xchacha20poly1305.h
  sodium/crypto_secretbox_xsalsa20poly1305.h
  sodium/crypto_secretstream_xchacha20poly1305.h
  sodium/crypto_shorthash.h
  sodium/crypto_shorthash_siphash24.h
  sodium/crypto_sign.h
  sodium/crypto_sign_ed25519.h
  sodium/crypto_sign_edwards25519sha512batch.h
  sodium/crypto_stream.h
  sodium/crypto_stream_chacha20.h
  sodium/crypto_stream_salsa20.h
  sodium/crypto_stream_salsa2012.h
  sodium/crypto_stream_salsa208.h
  sodium/crypto_stream_xchacha20.h
  sodium/crypto_stream_xsalsa20.h
  sodium/crypto_verify_16.h
  sodium/crypto_verify_32.h
  sodium/crypto_verify_64.h
  sodium/export.h
  sodium/randombytes.h
  sodium/randombytes_internal_random.h
  sodium/randombytes_sysrandom.h
  sodium/runtime.h
  sodium/utils.h)

# ---------------------------------------------------------------------------
# Install rules
# ---------------------------------------------------------------------------
install(TARGETS ${SODIUM_EXPORT_TARGETS}
        EXPORT libsodium-targets
        LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}"
          PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE
                      GROUP_READ GROUP_EXECUTE
                      WORLD_READ WORLD_EXECUTE
          NAMELINK_SKIP
        ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}"
        RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}")

if(SODIUM_BUILD_SHARED AND SODIUM_DEF_FILE)
  install(FILES "${SODIUM_DEF_FILE}" DESTINATION "${CMAKE_INSTALL_BINDIR}")
endif()

if(SODIUM_BUILD_SHARED AND SODIUM_SONAME_VERSIONS AND NOT WIN32 AND NOT CYGWIN)
  # CMake's namelink would be libsodium.so -> libsodium.so.26, but the
  # Autotools install points both symlinks straight at the real object.
  # Recreate it accordingly (DESTDIR- and --prefix-aware).
  install(CODE "
    set(_link \"\$ENV{DESTDIR}\${CMAKE_INSTALL_PREFIX}/${CMAKE_INSTALL_LIBDIR}/libsodium.so\")
    file(REMOVE \"\${_link}\")
    file(CREATE_LINK \"libsodium.so.${SODIUM_SO_VERSION}\" \"\${_link}\" SYMBOLIC)
  ")
endif()

install(EXPORT libsodium-targets
        NAMESPACE libsodium::
        FILE libsodium-targets.cmake
        DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/libsodium")

install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/include/sodium.h"
        DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}")

foreach(_header IN LISTS SODIUM_PUBLIC_HEADERS)
  get_filename_component(_dir "${_header}" DIRECTORY)
  install(FILES "${CMAKE_CURRENT_SOURCE_DIR}/include/${_header}"
          DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}/${_dir}")
endforeach()
install(FILES "${SODIUM_GENERATED_INCLUDE_DIR}/sodium/version.h"
        DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}/sodium")
