"""Offline tests for the ASUS release asset cross-check."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import verify_asus_release as verify


MAKEFILE = """PKG_VERSION:=1.106.6
PKG_RELEASE:=1
PKG_SOURCE_VERSION:=v1.106.6-fix.1
PKG_COMMIT:=39c34a3cb9f7de0b5447f4347706b986366c2c61
PKG_QUIC_VERSION:=v0.66.0-quic.1
PKG_HASH:=abc
"""
RELEASE = "v1.106.6-fix.1"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class AsusReleaseVerificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "install-asus.sh").write_text("placeholder\n")
        self.manager = self.dir / "tailscale-asus"
        self.manager.write_text(
            "CORE_EXPECTED=PENDING\n"
            "CORE_TAG_EXPECTED=v1.106.6-fix.1\n"
            "QUIC_EXPECTED=v0.66.0-quic.1\n"
            "MANIFEST_ARM64_CONTENT_SHA256=PENDING\n"
            "MANIFEST_ARMV7_CONTENT_SHA256=PENDING\n")
        manifests = {}
        for arch in ("arm64", "armv7"):
            archive = self.dir / f"tailscale-asus-{RELEASE}-{arch}.gz"
            archive.write_bytes((arch + "-payload").encode())
            manifests[arch] = dict(format=1, release=RELEASE, version="1.106.6-fix.1",
                                   arch=arch,
                                   core="39c34a3cb9f7de0b5447f4347706b986366c2c61",
                                   core_tag="v1.106.6-fix.1", quic="v0.66.0-quic.1",
                                   go="go1.27.4", build_tags="tags",
                                   sha256=sha(archive), binary_sha256="b" * 64,
                                   binary_bytes=10, manager_sha256="")
        content = {}
        for arch, manifest in manifests.items():
            text = "".join(f"{key}={value}\n" for key, value in manifest.items())
            content[arch] = hashlib.sha256(text.encode()).hexdigest()
        manager = self.manager.read_text()
        manager = manager.replace("CORE_EXPECTED=PENDING", "CORE_EXPECTED=" + manifests["arm64"]["core"])
        manager = manager.replace("MANIFEST_ARM64_CONTENT_SHA256=PENDING",
                                  "MANIFEST_ARM64_CONTENT_SHA256=" + content["arm64"])
        manager = manager.replace("MANIFEST_ARMV7_CONTENT_SHA256=PENDING",
                                  "MANIFEST_ARMV7_CONTENT_SHA256=" + content["armv7"])
        self.manager.write_text(manager)
        manager_sha = sha(self.manager)
        manifest_shas = {}
        for arch, manifest in manifests.items():
            manifest["manager_sha256"] = manager_sha
            path = self.dir / f"tailscale-asus-{RELEASE}-{arch}.gz.manifest"
            path.write_text("".join(f"{key}={value}\n" for key, value in manifest.items()))
            manifest_shas[arch] = sha(path)
        installer = (f"RELEASE={RELEASE}\n"
                     f"MANAGER_SHA256={manager_sha}\n"
                     f"MANIFEST_ARM64_SHA256={manifest_shas['arm64']}\n"
                     f"MANIFEST_ARMV7_SHA256={manifest_shas['armv7']}\n")
        (self.dir / "install-asus.sh").write_text(installer)
        self.makefile = self.dir / "Makefile"
        self.makefile.write_text(MAKEFILE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_consistent_assets_verify(self):
        self.assertEqual(verify.verify(self.dir, RELEASE, self.makefile),
                         sha(self.manager))

    def test_wrong_release_or_digest_is_rejected(self):
        with self.assertRaises(ValueError):
            verify.verify(self.dir, "v1.106.6", self.makefile)
        installer = (self.dir / "install-asus.sh").read_text().replace(
            "MANAGER_SHA256=", "MANAGER_SHA256=0")
        (self.dir / "install-asus.sh").write_text(installer)
        with self.assertRaises(ValueError):
            verify.verify(self.dir, RELEASE, self.makefile)

    def test_pending_makefile_is_rejected(self):
        (self.makefile).write_text(MAKEFILE.replace(
            "39c34a3cb9f7de0b5447f4347706b986366c2c61", "PENDING"))
        with self.assertRaises(ValueError):
            verify.verify(self.dir, RELEASE, self.makefile)


if __name__ == "__main__":
    unittest.main()
