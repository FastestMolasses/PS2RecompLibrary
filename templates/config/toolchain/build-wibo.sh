#!/bin/sh
# Build the 32-bit wibo binary (tools/bin/wibo32) that runs a Metrowerks CodeWarrior
# compiler under qemu-i386.
#
# Origin: <decomp>/docker/build-wibo.sh @ 61be81f3
# Status: template (placeholders: IMAGE, RUNTIME, WIBO_VERSION below)
# Adapt:  the three variables. Run once from the project's toolchain folder.
#
# Why a separate 32-bit build: the compiler is a 32-bit Windows PE. The prebuilt wibo
# releases are 64-bit ELFs that run 32-bit PEs via a CPU mode switch which Rosetta
# and qemu-x86_64 user mode cannot emulate. A genuine 32-bit wibo runs cleanly under
# qemu-i386, so we cross-compile one from source (wibo is MIT-licensed; it is fetched
# here, not shipped).
#
# Requires the base toolchain image to exist. The build dependencies are installed
# into a throwaway container; the runtime image stays lean.
# Output: tools/bin/wibo32 (keep tools/bin/ git-ignored).
set -e
IMAGE="${IMAGE:-<<IMAGE_BASE>>}"
RUNTIME="${RUNTIME:-container}"          # or docker
WIBO_VERSION="${WIBO_VERSION:-1.1.0}"    # the version the Extermination project pinned
cd "$(dirname "$0")/.."

"$RUNTIME" run --rm -e WIBO_VERSION="$WIBO_VERSION" -v "$PWD:/work" -w /work "$IMAGE" sh -c '
set -e
apt-get update -qq
apt-get install -y --no-install-recommends \
  cmake ninja-build git ca-certificates \
  gcc-i686-linux-gnu g++-i686-linux-gnu \
  libclang-dev clang llvm \
  python3-pip python3-venv >/dev/null 2>&1
cat > /tmp/i686-cross.cmake <<TC
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR i686)
set(CMAKE_C_COMPILER i686-linux-gnu-gcc)
set(CMAKE_CXX_COMPILER i686-linux-gnu-g++)
set(CMAKE_ASM_COMPILER i686-linux-gnu-gcc)
TC
git clone --depth 1 --branch "$WIBO_VERSION" https://github.com/decompals/wibo.git /tmp/wibo
cmake -S /tmp/wibo -B /tmp/wibo/build -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE=/tmp/i686-cross.cmake \
  -DCMAKE_BUILD_TYPE=Release -DWIBO_VERSION="$WIBO_VERSION" \
  -DWIBO_ENABLE_FIXTURE_TESTS=OFF -DWIBO_ENABLE_LIBURING=OFF \
  -DWIBO_ENABLE_LTO=OFF -DMI_OPT_ARCH=OFF \
  -DCMAKE_EXE_LINKER_FLAGS=-static
cmake --build /tmp/wibo/build
mkdir -p tools/bin
cp /tmp/wibo/build/wibo tools/bin/wibo32
'
echo "built tools/bin/wibo32"
