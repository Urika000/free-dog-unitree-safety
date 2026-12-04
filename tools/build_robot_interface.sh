#!/usr/bin/env bash
# Build the pinned Unitree binding for the Python interpreter in this environment.
set -euo pipefail

sdk=$(realpath "${1:?usage: build_robot_interface.sh SDK_CHECKOUT OUTPUT_DIRECTORY}")
output=$(realpath -m "${2:?usage: build_robot_interface.sh SDK_CHECKOUT OUTPUT_DIRECTORY}")
case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64) arch=arm64 ;;
    *) echo "Unsupported architecture" >&2; exit 1 ;;
esac
test "$(git -C "$sdk" rev-parse HEAD)" = 4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1
mkdir -p "$output"
suffix=$(python3 -c 'import sysconfig; print(sysconfig.get_config_var("EXT_SUFFIX"))')
read -r -a includes <<< "$(python3 -m pybind11 --includes)"
"${CXX:-c++}" -std=c++14 -O2 -shared -fPIC "${includes[@]}" -I"$sdk/include" \
    "$sdk/python_wrapper/python_interface.cpp" \
    "$sdk/lib/cpp/$arch/libunitree_legged_sdk.a" -pthread -lrt -lm \
    -o "$output/robot_interface$suffix"
