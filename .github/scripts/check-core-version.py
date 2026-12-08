"""Select automatic OpenWrt updates without confusing platform package tags."""
import os
from pathlib import Path
import re


TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-r([1-9]\d*))?")


def parse_tag(tag):
    match = TAG.fullmatch(tag)
    if match is None:
        raise ValueError("Expected a stable core tag vX.Y.Z or vX.Y.Z-rN: " + tag)
    return tuple(int(part or 0) for part in match.groups())


def select_update(fork, packaged_source, method, ghcr=""):
    if method not in ("tag", "ghcr"):
        raise ValueError("Unsupported version check method: " + method)
    upstream, current = parse_tag(fork), parse_tag(packaged_source)
    if upstream <= current:
        return False, "current" if upstream == current else "package-ahead"
    if upstream[3]:
        # Core revisions need a qualified APK/IPK package-version mapping.
        # Do not put a core '-rN' suffix into PKG_VERSION or replace Latest.
        return False, "revision-needs-platform-qualification"
    if method == "ghcr":
        remote = ghcr if ghcr.startswith("v") else "v" + ghcr
        if TAG.fullmatch(remote) is None or parse_tag(remote) != upstream:
            return False, "ghcr-not-matched"
    return True, "build-ready"


def main():
    root = Path(__file__).resolve().parents[2]
    makefile = (root / "package/tailscale/Makefile").read_text()
    sources = re.findall(r"^PKG_SOURCE_VERSION:=(\S+)\s*$", makefile, re.MULTILINE)
    if len(sources) != 1:
        raise ValueError("Expected exactly one pinned PKG_SOURCE_VERSION")
    fork, method = os.environ["FORK_VERSION"], os.environ["CHECK_METHOD"]
    build, status = select_update(fork, sources[0], method, os.environ.get("GHCR_VERSION", ""))
    print(f"Fork: {fork}; packaged source: {sources[0]}; status: {status}")
    if status == "revision-needs-platform-qualification":
        print("::notice::Core revision recognized. Qualify its APK/IPK package version before publishing router packages; existing releases remain available.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"should_build={str(build).lower()}\nselected_version={fork}\ncheck_method={method}\nplatform_status={status}\n")


if __name__ == "__main__":
    main()
