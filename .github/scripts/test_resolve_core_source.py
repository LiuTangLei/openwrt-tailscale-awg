"""Offline tests for resolving the qualified core tag into release pins."""
import io
import tarfile
import unittest

import resolve_core_source as resolve


MAKEFILE = """PKG_NAME:=tailscale
PKG_VERSION:=1.106.4
PKG_RELEASE:=1
PKG_SOURCE_VERSION:=v1.106.4-r2
PKG_COMMIT:=PENDING
PKG_WIREGUARD_VERSION:=v0.0.35
PKG_QUIC_VERSION:=v0.65.0-quic.4
PKG_UTLS_VERSION:=v1.8.3-0.20261021023852-7effde6a93dc

PKG_HASH:=PENDING

PKG_MAINTAINER:=test
"""

GO_MOD = """module tailscale.com

go 1.27.4

require (
\tgithub.com/LiuTangLei/wireguard-go v0.0.37
)

replace github.com/quic-go/quic-go => github.com/LiuTangLei/quic-go v0.66.0-quic.1

replace github.com/refraction-networking/utls => github.com/LiuTangLei/utls v1.8.3-quic.1
"""

MIKROTIK = """SOURCE = "https://github.com/LiuTangLei/tailscale.git"
VERSION = "1.106.4-r1"
REV = "39c34a3cb9f7de0b5447f4347706b986366c2c61"
"""

VERSION_FILE = """UPSTREAM_COMMIT: 39c34a3cb9f7de0b5447f4347706b986366c2c61
VERSION: v1.106.4-r1
"""

COMMIT = "39c34a3cb9f7de0b5447f4347706b986366c2c61"


class ResolveCoreSourceTests(unittest.TestCase):
    def test_tag_identity(self):
        self.assertEqual(resolve.tag_identity("v1.106.4"), ("1.106.4", 0))
        self.assertEqual(resolve.tag_identity("v1.106.4-r2"), ("1.106.4", 2))
        for tag in ("1.106.4", "v1.106.4-r0", "v01.106.4", "v1.106.4-pre", "mikrotik-v1.106.4-r1"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                resolve.tag_identity(tag)

    def test_annotated_and_lightweight_tags(self):
        annotated = (f"1111111111111111111111111111111111111111\trefs/tags/v1.106.4-r2\n"
                     f"{COMMIT}\trefs/tags/v1.106.4-r2^{{}}\n")
        self.assertEqual(resolve.parse_ls_remote(annotated, "v1.106.4-r2"), COMMIT)
        lightweight = f"{COMMIT}\trefs/tags/v1.106.4-r2\n"
        self.assertEqual(resolve.parse_ls_remote(lightweight, "v1.106.4-r2"), COMMIT)
        with self.assertRaises(ValueError):
            resolve.parse_ls_remote("", "v1.106.4-r2")

    def test_transport_versions_come_from_go_mod(self):
        self.assertEqual(resolve.parse_go_mod(GO_MOD), {
            "PKG_WIREGUARD_VERSION": "v0.0.37",
            "PKG_QUIC_VERSION": "v0.66.0-quic.1",
            "PKG_UTLS_VERSION": "v1.8.3-quic.1",
        })
        with self.assertRaises(ValueError):
            resolve.parse_go_mod("module tailscale.com\n")

    def test_archive_go_mod_is_read_without_extracting_to_disk(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            payload = GO_MOD.encode()
            info = tarfile.TarInfo("LiuTangLei-tailscale-abc123/go.mod")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        self.assertIn("wireguard-go v0.0.37", resolve.go_mod_from_tarball(data.getvalue()))

    def test_write_updates_only_the_release_pins(self):
        modules = resolve.parse_go_mod(GO_MOD)
        digest = "a" * 64
        updated = resolve.update_makefile(MAKEFILE, "v1.106.4-r2", COMMIT, digest, modules)
        self.assertIn("PKG_COMMIT:=" + COMMIT, updated)
        self.assertIn("PKG_HASH:=" + digest, updated)
        self.assertIn("PKG_WIREGUARD_VERSION:=v0.0.37", updated)
        self.assertIn("PKG_UTLS_VERSION:=v1.8.3-quic.1", updated)
        self.assertIn("PKG_RELEASE:=1", updated)
        self.assertIn("PKG_NAME:=tailscale", updated)
        self.assertIn("PKG_UTLS_VERSION:=v1.8.3-quic.1\n\nPKG_HASH:=", updated)
        self.assertIn("PKG_HASH:=" + digest + "\n\nPKG_MAINTAINER:", updated)
        self.assertEqual(resolve.inspect(updated, "v1.106.4-r2", COMMIT, digest, modules), [])

        mikrotik = resolve.update_mikrotik(MIKROTIK, "v1.106.4-r2", COMMIT)
        self.assertIn('VERSION = "1.106.4-r2"', mikrotik)
        self.assertIn('REV = "' + COMMIT + '"', mikrotik)
        self.assertIn('SOURCE = "https://github.com/LiuTangLei/tailscale.git"', mikrotik)

        version = resolve.update_version_file(VERSION_FILE, "v1.106.4-r2", COMMIT)
        self.assertIn("UPSTREAM_COMMIT: " + COMMIT, version)
        self.assertIn("VERSION: v1.106.4-r2", version)

    def test_mismatched_tags_and_fields_are_rejected(self):
        modules = resolve.parse_go_mod(GO_MOD)
        with self.assertRaises(ValueError):
            resolve.update_makefile(MAKEFILE, "v1.107.0-r2", COMMIT, "a" * 64, modules)
        with self.assertRaises(ValueError):
            resolve.update_mikrotik(MIKROTIK.replace("REV =", "revision ="),
                                    "v1.106.4-r2", COMMIT)


if __name__ == "__main__":
    unittest.main()
