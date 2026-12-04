#!/usr/bin/env bash
# Ubuntu 22.04. Install only into the requested Python 3.10 venv.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
venv=$(realpath -m "${1:-$root/.venv}")
if [[ ! -f "$venv/pyvenv.cfg" ]]; then
    python3.10 -m venv "$venv"
fi
"$venv/bin/python3" -c 'import sys; assert sys.prefix != sys.base_prefix and sys.version_info[:2] == (3, 10)'
export PATH="$venv/bin:$PATH"

sdk_commit=4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
git init -q "$scratch/unitree"
git -C "$scratch/unitree" fetch -q --depth=1 \
    https://github.com/unitreerobotics/unitree_legged_sdk.git "$sdk_commit"
git -C "$scratch/unitree" checkout -q --detach FETCH_HEAD

python3 -m pip --require-virtualenv install \
    'setuptools==75.8.2' 'wheel==0.45.1' 'packaging==24.2' 'pybind11==2.13.6'
python3 -m pip --require-virtualenv install --no-build-isolation "$root"
site=$(python3 -c 'import sysconfig; print(sysconfig.get_path("platlib"))')
"$root/tools/build_robot_interface.sh" "$scratch/unitree" "$site"
mkdir -p "$venv/share/free-dog-unitree-safety"
cp "$scratch/unitree/LICENSE" "$venv/share/free-dog-unitree-safety/LICENSE.Unitree"
python3 -m pip check
python3 -c 'import robot_interface; from ucl.go1 import Go1Client'
printf 'Activate with: source %q\n' "$venv/bin/activate"
