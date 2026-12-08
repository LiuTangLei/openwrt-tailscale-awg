"""Offline tests for the documented MikroTik command gate."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import verify_mikrotik_command as verify


TAG = "mikrotik-v1.106.4-r2"


class MikroTikCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rsc = Path(self.tmp.name) / "install.rsc"
        self.rsc.write_bytes(b"generated wizard\n")
        self.digest = hashlib.sha512(self.rsc.read_bytes()).hexdigest()
        self.readme = (
            "https://github.com/LiuTangLei/openwrt-tailscale-awg/releases/tag/"
            + TAG + "\n"
            "https://raw.githubusercontent.com/LiuTangLei/openwrt-tailscale-awg/"
            "refs/tags/" + TAG + "-files/install.rsc\n"
            ':if ([:convert $s transform=sha512 to=hex]!="' + self.digest + '") '
            'do={:error "Installer checksum mismatch"}\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_matching_command_passes(self):
        self.assertEqual(verify.verify(self.readme, TAG, self.rsc), self.digest)

    def test_stale_tag_or_digest_fails(self):
        with self.assertRaises(ValueError):
            verify.verify(self.readme, "mikrotik-v1.106.4-r1", self.rsc)
        stale = self.readme.replace(self.digest, "0" * 128)
        with self.assertRaises(ValueError):
            verify.verify(stale, TAG, self.rsc)
        pending = self.readme.replace(self.digest, "PENDING_MIKROTIK_SHA512")
        with self.assertRaises(ValueError):
            verify.verify(pending, TAG, self.rsc)


if __name__ == "__main__":
    unittest.main()
