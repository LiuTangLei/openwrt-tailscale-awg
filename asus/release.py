#!/usr/bin/env python3
"""Build both ASUS payloads and pin one immutable router release.

Run this once after the qualified core tag is public. It builds the ARM64 and
ARMv7 binaries from the pinned clean commit, computes both manifests, rewrites
the manager and bootstrap pins in one pass, and writes the release asset set.
--refresh-pins commits the pins to the working tree; without it the committed
pins must already match exactly, which is what CI verifies.
"""
import argparse
import hashlib
from pathlib import Path
import re
import shutil

from build import (CORE, CORE_TAG, QUIC, ROOT, VERSION, build_payload,
                   copy_common, digest, manifest_content_sha, manifest_for,
                   pin_installer, pin_manager, require_core, verify_binary,
                   write_manifest)

ARCHES = ("arm64", "armv7")
RELEASE_RE = re.compile(re.escape(f"v{VERSION}") + r"(-r[1-9][0-9]*)?$")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True,
                        help="clean checkout of the qualified core commit")
    parser.add_argument("--release", required=True,
                        help="router package release tag, for example v1.106.4-r3")
    parser.add_argument("--output", type=Path, default=ROOT / "out")
    parser.add_argument("--go", default="go")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--refresh-pins", action="store_true",
                        help="rewrite asus/tailscale-asus and asus/install.sh after review")
    args = parser.parse_args()
    require_core()
    if RELEASE_RE.fullmatch(args.release) is None:
        parser.error(f"use v{VERSION} or a package rebuild tag such as v{VERSION}-r1")
    if args.jobs < 1:
        parser.error("--jobs must be positive")

    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output.resolve()
    manager_source = ROOT / "tailscale-asus"
    installer_source = ROOT / "install.sh"
    original_manager = manager_source.read_text()
    original_installer = installer_source.read_text()

    binaries, binary_sizes, archives, manifests, content_shas = {}, {}, {}, {}, {}
    for arch in ARCHES:
        binary, archive = build_payload(args.source, None, args.release, arch,
                                        args.go, args.jobs, output)
        info = verify_binary(binary, arch, args.go)
        (output / f"build-info-{arch}.txt").write_text(info + "\n")
        binaries[arch], binary_sizes[arch], archives[arch] = binary, binary.stat().st_size, archive
        manifests[arch] = manifest_for(archive, binary, args.release, arch)
        content_shas[arch] = manifest_content_sha(manifests[arch])

    manager_text = pin_manager(original_manager, content_shas)
    manager_sha = hashlib.sha256(manager_text.encode()).hexdigest()
    manifest_shas = {}
    for arch in ARCHES:
        manifests[arch]["manager_sha256"] = manager_sha
        manifest_shas[arch] = digest(write_manifest(archives[arch], manifests[arch]))
    installer_text = pin_installer(original_installer, args.release, manager_sha,
                                   manifest_shas)

    if args.refresh_pins:
        manager_source.write_text(manager_text)
        installer_source.write_text(installer_text)
    else:
        if manager_text != original_manager:
            raise SystemExit("manager pins differ; review and rerun with --refresh-pins")
        if installer_text != original_installer:
            raise SystemExit("bootstrap pins differ; review and rerun with --refresh-pins")

    shutil.copy2(manager_source, output / "tailscale-asus")
    shutil.copy2(installer_source, output / "install-asus.sh")
    copy_common(output)
    for binary in binaries.values():
        binary.unlink()

    sums = []
    for path in sorted(output.iterdir()):
        if not path.is_file() or path.name in ("ASUS-SHA256SUMS",) or \
                path.name.startswith("build-info-"):
            continue
        sums.append(digest(path) + "  " + path.name + "\n")
    (output / "ASUS-SHA256SUMS").write_text("".join(sums))

    print(f"Release: {args.release}")
    print(f"Core: {CORE_TAG} ({CORE})")
    for arch in ARCHES:
        print(f"{arch}: gzip={archives[arch].stat().st_size} bytes "
              f"binary={binary_sizes[arch]} bytes "
              f"manifest={manifest_shas[arch]}")
    print(f"Manager sha256: {manager_sha}")
    print("Install locally with: /bin/sh asus/out/install-asus.sh --no-menu")


if __name__ == "__main__":
    main()
