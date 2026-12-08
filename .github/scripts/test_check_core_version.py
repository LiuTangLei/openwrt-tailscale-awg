"""Offline regression cases for the version-check release boundary."""
import importlib.util
from pathlib import Path
import unittest


spec = importlib.util.spec_from_file_location("check_core_version", Path(__file__).with_name("check-core-version.py"))
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)


class CoreVersionTests(unittest.TestCase):
    def test_stable_tags(self):
        self.assertEqual(version.parse_tag("v1.106.4"), (1, 106, 4, 0))
        self.assertEqual(version.parse_tag("v1.106.4-r12"), (1, 106, 4, 12))

    def test_reject_other_release_names(self):
        for tag in ("v1.106.4-pre", "mikrotik-v1.106.4-r1", "v1.106.4-r0", "v1.106.4-r01", "v01.106.4", "1.106.4", "v1.106.4-r1-files", "v1.106.4\n"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                version.parse_tag(tag)

    def test_qualified_source_comparison(self):
        cases = [
            ("v1.104.7", "v1.104.7", "tag", "", (False, "current")),
            ("v1.106.4", "v1.104.7", "tag", "", (True, "build-ready")),
            ("v1.106.4-r1", "v1.104.7", "tag", "", (False, "revision-needs-platform-qualification")),
            ("v1.106.4-r1", "v1.106.4", "tag", "", (False, "revision-needs-platform-qualification")),
            ("v1.106.4-r1", "v1.106.4-r1", "tag", "", (False, "current")),
            ("v1.106.4", "v1.106.4-r1", "tag", "", (False, "package-ahead")),
            ("v1.106.6", "v1.106.4-r1", "tag", "", (True, "build-ready")),
            ("v1.106.4", "v1.104.7", "ghcr", "1.106.4", (True, "build-ready")),
            ("v1.106.4", "v1.104.7", "ghcr", "1.106.2", (False, "ghcr-not-matched")),
            ("v1.106.4", "v1.104.7", "ghcr", "", (False, "ghcr-not-matched")),
            ("v1.106.4", "v1.104.7", "ghcr", "sha-0123456", (False, "ghcr-not-matched")),
            ("v1.106.4", "v1.104.7", "ghcr", "v1.106.4-pre", (False, "ghcr-not-matched")),
        ]
        for fork, source, method, ghcr, expected in cases:
            with self.subTest(fork=fork, source=source, method=method):
                self.assertEqual(version.select_update(fork, source, method, ghcr), expected)

    def test_invalid_pinned_tags_still_fail(self):
        for fork, source in (("latest", "v1.104.7"), ("v1.106.4", "1.104.7")):
            with self.subTest(fork=fork, source=source), self.assertRaises(ValueError):
                version.select_update(fork, source, "ghcr", "")

    def test_failed_build_retries_the_qualified_source(self):
        for published in ("", "v1.104.7-r1", "mikrotik-v1.106.4-r1"):
            with self.subTest(published=published):
                self.assertEqual(version.select_update(
                    "v1.106.4-r1", "v1.106.4-r1", "tag",
                    published_package=published, package_tag="v1.106.4-r2"),
                    (True, "qualified-package-not-published"))
        self.assertEqual(version.select_update(
            "v1.106.4-r1", "v1.106.4-r1", "tag",
            published_package="v1.106.4-r2", package_tag="v1.106.4-r2"),
            (False, "current"))

    def test_retry_does_not_qualify_a_new_core_revision(self):
        self.assertEqual(version.select_update(
            "v1.106.4-r2", "v1.106.4-r1", "tag",
            published_package="", package_tag="v1.106.4-r1"),
            (False, "revision-needs-platform-qualification"))


if __name__ == "__main__":
    unittest.main()
