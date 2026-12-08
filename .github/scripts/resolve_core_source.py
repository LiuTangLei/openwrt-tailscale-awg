#!/usr/bin/env python3
"""Resolve a public qualified core tag into the router package pins.

The core tag is intentionally not assumed to exist. Run this only after the
qualified tag (for example v1.106.4-r2) is public. It reads the tag's peeled
commit, downloads the exact codeload archive, hashes it, reads the transport
versions from that archive's go.mod, and optionally rewrites the package
Makefile, MikroTik source pin and version record. No release or push is made.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import urllib.request


TAG_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-r([1-9]\d*))?$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
MODULES = ("PKG_WIREGUARD_VERSION", "PKG_QUIC_VERSION", "PKG_UTLS_VERSION")


def tag_identity(tag):
    match = TAG_RE.fullmatch(tag)
    if match is None:
        raise ValueError("Expected a qualified core tag vX.Y.Z or vX.Y.Z-rN: " + tag)
    major, minor, patch, revision = match.groups()
    version = f"{int(major)}.{int(minor)}.{int(patch)}"
    return version, int(revision or 0)


def field(text, name, separator=":="):
    values = re.findall(r"^" + re.escape(name) + re.escape(separator) + r"(\S+)\s*$",
                        text, re.MULTILINE)
    if len(values) != 1:
        raise ValueError("Expected one " + name)
    return values[0]


def replace_field(text, name, value, separator=":="):
    # Match only the field line; \s* at end-of-line would also consume the
    # following blank line and slowly flatten the Makefile.
    pattern = r"(?m)^" + re.escape(name) + re.escape(separator) + r"[^\r\n]*$"
    replacement = name + separator + value
    updated, count = re.subn(pattern, replacement, text)
    if count != 1:
        raise ValueError("Expected one " + name)
    return updated


def parse_ls_remote(output, tag):
    direct = peeled = None
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2:
            raise ValueError("Unexpected git ls-remote output: " + line)
        oid, ref = parts
        if ref == "refs/tags/" + tag:
            direct = oid
        elif ref == "refs/tags/" + tag + "^{}":
            peeled = oid
        else:
            raise ValueError("Unexpected tag ref: " + ref)
    commit = peeled or direct
    if COMMIT_RE.fullmatch(commit or "") is None or commit == "0" * 40:
        raise ValueError("Tag does not resolve to a full commit: " + tag)
    return commit


def resolve_tag(repo, tag):
    output = subprocess.check_output(
        ["git", "ls-remote", "--tags", "https://github.com/" + repo + ".git",
         "refs/tags/" + tag, "refs/tags/" + tag + "^{}"], text=True)
    return parse_ls_remote(output, tag)


def fetch_tarball(repo, tag):
    url = "https://codeload.github.com/" + repo + "/tar.gz/" + tag + "?"
    request = urllib.request.Request(url, headers={"User-Agent": "tailscale-awg-release"})
    with urllib.request.urlopen(request, timeout=180) as response:
        data = response.read()
    if not data:
        raise ValueError("Empty core archive")
    return data


def parse_go_mod(text):
    patterns = {
        "PKG_WIREGUARD_VERSION":
            r"(?m)^\s*github\.com/LiuTangLei/wireguard-go\s+(v\S+)\s*$",
        "PKG_QUIC_VERSION":
            r"(?m)^\s*replace\s+github\.com/quic-go/quic-go\s+=>\s+"
            r"github\.com/LiuTangLei/quic-go\s+(v\S+)\s*$",
        "PKG_UTLS_VERSION":
            r"(?m)^\s*replace\s+github\.com/refraction-networking/utls\s+=>\s+"
            r"github\.com/LiuTangLei/utls\s+(v\S+)\s*$",
    }
    versions = {}
    for name, pattern in patterns.items():
        found = re.findall(pattern, text)
        if len(found) != 1:
            raise ValueError("Expected one " + name + " in go.mod")
        versions[name] = found[0]
    return versions


def go_mod_from_tarball(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = member.name.split("/")
            if member.isfile() and len(parts) == 2 and parts[1] == "go.mod" and ".." not in parts:
                source = archive.extractfile(member)
                if source is None:
                    break
                return source.read().decode("utf-8")
    raise ValueError("Core archive does not contain a top-level go.mod")


def update_makefile(text, tag, commit, digest, versions):
    version, _ = tag_identity(tag)
    if field(text, "PKG_VERSION") != version:
        raise ValueError("PKG_VERSION does not match the core tag base version")
    changes = {
        "PKG_SOURCE_VERSION": tag,
        "PKG_COMMIT": commit,
        "PKG_HASH": digest,
    }
    changes.update(versions)
    for name, value in changes.items():
        text = replace_field(text, name, value)
    return text


def update_mikrotik(text, tag, commit):
    text = replace_field(text, "VERSION", '"' + tag[1:] + '"', separator=" = ")
    text = replace_field(text, "REV", '"' + commit + '"', separator=" = ")
    return text


def update_version_file(text, tag, commit):
    text = re.sub(r"(?m)^UPSTREAM_COMMIT:.*$", "UPSTREAM_COMMIT: " + commit, text)
    text = re.sub(r"(?m)^VERSION:.*$", "VERSION: " + tag, text)
    if "UPSTREAM_COMMIT: " + commit not in text or "VERSION: " + tag not in text:
        raise ValueError("version file is missing its fields")
    return text


def inspect(makefile, tag, commit, digest, versions):
    version, _ = tag_identity(tag)
    problems = []
    expected = {
        "PKG_VERSION": version,
        "PKG_SOURCE_VERSION": tag,
        "PKG_COMMIT": commit,
        "PKG_HASH": digest,
    }
    expected.update(versions)
    for name, value in expected.items():
        actual = field(makefile, name)
        if actual != value:
            problems.append(f"{name}: {actual} != {value}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="LiuTangLei/tailscale")
    parser.add_argument("--tag", help="Qualified core tag; defaults to PKG_SOURCE_VERSION")
    parser.add_argument("--makefile", type=Path, default=Path("package/tailscale/Makefile"))
    parser.add_argument("--mikrotik", type=Path, default=Path("mikrotik/build.py"))
    parser.add_argument("--version-file", type=Path, default=Path("version"))
    parser.add_argument("--commit", help="Offline override; otherwise resolved from the public tag")
    parser.add_argument("--tarball", type=Path, help="Offline core archive; otherwise downloaded")
    parser.add_argument("--write", action="store_true", help="Rewrite the pins after all checks pass")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    makefile_text = args.makefile.read_text()
    tag = args.tag or field(makefile_text, "PKG_SOURCE_VERSION")
    version, revision = tag_identity(tag)
    if field(makefile_text, "PKG_VERSION") != version:
        raise SystemExit("PKG_VERSION does not match the core tag base version")

    commit = args.commit or resolve_tag(args.repo, tag)
    tarball = args.tarball.read_bytes() if args.tarball else fetch_tarball(args.repo, tag)
    digest = hashlib.sha256(tarball).hexdigest()
    modules = parse_go_mod(go_mod_from_tarball(tarball))

    problems = inspect(makefile_text, tag, commit, digest, modules)
    if not args.write and problems:
        raise SystemExit("Pins do not match the public tag:\n  " + "\n  ".join(problems))

    if args.write:
        args.makefile.write_text(update_makefile(makefile_text, tag, commit, digest, modules))
        args.mikrotik.write_text(update_mikrotik(args.mikrotik.read_text(), tag, commit))
        args.version_file.write_text(update_version_file(args.version_file.read_text(), tag, commit))

    result = {
        "tag": tag,
        "version": version,
        "revision": revision,
        "commit": commit,
        "sha256": digest,
        "modules": modules,
        "written": bool(args.write),
        "problems": problems,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Core tag: {tag} (base {version}, revision {revision})")
        print(f"Commit: {commit}")
        print(f"Tarball sha256: {digest}")
        for name in MODULES:
            print(f"{name}: {modules[name]}")
        if args.write:
            print("Updated package Makefile, MikroTik source pin and version record.")
        elif problems:
            print("Pins need updating (rerun with --write after review).")


if __name__ == "__main__":
    main()
