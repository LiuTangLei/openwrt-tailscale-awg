#!/usr/bin/env python3
"""Verify one ASUS release asset set before it is published.

Checks that install-asus.sh, the manager and both payload manifests all belong
to the same immutable release tag and the same qualified core pins. This is an
offline check; it does not contact GitHub or a router.
"""
import argparse
import hashlib
from pathlib import Path
import re


ARCHES = ("arm64", "armv7")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def field(text, name, separator="="):
    values = re.findall(r"(?m)^" + re.escape(name) + re.escape(separator) + r"(\S+)\s*$", text)
    if len(values) != 1:
        raise ValueError("Expected one " + name)
    return values[0]


def content_sha(manifest_text):
    blanked, count = re.subn(r"(?m)^manager_sha256=.*$", "manager_sha256=", manifest_text)
    if count != 1:
        raise ValueError("Expected one manager_sha256")
    return hashlib.sha256(blanked.encode()).hexdigest()


def verify(directory, release, makefile):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError("ASUS asset directory is missing: " + str(directory))
    makefile_text = Path(makefile).read_text()
    installer = (directory / "install-asus.sh").read_text()
    manager = (directory / "tailscale-asus").read_text()
    makefile_fields = {
        "version": field(makefile_text, "PKG_SOURCE_VERSION", ":=").removeprefix("v"),
        "core": field(makefile_text, "PKG_COMMIT", ":="),
        "core_tag": field(makefile_text, "PKG_SOURCE_VERSION", ":="),
        "quic": field(makefile_text, "PKG_QUIC_VERSION", ":="),
    }
    if field(installer, "RELEASE") != release:
        raise ValueError("Bootstrap release tag does not match " + release)
    manager_sha = sha(directory / "tailscale-asus")
    if field(installer, "MANAGER_SHA256") != manager_sha:
        raise ValueError("Bootstrap manager digest does not match the manager asset")
    if field(manager, "CORE_EXPECTED") != makefile_fields["core"]:
        raise ValueError("Manager core pin does not match the Makefile")
    if field(manager, "CORE_TAG_EXPECTED") != makefile_fields["core_tag"]:
        raise ValueError("Manager core tag does not match the Makefile")
    if field(manager, "QUIC_EXPECTED") != makefile_fields["quic"]:
        raise ValueError("Manager QUIC pin does not match the Makefile")

    for key, value in makefile_fields.items():
        if not value or value == "PENDING":
            raise ValueError("Unresolved Makefile pin: " + key)

    for arch in ARCHES:
        archive = directory / f"tailscale-asus-{release}-{arch}.gz"
        manifest_path = directory / (archive.name + ".manifest")
        manifest = manifest_path.read_text()
        if field(installer, "MANIFEST_" + arch.upper() + "_SHA256") != sha(manifest_path):
            raise ValueError("Bootstrap manifest digest does not match " + arch)
        if field(manager, "MANIFEST_" + arch.upper() + "_CONTENT_SHA256") != content_sha(manifest):
            raise ValueError("Manager manifest content pin does not match " + arch)
        for name, expected in (
            ("format", "1"),
            ("release", release),
            ("version", makefile_fields["version"]),
            ("arch", arch),
            ("core", makefile_fields["core"]),
            ("core_tag", makefile_fields["core_tag"]),
            ("quic", makefile_fields["quic"]),
            ("go", "go1.27.4"),
            ("sha256", sha(archive)),
            ("manager_sha256", manager_sha),
        ):
            if field(manifest, name) != expected:
                raise ValueError(f"{arch} manifest {name} does not match")
        if len(field(manifest, "binary_sha256")) != 64:
            raise ValueError(f"{arch} manifest binary digest is invalid")
        if int(field(manifest, "binary_bytes")) <= 0:
            raise ValueError(f"{arch} manifest binary size is invalid")
    return manager_sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("release")
    parser.add_argument("--makefile", type=Path, default=Path("package/tailscale/Makefile"))
    args = parser.parse_args()
    try:
        manager_sha = verify(args.directory, args.release, args.makefile)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print(f"Verified {args.release}: bootstrap, manager and both manifests agree "
          f"(manager {manager_sha})")


if __name__ == "__main__":
    main()
