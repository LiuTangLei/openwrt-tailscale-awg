#!/usr/bin/env python3
"""Package ASUS payloads from qualified source or a published core archive."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess

TAGS = "ts_include_cli,ts_omit_clientupdate,ts_omit_flashappliance"
ROOT = Path(__file__).resolve().parent


def qualified_field(name):
    text = (ROOT.parent / "package/tailscale/Makefile").read_text()
    values = re.findall(r"^" + name + r":=(\S+)\s*$", text, re.MULTILINE)
    if len(values) != 1:
        raise ValueError("Expected one qualified " + name)
    return values[0]


CORE = qualified_field("PKG_COMMIT")
VERSION = qualified_field("PKG_VERSION")
CORE_TAG = qualified_field("PKG_SOURCE_VERSION")
WIREGUARD = qualified_field("PKG_WIREGUARD_VERSION")
QUIC = qualified_field("PKG_QUIC_VERSION")
UTLS = qualified_field("PKG_UTLS_VERSION")


def run(args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_core():
    if re.fullmatch(r"[0-9a-f]{40}", CORE) is None or CORE == "0" * 40:
        raise SystemExit("Resolve the public core commit with "
                         ".github/scripts/resolve_core_source.py first")


def replace_line(text, name, value):
    pattern = r"(?m)^" + re.escape(name) + r"=.*$"
    updated, count = re.subn(pattern, name + "=" + value, text)
    if count != 1:
        raise ValueError("Expected one " + name)
    return updated


def pin_manager(text, content_shas):
    """Pin the release manifest digests plus the expected core identity."""
    require_core()
    text = replace_line(text, "CORE_EXPECTED", CORE)
    text = replace_line(text, "CORE_TAG_EXPECTED", CORE_TAG)
    text = replace_line(text, "QUIC_EXPECTED", QUIC)
    for arch in ("arm64", "armv7"):
        text = replace_line(text, "MANIFEST_" + arch.upper() + "_CONTENT_SHA256",
                            content_shas[arch])
    return text


def pin_installer(text, release, manager_sha, manifest_shas):
    text = replace_line(text, "RELEASE", release)
    text = replace_line(text, "MANAGER_SHA256", manager_sha)
    for arch in ("arm64", "armv7"):
        text = replace_line(text, "MANIFEST_" + arch.upper() + "_SHA256",
                            manifest_shas[arch])
    return text


def build_payload(source, payload, release, arch, go, jobs, output):
    binary = output / ("tailscaled-" + arch)
    archive = output / ("tailscale-asus-" + release + "-" + arch + ".gz")
    if payload:
        shutil.copyfile(payload, archive)
        with gzip.open(archive, "rb") as src, binary.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        return binary, archive
    source = source.resolve()
    if run(["git", "rev-parse", "HEAD"], cwd=source) != CORE:
        raise SystemExit(f"source must be the qualified {CORE_TAG} commit")
    if run(["git", "status", "--porcelain"], cwd=source):
        raise SystemExit("source must be clean")
    env = dict(os.environ, CGO_ENABLED="0", GOOS="linux",
               GOARCH="arm64" if arch == "arm64" else "arm", GOARM="7",
               GOARM64="v8.0", GOTOOLCHAIN="local", GOFLAGS="", GOWORK="off",
               GOMAXPROCS=str(jobs))
    ldflags = (f"-s -w -buildid= -X tailscale.com/version.longStamp={VERSION} "
               f"-X tailscale.com/version.shortStamp={VERSION} "
               f"-X tailscale.com/version.gitCommitStamp={CORE}")
    # Go's automatic module version depends on locally visible Git history.
    # Match the pinned MikroTik build: verify HEAD above and embed CORE explicitly.
    subprocess.run([go, "build", f"-p={jobs}", "-mod=readonly", "-trimpath", "-buildvcs=false",
                    "-tags", TAGS, "-ldflags", ldflags, "-o", str(binary),
                    "./cmd/tailscaled"], cwd=source, env=env, check=True)
    with binary.open("rb") as src, archive.open("wb") as dst:
        with gzip.GzipFile(filename="", mode="wb", fileobj=dst,
                           compresslevel=9, mtime=0) as gz:
            shutil.copyfileobj(src, gz)
    return binary, archive


def verify_binary(binary, arch, go):
    info = run([go, "version", "-m", str(binary)])
    for marker in ("CGO_ENABLED=0", "go1.27.4"):
        if marker not in info:
            raise SystemExit(f"missing build identity: {marker}")
    for setting in ("GOOS=linux", "GOARCH=" + ("arm64" if arch == "arm64" else "arm")):
        if re.search(r"(?m)^\s*build\s+" + re.escape(setting) + r"\s*$", info) is None:
            raise SystemExit(f"unexpected target platform: {setting}")
    for module, version in (("wireguard-go", WIREGUARD), ("quic-go", QUIC),
                            ("utls", UTLS)):
        if re.search(r"(?m)^\s*(?:dep|=>)\s+github\.com/LiuTangLei/" +
                     re.escape(module) + r"\s+" + re.escape(version) + r"\s",
                     info) is None:
            raise SystemExit(f"unexpected module identity: {module} {version}")
    if CORE.encode() not in binary.read_bytes():
        raise SystemExit("embedded commit mismatch")
    return info


def manifest_for(archive, binary, release, arch):
    return dict(format=1, release=release, version=VERSION, arch=arch,
                core=CORE, core_tag=CORE_TAG, quic=QUIC, go="go1.27.4",
                build_tags=TAGS, sha256=digest(archive),
                binary_sha256=digest(binary),
                binary_bytes=binary.stat().st_size, manager_sha256="")


def manifest_content_sha(manifest):
    content = "".join(f"{key}={value}\n" for key, value in manifest.items())
    return hashlib.sha256(content.encode()).hexdigest()


def write_manifest(archive, manifest):
    path = archive.with_suffix(".gz.manifest")
    path.write_text("".join(f"{key}={value}\n" for key, value in manifest.items()))
    return path


def copy_common(output):
    shutil.copy2(ROOT.parent / "LICENSE", output / "ASUS-LICENSE")
    shutil.copy2(ROOT.parent / "LICENSE.tailscale", output / "ASUS-LICENSE.tailscale")
    shutil.copy2(ROOT.parent / "NOTICE", output / "ASUS-NOTICE")
    shutil.copy2(ROOT / "README.md", output / "ASUS-README.md")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source_group = p.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--source", type=Path)
    source_group.add_argument("--payload", type=Path, help="reuse the published core gzip for a package revision")
    p.add_argument("--release", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--arch", choices=("arm64", "armv7"), default="arm64")
    p.add_argument("--go", default="go")
    p.add_argument("--jobs", type=int, default=2)
    args = p.parse_args()
    require_core()
    if args.jobs < 1:
        p.error("--jobs must be positive")
    if not re.fullmatch(re.escape(f"v{VERSION}") + r"(-r[1-9][0-9]*)?", args.release):
        p.error(f"use v{VERSION} or a package rebuild tag such as v{VERSION}-r1")
    if args.payload and args.release == f"v{VERSION}":
        p.error("--payload is for package revisions")
    if f"\nRELEASE={args.release}\n" not in (ROOT / "install.sh").read_text():
        p.error("bootstrap installer must pin the requested release")
    if f"\nMANAGER_SHA256={digest(ROOT / 'tailscale-asus')}\n" not in (ROOT / "install.sh").read_text():
        p.error("bootstrap checksum must match the reviewed manager")
    if "go1.27.4 " not in run([args.go, "version"]) + " ":
        p.error("use the qualified Go 1.27.4 toolchain")
    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output.resolve()
    binary, archive = build_payload(args.source, args.payload, args.release,
                                    args.arch, args.go, args.jobs, output)
    info = verify_binary(binary, args.arch, args.go)
    (output / f"build-info-{args.arch}.txt").write_text(info + "\n")
    manifest = manifest_for(archive, binary, args.release, args.arch)
    content_sha = manifest_content_sha(manifest)
    pin = f"MANIFEST_{args.arch.upper()}_CONTENT_SHA256={content_sha}"
    if f"\n{pin}\n" not in (ROOT / "tailscale-asus").read_text():
        raise SystemExit(f"pin the manifest content in tailscale-asus: {pin}")
    manifest["manager_sha256"] = digest(ROOT / "tailscale-asus")
    manifest_path = write_manifest(archive, manifest)
    if f"\nMANIFEST_{args.arch.upper()}_SHA256={digest(manifest_path)}\n" not in (ROOT / "install.sh").read_text():
        raise SystemExit("update the bootstrap's manifest checksum for this architecture")
    shutil.copy2(ROOT / "tailscale-asus", output / "tailscale-asus")
    shutil.copy2(ROOT / "install.sh", output / "install-asus.sh")
    copy_common(output)
    print(f"{args.arch}: binary={binary.stat().st_size} gzip={archive.stat().st_size} bytes")


if __name__ == "__main__":
    main()
