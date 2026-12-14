# test/default/CMakeLists.txt
#
# The test suite, one CTest test per program.  Mirrors
# test/default/Makefile.am: 80 programs by default, the 9 guarded behind
# "if !MINIMAL" drop out of a minimal build (they are neither registered
# nor built).

set(SODIUM_TESTS
  aead_aegis128l
  aead_aegis256
  aead_aes256gcm
  aead_aes256gcm2
  aead_chacha20poly1305
  aead_chacha20poly13052
  aead_xchacha20poly1305
  auth
  auth2
  auth3
  auth5
  auth6
  auth7
  box
  box2
  box7
  box8
  box_easy
  box_easy2
  box_seal
  box_seed
  chacha20
  codecs
  core1
  core2
  core3
  core4
  core5
  core6
  ed25519_convert
  generichash
  generichash2
  generichash3
  hash
  hash3
  kdf
  keygen
  kx
  metamorphic
  misuse
  onetimeauth
  onetimeauth2
  onetimeauth7
  pwhash_argon2i
  pwhash_argon2id
  randombytes
  scalarmult
  scalarmult2
  scalarmult5
  scalarmult6
  scalarmult7
  scalarmult8
  secretbox
  secretbox2
  secretbox7
  secretbox8
  secretbox_easy
  secretbox_easy2
  secretstream_xchacha20poly1305
  shorthash
  sign
  sodium_core
  sodium_utils
  sodium_utils2
  sodium_utils3
  sodium_version
  stream
  stream2
  stream3
  stream4
  verify1)

if(NOT SODIUM_MINIMAL)
  list(APPEND SODIUM_TESTS
    core_ed25519
    core_ristretto255
    kdf_hkdf
    pwhash_scrypt
    pwhash_scrypt_ll
    scalarmult_ed25519
    scalarmult_ristretto255
    siphashx24
    xchacha20)
endif()

foreach(_test IN LISTS SODIUM_TESTS)
  add_executable(${_test} "${_test}.c")
  target_link_libraries(${_test} PRIVATE ${SODIUM_TEST_LIBRARY})
  target_compile_definitions(${_test} PRIVATE
    ${SODIUM_DEFINES}
    "TEST_SRCDIR=\"${CMAKE_CURRENT_SOURCE_DIR}\"")
  if(SODIUM_C_FLAGS)
    target_compile_options(${_test} PRIVATE "$<$<COMPILE_LANGUAGE:C>:${SODIUM_C_FLAGS}>")
  endif()
  target_include_directories(${_test} PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
    "${PROJECT_SOURCE_DIR}/src/libsodium/include"
    "${PROJECT_SOURCE_DIR}/src/libsodium/include/sodium"
    "${SODIUM_GENERATED_INCLUDE_DIR}"
    "${SODIUM_GENERATED_INCLUDE_DIR}/sodium"
    "${PROJECT_SOURCE_DIR}/test/quirks")
  if(SODIUM_LINK_FLAGS)
    target_link_options(${_test} PRIVATE ${SODIUM_LINK_FLAGS})
  endif()
  # Each program writes <name>.res in its working directory before comparing
  # it against $TEST_SRCDIR/<name>.exp; give every test its own directory so
  # that ctest -j can never make them collide.
  set(_workdir "${CMAKE_CURRENT_BINARY_DIR}/ctest-work/${_test}")
  file(MAKE_DIRECTORY "${_workdir}")
  add_test(NAME ${_test}
           COMMAND ${_test}
           WORKING_DIRECTORY "${_workdir}")
endforeach()
