import unittest
from release_metadata import read_package, release_tag


SOURCE = """PKG_VERSION:=1.106.4
PKG_RELEASE:=3
PKG_SOURCE_VERSION:=v1.106.4-r2
PKG_COMMIT:=39c34a3cb9f7de0b5447f4347706b986366c2c61
"""


class ReleaseMetadataTests(unittest.TestCase):
    def test_core_and_package_revisions_are_independent(self):
        package = read_package(SOURCE)
        self.assertEqual(package["source_tag"], "v1.106.4-r2")
        self.assertEqual(release_tag(package), "v1.106.4-r3")

    def test_preview_never_reuses_the_stable_or_other_run_tag(self):
        package = read_package(SOURCE)
        self.assertEqual(release_tag(package, True, "123", "2"),
                         "v1.106.4-r3-preview.123.2")
        self.assertNotEqual(release_tag(package, True, "123", "1"),
                            release_tag(package, True, "123", "2"))
        with self.assertRaises(ValueError):
            release_tag(package, True)

    def test_invalid_or_ambiguous_metadata_is_rejected(self):
        bad = [SOURCE + "PKG_RELEASE:=4\n",
               SOURCE.replace("PKG_RELEASE:=3", "PKG_RELEASE:=03"),
               SOURCE.replace("PKG_VERSION:=1.106.4", "PKG_VERSION:=1.106.4-r2"),
               SOURCE.replace("v1.106.4-r2", "v1.104.7"),
               SOURCE.replace("v1.106.4-r2", "v1.106.4-r0"),
               SOURCE.replace("39c34a3cb9f7de0b5447f4347706b986366c2c61", "main"),
               SOURCE.replace("39c34a3cb9f7de0b5447f4347706b986366c2c61", "0" * 40)]
        for source in bad:
            with self.subTest(source=source), self.assertRaises(ValueError):
                read_package(source)


if __name__ == "__main__":
    unittest.main()
