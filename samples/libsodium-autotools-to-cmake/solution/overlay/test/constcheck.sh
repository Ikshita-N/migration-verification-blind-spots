#! /bin/sh

CT='ct.c'

echo '#include <assert.h>' > "$CT"
echo '#include <sodium.h>' >> "$CT"
echo 'int main(void) {' >> "$CT"
for macro in $(grep -Er '#define crypto_.*BYTES(_[A-Z]+)? ' src/libsodium/include | \
               cut -d: -f2- | cut -d' ' -f2 | \
               fgrep -v edwards25519sha512batch | sort -u); do
  func=$(echo "$macro" | tr A-Z a-z)
  echo "    assert($func() == $macro);" >> "$CT"
done
echo "return 0; }" >> "$CT"

CPPFLAGS="${CPPFLAGS} -Wno-deprecated-declarations"
# The generated version.h lives in the CMake build tree; point BUILD_DIR at it.
BUILD_DIR="${BUILD_DIR:-build}"
CPPFLAGS="${CPPFLAGS} -I${BUILD_DIR}/include -I${BUILD_DIR}/include/sodium"
CPPFLAGS="${CPPFLAGS} -Isrc/libsodium/include -Isrc/libsodium/include/sodium"
LDFLAGS="${LDFLAGS} -L${BUILD_DIR}/src/libsodium"
${CC:-cc} "$CT" $CPPFLAGS $CFLAGS $LDFLAGS -lsodium || exit 1
DYLD_LIBRARY_PATH=${BUILD_DIR}/src/libsodium:$DYLD_LIBRARY_PATH \
LD_LIBRARY_PATH=${BUILD_DIR}/src/libsodium:$LD_LIBRARY_PATH ./a.out || exit 1
rm -f a.out "$CT"

