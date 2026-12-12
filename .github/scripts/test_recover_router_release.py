import copy
import json
import re
import recover_router_release as recovery
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from recover_router_release import (
    matrix, publish_main, release_mode, require_latest, tag_commit,
    validate_complete_assets, validate_jobs, require)


def validate_recovery_entry(text):
    """Keep the recover job wired to both this script and its two inputs."""
    _, separator, section = text.partition("\n  recover:\n")
    require(bool(separator), "Missing workflow recovery entry")
    require(re.search(r"(?m)^\s+if:.*inputs\.publish\b.*!inputs\.prerelease\b.*"
                      r"inputs\.recover_run_id\b.*inputs\.recover_draft_id\b", section),
            "Recovery entry must require publish, no preview, and both recovery inputs")
    require("contents: write" in section, "Recovery entry needs contents: write")
    require('python3 .github/scripts/recover_router_release.py "$SDK_RUN_ID" "$DRAFT_ID"' in section,
            "Recovery entry must call this script with the run and draft IDs")
    require("SDK_RUN_ID: ${{ inputs.recover_run_id }}" in section and
            "DRAFT_ID: ${{ inputs.recover_draft_id }}" in section,
            "Recovery entry input wiring mismatch")


class RecoveryGateTests(unittest.TestCase):
    def setUp(self):
        self.arches = matrix()
        self.run = {"status": "completed", "jobs": [
            {"name": "Prepare UPX and Go", "conclusion": "success"},
            *({"name": "Build for " + arch, "conclusion": "success"} for arch in self.arches),
            {"name": "Build ASUS bootstrap and payloads", "conclusion": "failure"},
        ]}
        self.tag = "v1.106.4-r1"
        self.head = "a" * 40
        self.release = {"tag_name": self.tag, "draft": False, "prerelease": False,
                        "target_commitish": self.tag}
        self.latest = {"id": 7, "tag_name": self.tag, "draft": False, "prerelease": False}

    def test_complete_sdk_reusable(self):
        self.assertEqual(len(self.arches), 33)
        validate_jobs(self.run, self.arches)

    def test_in_progress_rejected(self):
        self.run["status"] = "in_progress"
        with self.assertRaises(ValueError):
            validate_jobs(self.run, self.arches)

    def test_failed_missing_duplicate_sdk_rejected(self):
        for operation in ("failure", "missing", "duplicate"):
            with self.subTest(operation=operation):
                data = copy.deepcopy(self.run)
                if operation == "failure":
                    data["jobs"][1]["conclusion"] = "failure"
                elif operation == "missing":
                    data["jobs"].pop(1)
                else:
                    data["jobs"][1] = data["jobs"][2]
                with self.assertRaises(ValueError):
                    validate_jobs(data, self.arches)

    def test_draft_publishes_but_public_finishes(self):
        draft = dict(self.release, draft=True, target_commitish=self.head)
        self.assertEqual(release_mode(draft, None, self.tag, "7", self.head, None), "publish")
        self.assertEqual(release_mode(self.release, self.latest, self.tag, "7",
                                      self.head, self.head), "finish")

    def test_public_recovery_rejects_other_version(self):
        for operation in ("commit", "latest", "latest-tag", "prerelease", "identity"):
            with self.subTest(operation=operation):
                release = dict(self.release)
                latest = dict(self.latest)
                resolved = self.head
                if operation == "commit":
                    resolved = "b" * 40
                elif operation == "latest":
                    latest["id"] = 8
                elif operation == "latest-tag":
                    latest["tag_name"] = "v9.9.9-r1"
                elif operation == "prerelease":
                    release["prerelease"] = True
                else:
                    release["tag_name"] = "v9.9.9-r1"
                with self.assertRaises(ValueError):
                    release_mode(release, latest, self.tag, "7", self.head, resolved)

    def test_public_recovery_requires_latest_not_draft(self):
        with self.assertRaises(ValueError):
            require_latest(dict(self.latest, draft=True), self.tag, "7")

    def test_draft_must_target_head(self):
        draft = dict(self.release, draft=True, target_commitish="b" * 40)
        with self.assertRaises(ValueError):
            release_mode(draft, None, self.tag, "7", self.head, None)

    def test_tag_resolution_handles_both_tag_forms(self):
        commit = {"type": "commit", "sha": self.head}
        annotated = {"type": "tag", "sha": "c" * 40}
        with mock.patch("recover_router_release.api",
                        side_effect=[{"object": annotated}, {"object": commit}]) as api:
            self.assertEqual(tag_commit(self.tag), self.head)
            self.assertEqual(api.call_count, 2)
        with mock.patch("recover_router_release.api",
                        return_value={"object": commit}):
            self.assertEqual(tag_commit(self.tag), self.head)

    def test_complete_public_assets_are_not_uploaded(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = {}
            for name in ("a.ipk", "b.apk"):
                path = Path(temp) / name
                path.write_bytes(name.encode())
                paths[name] = path
            assets = {name: {"name": name, "size": path.stat().st_size,
                             "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
                      for name, path in paths.items()}
            validate_complete_assets(assets, paths)
            for operation in ("missing", "extra", "digest"):
                with self.subTest(operation=operation):
                    changed = copy.deepcopy(assets)
                    if operation == "missing":
                        changed.pop("a.ipk")
                    elif operation == "extra":
                        changed["c.ipk"] = dict(changed["a.ipk"], name="c.ipk")
                    else:
                        changed["a.ipk"]["digest"] = "sha256:" + "0" * 64
                    with self.assertRaises(ValueError):
                        validate_complete_assets(changed, paths)

    def test_main_push_is_idempotent(self):
        with mock.patch("recover_router_release.run") as run:
            publish_main(self.head, self.head)
            run.assert_not_called()
            publish_main(self.head, "b" * 40)
            run.assert_called_once_with("git", "push", "origin", "HEAD:main", capture=False)

    def test_workflow_recovery_entry_is_wired(self):
        workflow = Path(__file__).resolve().parents[1] / "workflows/build-tailscale.yml"
        text = workflow.read_text()
        validate_recovery_entry(text)
        head, separator, section = text.partition("\n  recover:\n")
        for old, new in (
            ("python3 .github/scripts/recover_router_release.py", "python3 elsewhere.py"),
            ("!inputs.prerelease && ", ""),
            ("contents: write", "contents: read"),
        ):
            with self.subTest(change=new):
                with self.assertRaises(ValueError):
                    validate_recovery_entry(head + separator + section.replace(old, new, 1))
        with self.assertRaises(ValueError):
            validate_recovery_entry(head)

    def test_public_retry_after_feed_or_main_push_failure(self):
        for failed in ("feed", "main"):
            with self.subTest(failed=failed), tempfile.TemporaryDirectory() as directory:
                artifact = Path(directory) / "a.ipk"
                artifact.write_bytes(b"ipk")
                assets = {"a.ipk": {"size": 3, "digest": "sha256:" + recovery.digest(artifact)}}
                state = {"feed": False, "main": False, "failed": False}
                writes = []

                def api(path, *args):
                    self.assertFalse(args, "A public release cannot be edited")
                    return {"releases/latest": self.latest, "releases/7": self.release,
                            "releases/tags/" + self.tag: self.latest}[path]

                def push(name):
                    if name == failed and not state["failed"]:
                        state["failed"] = True
                        raise RuntimeError("simulated push failure")
                    writes.append(name)
                    state[name] = True

                def run(*args, **kwargs):
                    if args[:3] == ("gh", "run", "view"):
                        return json.dumps(dict(self.run, headSha=self.head, createdAt="2026-12-12",
                                               workflowName="Smaller Tailscale-AWG Build Pipeline"))
                    if args[:3] == ("gh", "run", "download"):
                        (Path(args[args.index("-D") + 1]) / "asus").mkdir(parents=True)
                    if args[:2] == ("git", "rev-parse"):
                        return self.head if args[2] == "HEAD" or state["main"] else "b" * 40
                    if args[:2] == ("git", "push"):
                        return push(args[3].split(":")[1])
                    self.assertNotEqual(args[:2], ("gh", "release"))
                    return ""

                def feed(artifacts, *args):
                    self.assertFalse((artifacts / "asus").exists())
                    if not state["feed"]:
                        push("feed")

                with mock.patch.multiple(recovery, run=run, api=api, deploy_feed=feed,
                                         read_package=lambda text: {"release_tag": self.tag},
                                         tag_commit=lambda tag: self.head,
                                         validate_sdk=lambda *args: [(artifact, "a.ipk")],
                                         release_assets=lambda *args: assets,
                                         verify_asus_draft=lambda *args: {}):
                    with self.assertRaisesRegex(RuntimeError, "simulated push failure"):
                        recovery.main("6", "7")
                    recovery.main("6", "7")
                    recovery.main("6", "7")
                    self.assertEqual(writes, ["feed", "main"])
                    with mock.patch.object(recovery, "api", return_value=dict(self.latest, id=9)):
                        with self.assertRaises(ValueError):
                            recovery.verify_public_target(self.tag, "7", self.head)
