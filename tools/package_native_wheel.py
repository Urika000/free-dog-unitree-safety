"""Add an official Go1 CPython 3.10 extension to a staging SDK wheel."""

import argparse
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory

from wheel.cli.pack import pack
from wheel.cli.unpack import unpack


ARCHITECTURES = {62: "x86_64", 183: "aarch64"}


def architecture(binding):
    with binding.open("rb") as stream:
        header = stream.read(20)
    if len(header) != 20 or header[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("expected a 64-bit little-endian ELF binding")
    kind, machine = struct.unpack_from("<HH", header, 16)
    arch = ARCHITECTURES.get(machine)
    if kind != 3 or arch is None or binding.name != f"robot_interface.cpython-310-{arch}-linux-gnu.so":
        raise ValueError("ELF and filename must match a supported CPython 3.10 binding")
    return arch


def package(wheel, binding, output):
    if not wheel.name.endswith("-py3-none-any.whl"):
        raise ValueError("expected the SDK's staging wheel")
    arch = architecture(binding)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temporary:
        unpack(str(wheel), temporary)
        root, = Path(temporary).iterdir()
        dist_info, = root.glob("*.dist-info")
        for name in ("Unitree", "pybind11", "Boost", "msgpack"):
            if not any(dist_info.rglob(f"LICENSE.{name}")):
                raise ValueError(f"missing release notice for {name}")
        metadata = dist_info / "WHEEL"
        lines = [line for line in metadata.read_text().splitlines()
                 if line and not line.startswith(("Root-Is-Purelib:", "Tag:"))]
        lines.extend(["Root-Is-Purelib: false", f"Tag: cp310-cp310-linux_{arch}", ""])
        metadata.write_text("\n".join(lines))
        shutil.copyfile(binding, root / binding.name)
        pack(str(root), str(output), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging_wheel", type=Path)
    parser.add_argument("binding", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.staging_wheel, args.binding, args.output)


if __name__ == "__main__":
    main()
