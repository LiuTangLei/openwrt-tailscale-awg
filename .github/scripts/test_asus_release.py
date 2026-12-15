"""Offline tests for the one-pass ASUS release pinning."""
import hashlib
from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "asus"))
import build as asus  # noqa: E402


MANAGER = """CORE_EXPECTED=PENDING
CORE_TAG_EXPECTED=v1.106.4-r2
QUIC_EXPECTED=v0.66.0-quic.1
MANIFEST_ARM64_CONTENT_SHA256=PENDING
MANIFEST_ARMV7_CONTENT_SHA256=PENDING
"""

INSTALLER = """RELEASE=v1.106.4-r1
MANAGER_SHA256=PENDING
MANIFEST_ARM64_SHA256=PENDING
MANIFEST_ARMV7_SHA256=PENDING
"""

COMMIT = "39c34a3cb9f7de0b5447f4347706b986366c2c61"


class AsusReleaseTests(unittest.TestCase):
    def setUp(self):
        self.saved = (asus.CORE, asus.CORE_TAG, asus.QUIC)
        asus.CORE = COMMIT
        asus.CORE_TAG = "v1.106.4-r2"
        asus.QUIC = "v0.66.0-quic.1"

    def tearDown(self):
        asus.CORE, asus.CORE_TAG, asus.QUIC = self.saved

    def test_manager_pins_both_manifests_and_core_once(self):
        content = {"arm64": "1" * 64, "armv7": "2" * 64}
        text = asus.pin_manager(MANAGER, content)
        self.assertIn("CORE_EXPECTED=" + COMMIT, text)
        self.assertIn("CORE_TAG_EXPECTED=v1.106.4-r2", text)
        self.assertIn("QUIC_EXPECTED=v0.66.0-quic.1", text)
        self.assertIn("MANIFEST_ARM64_CONTENT_SHA256=" + "1" * 64, text)
        self.assertIn("MANIFEST_ARMV7_CONTENT_SHA256=" + "2" * 64, text)

    def test_installer_pins_release_manager_and_manifests(self):
        text = asus.pin_installer(INSTALLER, "v1.106.4-r1", "3" * 64,
                                  {"arm64": "4" * 64, "armv7": "5" * 64})
        self.assertIn("RELEASE=v1.106.4-r1", text)
        self.assertIn("MANAGER_SHA256=" + "3" * 64, text)
        self.assertIn("MANIFEST_ARM64_SHA256=" + "4" * 64, text)
        self.assertIn("MANIFEST_ARMV7_SHA256=" + "5" * 64, text)

    def test_unresolved_core_fails_closed(self):
        saved = asus.CORE
        asus.CORE = "PENDING"
        try:
            with self.assertRaises(SystemExit):
                asus.require_core()
            with self.assertRaises(SystemExit):
                asus.pin_manager(MANAGER, {"arm64": "1" * 64, "armv7": "2" * 64})
        finally:
            asus.CORE = saved

    def test_manifest_content_hash_ignores_the_self_digest(self):
        manifest = dict(format=1, release="v1.106.4-r1", version="1.106.4",
                        arch="arm64", core=COMMIT, core_tag="v1.106.4-r2",
                        quic="v0.66.0-quic.1", go="go1.27.4",
                        build_tags=asus.TAGS, sha256="a" * 64,
                        binary_sha256="b" * 64, binary_bytes=1,
                        manager_sha256="")
        content = "".join(f"{key}={value}\n" for key, value in manifest.items())
        before = asus.manifest_content_sha(manifest)
        self.assertEqual(before, hashlib.sha256(content.encode()).hexdigest())
        manifest["sha256"] = "d" * 64
        self.assertNotEqual(asus.manifest_content_sha(manifest), before)

    def test_release_tag_must_match_the_package_base_version(self):
        import release
        from unittest.mock import patch
        import contextlib
        import io
        for tag in (f"v{release.VERSION}-r1", "v1.104.7"):
            with self.subTest(tag=tag), patch.object(sys, "argv", [
                    "release.py", "--source", ".", "--release", tag
            ]), contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit):
                    release.main()
                self.assertIn(f"use v{release.VERSION}", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
