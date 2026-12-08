import copy
import unittest
from recover_router_release import matrix, validate_jobs


class RecoveryGateTests(unittest.TestCase):
    def setUp(self):
        self.arches = matrix()
        self.run = {"status": "completed", "jobs": [
            {"name": "Prepare UPX and Go", "conclusion": "success"},
            *({"name": "Build for " + arch, "conclusion": "success"} for arch in self.arches),
            {"name": "Build ASUS bootstrap and payloads", "conclusion": "failure"},
        ]}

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
