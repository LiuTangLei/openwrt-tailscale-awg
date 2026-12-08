"""Select automatic OpenWrt updates without confusing platform package tags."""
import os
from pathlib import Path
import re
from release_metadata import read_package


TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-r([1-9]\d*))?")


def parse_tag(tag):
    match = TAG.fullmatch(tag)
    if match is None:
        raise ValueError("Expected a stable core tag vX.Y.Z or vX.Y.Z-rN: " + tag)
    return tuple(int(part or 0) for part in match.groups())


def select_update(fork, packaged_source, method, ghcr="", *, published_package=None, package_tag=None):
    if method not in ("tag", "ghcr"):
        raise ValueError("Unsupported version check method: " + method)
    upstream, current = parse_tag(fork), parse_tag(packaged_source)
    if upstream < current:
        return False, "package-ahead"
    if upstream == current:
        if published_package is not None and package_tag != published_package:
            # Committing the source pin is not proof that a build was released.
            # Retry the same qualified source after a failed build or dispatch.
            return True, "qualified-package-not-published"
        return False, "current"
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
    package = read_package(makefile, allow_pending=True)
    source = package["source_tag"]
    fork, method = os.environ["FORK_VERSION"], os.environ["CHECK_METHOD"]
    if package["pending"]:
        # The mapping is prepared, but the qualification tag is not public.
        # Never dispatch a build that would have to invent a commit or hash.
        print(f"Fork: {fork}; packaged source: {source}; status: activation-pending")
        print("::notice::Core source is prepared but its commit/hash are pending. "
              "Resolve them after the qualified tag is public; existing releases are unchanged.")
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write("should_build=false\n")
            output.write(f"selected_version={fork}\n")
            output.write(f"check_method={method}\n")
            output.write("platform_status=activation-pending\n")
        return
    build, status = select_update(fork, source, method, os.environ.get("GHCR_VERSION", ""),
                                  published_package=os.environ.get("ROUTER_RELEASE"),
                                  package_tag=package["release_tag"])
    print(f"Fork: {fork}; packaged source: {source}; status: {status}")
    if status == "revision-needs-platform-qualification":
        print("::notice::Core revision recognized. Qualify its APK/IPK package version before publishing router packages; existing releases remain available.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"should_build={str(build).lower()}\nselected_version={fork}\ncheck_method={method}\nplatform_status={status}\n")


if __name__ == "__main__":
    main()
