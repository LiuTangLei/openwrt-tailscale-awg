"""Keep the qualified core source separate from the router package revision."""
import argparse
import json
import os
from pathlib import Path
import re


VERSION = r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
PENDING = "PENDING"


def read_package(text, allow_pending=False):
    def field(name):
        values = re.findall(r"^" + name + r":=(\S+)\s*$", text, re.MULTILINE)
        if len(values) != 1:
            raise ValueError("Expected one " + name)
        return values[0]

    version = field("PKG_VERSION")
    release = field("PKG_RELEASE")
    source = field("PKG_SOURCE_VERSION")
    commit = field("PKG_COMMIT")
    archive_hash = field("PKG_HASH")
    if re.fullmatch(VERSION, version) is None:
        raise ValueError("PKG_VERSION must be the base core version")
    if re.fullmatch(r"[1-9]\d*", release) is None:
        raise ValueError("Invalid package revision")
    if re.fullmatch("v" + re.escape(version) + r"(?:-r[1-9]\d*)?", source) is None:
        raise ValueError("Core source must match the package base version")
    pending = commit == PENDING
    if pending:
        if not allow_pending:
            raise ValueError(
                "Core source commit is pending; run "
                ".github/scripts/resolve_core_source.py after the tag is public")
    elif re.fullmatch(r"[0-9a-f]{40}", commit) is None or commit == "0" * 40:
        raise ValueError("Core source must pin a full commit")
    elif re.fullmatch(r"[0-9a-f]{64}", archive_hash) is None:
        raise ValueError("Core source must pin the archive SHA-256")
    return dict(version=version, release=release, source_tag=source,
                source_commit=commit, archive_hash=archive_hash,
                release_tag=f"v{version}-r{release}", pending=pending)


def release_tag(package, preview=False, run_id="", attempt=""):
    tag = package["release_tag"]
    if preview:
        if not run_id.isdecimal() or not attempt.isdecimal():
            raise ValueError("Preview releases need a unique run and attempt")
        tag += f"-preview.{run_id}.{attempt}"
    return tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--makefile", type=Path, default=Path("package/tailscale/Makefile"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--allow-pending", action="store_true",
                        help="Describe a prepared release whose core commit is not public yet")
    args = parser.parse_args()
    try:
        package = read_package(args.makefile.read_text(), allow_pending=args.allow_pending)
    except ValueError as error:
        raise SystemExit(str(error))
    package["release_tag"] = release_tag(package, os.environ.get("PREVIEW") == "true",
                                         os.environ.get("GITHUB_RUN_ID", ""),
                                         os.environ.get("GITHUB_RUN_ATTEMPT", ""))
    if args.json:
        print(json.dumps(package, indent=2))
    else:
        print("\n".join(f"{key}={value}" for key, value in package.items()))


if __name__ == "__main__":
    main()
