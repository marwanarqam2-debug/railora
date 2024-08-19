"""Import lineage: the validated file is provably the imported file."""

from __future__ import annotations

import unittest

from railora_fixtures import RailoraTestCase

from railora import interchange
from railora.interchange_contract import payload_fingerprint

PAYLOAD = {
    "format": "railora-export",
    "version": 1,
    "stations": [{"code": "EAST", "name": "Eastfield", "platforms": 2}],
    "sections": [],
}


class ImportLineageTests(RailoraTestCase):
    def test_fingerprint_ignores_key_order_but_not_content(self) -> None:
        reordered = {key: PAYLOAD[key] for key in reversed(list(PAYLOAD))}
        self.assertEqual(payload_fingerprint(PAYLOAD), payload_fingerprint(reordered))
        changed = {
            **PAYLOAD,
            "stations": [{"code": "EAST", "name": "Eastfield", "platforms": 3}],
        }
        self.assertNotEqual(payload_fingerprint(PAYLOAD), payload_fingerprint(changed))

    def test_validator_and_importer_report_the_same_fingerprint(self) -> None:
        verdict = interchange.validate_import(PAYLOAD)
        self.assertTrue(verdict["valid"])
        result = interchange.import_network(self.store, "pat", PAYLOAD)
        self.assertEqual(result["payload_sha256"], verdict["payload_sha256"])
        self.assertEqual(result["format"], verdict["format"])
        self.assertEqual(result["version"], verdict["version"])
        retry = interchange.import_network(self.store, "pat", PAYLOAD)
        self.assertEqual(retry["payload_sha256"], verdict["payload_sha256"])
        self.assertEqual(retry["skipped"]["stations"], 1)


if __name__ == "__main__":
    unittest.main()
