#!/usr/bin/env python3
"""Publish the exact successful SDK matrix plus an independently qualified ASUS draft."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from release_metadata import read_package
from verify_asus_release import verify

ROOT = Path(__file__).resolve().parents[2]
REPO = "LiuTangLei/openwrt-tailscale-awg"
WORKFLOW = ROOT / ".github/workflows/build-tailscale.yml"


def run(*args, cwd=ROOT, capture=True):
    if capture:
        return subprocess.check_output(args, cwd=cwd, text=True).strip()
    subprocess.run(args, cwd=cwd, check=True)


def api(path, *args):
    return json.loads(run("gh", "api", "repos/" + REPO + "/" + path, *args))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def matrix():
    section = WORKFLOW.read_text().split("matrix:\n        platform:\n", 1)[1].split("      fail-fast:", 1)[0]
    return set(re.findall(r"^\s+- '([^']+)'", section, re.M))


def validate_jobs(data, arches):
    require(data["status"] == "completed", "SDK run is not complete")
    jobs = [j for j in data["jobs"] if j["name"].startswith("Build for ")]
    require(len(jobs) == len(arches) and
            {j["name"][10:] for j in jobs} == arches, "Incomplete or unexpected SDK matrix")
    require(all(j["conclusion"] == "success" for j in jobs), "SDK build failed")
    require(any(j["name"] == "Prepare UPX and Go" and j["conclusion"] == "success"
                for j in data["jobs"]), "SDK preparation failed")


def check_digest(path, expected):
    require(path.is_file() and path.stat().st_size > 0 and digest(path) == expected,
            "Missing or incorrect SHA-256: " + str(path))


def verify_report(path, package, makefile):
    text = path.read_text()
    require(f"Verified source: {package['source_tag']} ({package['source_commit']})" in text,
            "Unqualified SDK build report: " + str(path))
    for module, key in (("wireguard-go", "WIREGUARD"), ("quic-go", "QUIC"), ("utls", "UTLS")):
        version = re.search(r"^PKG_" + key + r"_VERSION:=(\S+)$", makefile, re.M).group(1)
        require(re.search(r"(?m)^\s*(?:dep|=>)\s+github\.com/LiuTangLei/" +
                          re.escape(module) + r"\s+" + re.escape(version) + r"\s", text),
                "Unexpected SDK dependency: " + str(path))
    require("go1.27.4" in text, "Unexpected SDK Go version")


def validate_sdk(directory, arches, package, makefile):
    require({p.name for p in directory.iterdir()} == arches, "Artifact architecture set mismatch")
    version = package["release_tag"][1:]
    result = []
    for arch in sorted(arches):
        d = directory / arch
        require((d / "version").read_text().strip() == version, "Wrong package version: " + arch)
        check_digest(d / "tailscaled", (d / "bin.sha256").read_text().strip())
        for fmt, excluded, indexes in (
            ("ipk", {"riscv64_generic"}, ("Packages", "Packages.gz", "Packages.sig")),
            ("apk", {"mips_4kec", "riscv64_riscv64"}, ("packages.adb",)),
        ):
            if arch in excluded:
                continue
            p = d / f"tailscale-{version}.{fmt}"
            check_digest(p, (d / (fmt + ".sha256")).read_text().strip())
            verify_report(d / f"build-info-{fmt}.txt", package, makefile)
            require(all((d / name).is_file() and (d / name).stat().st_size > 0
                        for name in indexes), "Missing signed repository index: " + arch + "/" + fmt)
            result.append((p, f"tailscale_{version}_{arch}.{fmt}"))
    return result


def release_assets(release_id):
    pages = json.loads(run("gh", "api", "--paginate", "--slurp",
                           f"repos/{REPO}/releases/{release_id}/assets?per_page=100"))
    assets = [a for page in pages for a in page]
    require(len(assets) == len({a["name"] for a in assets}), "Duplicate uploaded assets")
    return {a["name"]: a for a in assets}


def match_uploaded(asset, path):
    require(asset["size"] == path.stat().st_size and asset["digest"] == "sha256:" + digest(path),
            "Uploaded asset mismatch: " + path.name)


def verify_asus_draft(release_id, assets, directory, package, sdk_names):
    tag = package["release_tag"]
    names = {"ASUS-LICENSE", "ASUS-LICENSE.tailscale", "ASUS-NOTICE", "ASUS-README.md",
             "ASUS-SHA256SUMS", "install-asus.sh", "tailscale-asus"}
    for arch in ("arm64", "armv7"):
        name = f"tailscale-asus-{tag}-{arch}.gz"
        names.update((name, name + ".manifest"))
    require(names <= assets.keys() <= names | sdk_names, "Unexpected or missing draft assets")
    for name in sorted(names):
        path = directory / name
        with path.open("wb") as f:
            subprocess.run(["gh", "api", "--allow-escape-sequences", "-H",
                            "Accept: application/octet-stream",
                            f"repos/{REPO}/releases/assets/{assets[name]['id']}"],
                           cwd=ROOT, stdout=f, check=True)
        match_uploaded(assets[name], path)
    verify(directory, tag, ROOT / "package/tailscale/Makefile")
    for src, name in (("install.sh", "install-asus.sh"), ("tailscale-asus", "tailscale-asus")):
        require(digest(ROOT / "asus" / src) == digest(directory / name),
                "Draft differs from committed ASUS pins")
    sums = {}
    for line in (directory / "ASUS-SHA256SUMS").read_text().splitlines():
        value, name = line.split("  ", 1)
        require(name in names - {"ASUS-SHA256SUMS"} and name not in sums, "Invalid ASUS checksum list")
        check_digest(directory / name, value)
        sums[name] = value
    require(set(sums) == names - {"ASUS-SHA256SUMS"}, "Incomplete ASUS checksum list")
    return {name: directory / name for name in names}


def deploy_feed(artifacts, package, date, tmp):
    feed = tmp / "feed"
    run("git", "fetch", "--no-tags", "--depth=1", "origin", "feed", capture=False)
    run("git", "worktree", "add", "--detach", str(feed), "FETCH_HEAD", capture=False)
    try:
        run("git", "rm", "-rf", "--ignore-unmatch", ".", cwd=feed, capture=False)
        shutil.copytree(ROOT / "feed_template", feed, dirs_exist_ok=True)
        (feed / ".nojekyll").touch()
        for arch in sorted(artifacts.iterdir()):
            shutil.copytree(arch, feed / arch.name)
        tag = package["release_tag"]
        for name in ("README.md", "README_en.md"):
            p = feed / name
            p.write_text(re.sub(r"(?m)^.*Current release:.*$",
                                f"**Current release: [{tag}](https://github.com/{REPO}/releases/tag/{tag})**",
                                p.read_text()))
        rows = []
        for arch in sorted(artifacts.iterdir()):
            rows.append(f'<details class="arch-section"><summary>📂 {html.escape(arch.name)}</summary>'
                        '<table><thead><tr><th>File</th><th>Size</th><th>Sha256Sum</th></tr></thead><tbody>')
            for p in sorted(arch.iterdir()):
                if p.suffix not in (".ipk", ".apk") and p.name not in (
                        "tailscaled", "Packages", "Packages.gz", "Packages.sig", "packages.adb"):
                    continue
                name = html.escape(p.name)
                rows.append(f'<tr><td><a href="{arch.name}/{name}">{name}</a></td>'
                            f'<td class="size-cell">{p.stat().st_size:,} B</td>'
                            f'<td class="sha256-cell">{digest(p)}</td></tr>')
            rows.append("</tbody></table></details>")
        p = feed / "index.html"
        text = p.read_text()
        text = re.sub(r"(?s)(<!-- arch-section-anchor -->).*?(<!-- end-arch-section-anchor -->)",
                      lambda m: m[1] + "\n" + "\n".join(rows) + "\n" + m[2], text)
        text = re.sub(r'(<span id="date">).*?(</span>)', lambda m: m[1] + html.escape(date) + m[2], text)
        text = re.sub(r'(<span id="version">).*?(</span>)', lambda m: m[1] + tag[1:] + m[2], text)
        p.write_text(text)
        run("git", "add", "-A", cwd=feed, capture=False)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=feed).returncode:
            run("git", "-c", "user.name=github-actions[bot]", "-c",
                "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit", "-m", "Update qualified feed: " + tag, cwd=feed, capture=False)
            run("git", "push", "origin", "HEAD:feed", cwd=feed, capture=False)
    finally:
        run("git", "worktree", "remove", "--force", str(feed), capture=False)


def main(run_id, release_id):
    require(run_id.isdecimal() and release_id.isdecimal(), "Numeric run and draft IDs required")
    makefile = (ROOT / "package/tailscale/Makefile").read_text()
    package = read_package(makefile)
    tag = package["release_tag"]
    arches = matrix()
    run_data = json.loads(run("gh", "run", "view", run_id, "-R", REPO,
                              "--json", "status,headSha,jobs,workflowName,createdAt"))
    require(run_data["workflowName"] == "Smaller Tailscale-AWG Build Pipeline", "Wrong source workflow")
    validate_jobs(run_data, arches)
    head = run("git", "rev-parse", "HEAD")
    require(not run("git", "diff", "--name-only", run_data["headSha"], head, "--",
                    "package", "build_scripts", "asus", "feed_template"),
            "SDK inputs or ASUS source changed since the original run")
    release = api(f"releases/{release_id}")
    require(release["tag_name"] == tag and release["target_commitish"] == head and
            not release["prerelease"], "Release draft identity mismatch")
    require(release["draft"], "Release is already public; refuse to change it")
    run("git", "fetch", "--no-tags", "--depth=64", "origin", "main", capture=False)
    run("git", "merge-base", "--is-ancestor", "FETCH_HEAD", head, capture=False)
    with tempfile.TemporaryDirectory(prefix="router-release-") as temp:
        tmp = Path(temp)
        sdk = tmp / "sdk"
        run("gh", "run", "download", run_id, "-R", REPO, "-D", str(sdk), capture=False)
        packages = validate_sdk(sdk, arches, package, makefile)
        asus = tmp / "asus"
        asus.mkdir()
        assets = release_assets(release_id)
        expected = verify_asus_draft(release_id, assets, asus, package, {name for _, name in packages})
        upload = tmp / "upload"
        upload.mkdir()
        for p, name in packages:
            dst = upload / name
            os.link(p, dst)
            expected[name] = dst
            if name in assets:
                match_uploaded(assets[name], dst)
        pending = [str(p) for name, p in expected.items() if name not in assets]
        # gh release upload resolves the draft via the authenticated release list.
        # Never pass --clobber or replace an existing uploaded asset.
        if pending:
            run("gh", "release", "upload", tag, "-R", REPO, *pending, capture=False)
        actual = release_assets(release_id)
        require(set(actual) == set(expected), "Uploaded release is incomplete")
        for name, path in expected.items():
            match_uploaded(actual[name], path)
        api(f"releases/{release_id}", "--method", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
        latest = api("releases/latest")
        require(latest["id"] == int(release_id) and not latest["draft"], "Latest verification failed")
        deploy_feed(sdk, package, run_data["createdAt"], tmp)
        run("git", "push", "origin", "HEAD:main", capture=False)
        print(f"Published {tag}: {len(packages)} SDK packages + {len(expected)-len(packages)} ASUS assets")


if __name__ == "__main__":
    main(*sys.argv[1:])
