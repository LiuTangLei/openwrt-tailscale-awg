"""Keep the qualified core source separate from the router package revision."""
import argparse
import json
import os
from pathlib import Path
import re


VERSION = r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"


def read_package(text):
    def field(name):
        values = re.findall(r"^" + name + r":=(\S+)\s*$", text, re.MULTILINE)
        if len(values) != 1:
            raise ValueError("Expected one " + name)
        return values[0]

    version = field("PKG_VERSION")
    release = field("PKG_RELEASE")
    source = field("PKG_SOURCE_VERSION")
    commit = field("PKG_COMMIT")
    if re.fullmatch(VERSION, version) is None:
        raise ValueError("PKG_VERSION must be the base core version")
    if re.fullmatch(r"[1-9]\d*", release) is None:
        raise ValueError("Invalid package revision")
    if re.fullmatch("v" + re.escape(version) + r"(?:-r[1-9]\d*)?", source) is None:
        raise ValueError("Core source must match the package base version")
    if re.fullmatch(r"[0-9a-f]{40}", commit) is None or commit == "0" * 40:
        raise ValueError("Core source must pin a full commit")
    return dict(version=version, release=release, source_tag=source,
                source_commit=commit, release_tag=f"v{version}-r{release}")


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
    args = parser.parse_args()
    package = read_package(args.makefile.read_text())
    package["release_tag"] = release_tag(package, os.environ.get("PREVIEW") == "true",
                                         os.environ.get("GITHUB_RUN_ID", ""),
                                         os.environ.get("GITHUB_RUN_ATTEMPT", ""))
    if args.json:
        print(json.dumps(package, indent=2))
    else:
        print("\n".join(f"{key}={value}" for key, value in package.items()))


if __name__ == "__main__":
    main()
