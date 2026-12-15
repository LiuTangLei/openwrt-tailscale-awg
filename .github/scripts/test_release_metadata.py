import unittest
from pathlib import Path
from release_metadata import PENDING, read_package, release_tag


SOURCE = """PKG_VERSION:=1.106.6
PKG_RELEASE:=3
PKG_SOURCE_VERSION:=v1.106.6
PKG_COMMIT:=39c34a3cb9f7de0b5447f4347706b986366c2c61
PKG_HASH:=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
"""


class ReleaseMetadataTests(unittest.TestCase):
    def test_core_and_package_tags_match(self):
        fixed = read_package(SOURCE.replace("v1.106.6", "v1.106.6-fix.1"))
        self.assertEqual(release_tag(fixed), "v1.106.6-fix.1")
        package = read_package(SOURCE)
        self.assertEqual(package["source_tag"], "v1.106.6")
        self.assertEqual(release_tag(package), "v1.106.6")

    def test_preview_never_reuses_the_stable_or_other_run_tag(self):
        package = read_package(SOURCE)
        self.assertEqual(release_tag(package, True, "123", "2"),
                         "v1.106.6-preview.123.2")
        self.assertNotEqual(release_tag(package, True, "123", "1"),
                            release_tag(package, True, "123", "2"))
        with self.assertRaises(ValueError):
            release_tag(package, True)

    def test_invalid_or_ambiguous_metadata_is_rejected(self):
        bad = [SOURCE + "PKG_RELEASE:=4\n",
               SOURCE.replace("PKG_RELEASE:=3", "PKG_RELEASE:=03"),
               SOURCE.replace("PKG_VERSION:=1.106.6", "PKG_VERSION:=1.106.6-r2"),
               SOURCE.replace("v1.106.6", "v1.104.7"),
               SOURCE.replace("v1.106.6", "v1.106.6-r1"),
               SOURCE.replace("39c34a3cb9f7de0b5447f4347706b986366c2c61", "main"),
               SOURCE.replace("39c34a3cb9f7de0b5447f4347706b986366c2c61", "0" * 40),
               SOURCE.replace("a" * 64, "PENDING"),
               SOURCE.replace("a" * 64, "a" * 63)]
        for source in bad:
            with self.subTest(source=source), self.assertRaises(ValueError):
                read_package(source)

    def test_pending_core_is_described_but_never_publishable(self):
        pending = SOURCE.replace(
            "39c34a3cb9f7de0b5447f4347706b986366c2c61", PENDING)
        with self.assertRaises(ValueError):
            read_package(pending)
        package = read_package(pending, allow_pending=True)
        self.assertTrue(package["pending"])
        self.assertEqual(package["source_tag"], "v1.106.6")
        self.assertEqual(release_tag(package), "v1.106.6")

    def test_repository_release_mapping(self):
        makefile = Path(__file__).resolve().parents[2] / "package/tailscale/Makefile"
        package = read_package(makefile.read_text(), allow_pending=True)
        self.assertEqual(package["version"], "1.106.6")
        self.assertEqual(package["release"], "1")
        self.assertEqual(package["source_tag"], "v1.106.6-fix.1")
        self.assertEqual(package["release_tag"], "v1.106.6-fix.1")


if __name__ == "__main__":
    unittest.main()
