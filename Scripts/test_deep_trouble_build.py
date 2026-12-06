"""No network or signing secrets: reject unsafe build requests and pins."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import deep_trouble_build as b

class RequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = pathlib.Path(self.tmp.name) / "request.json"
        self.addCleanup(patch.stopall)
        patch.object(b, "REQUEST", self.path).start()
        self.base = {"repository": "killjoy00/underpressure",
                     "bundle": b.BUNDLE, "package": b.BUNDLE,
                     "sku": b.SKU, "version": b.VERSION,
                     "target": "build-only", "network_mode": "offline-practice",
                     "source_sha": "1" * 40}
        self.pin = {"origin": b.LIVE_ORIGIN, "source_sha": "2" * 40,
                    "deployment_version": "ad01dc66-e862-4bb5-88c9-b1401e17f16d"}

    def read(self, r):
        self.path.write_text(json.dumps(r))
        return b.request()

    def online(self):
        return dict(self.base, network_mode="online", origin=b.LIVE_ORIGIN, backend_sha="2"*40)

    def test_offline(self):
        self.assertEqual(b.runtime_config(self.read(self.base)),
                         b'export const nativeBuild=true;\nexport const onlineEndpoint="";\n')

    def test_online(self):
        r = self.read(self.online())
        b.verify_pin(r, self.pin)
        self.assertIn(b.LIVE_ORIGIN.encode(), b.runtime_config(r))

    def test_wrong_identity_target_and_sha(self):
        for fields in ({"bundle": "com.other"}, {"sku": "other"}, {"package": "com.other"},
                       {"target": "upload"}, {"source_sha": "main"}, {"network_mode": "other"}):
            with self.subTest(fields=fields), self.assertRaises(AssertionError):
                self.read(dict(self.base, **fields))

    def test_no_endpoint_on_offline(self):
        with self.assertRaises(AssertionError):
            self.read(dict(self.base, origin=b.LIVE_ORIGIN))

    def test_wrong_online_endpoint(self):
        for endpoint in ("http://deep-trouble-multiplayer.killjoy00.workers.dev",
                         b.LIVE_ORIGIN + "/path", b.LIVE_ORIGIN + "@other.test",
                         "https://other.test"):
            with self.subTest(endpoint=endpoint), self.assertRaises(AssertionError):
                self.read(dict(self.online(), origin=endpoint))

    def test_wrong_backend_pin(self):
        r = self.read(self.online())
        for fields in ({"source_sha": "3"*40}, {"origin": "https://other.test"},
                       {"deployment_version": "unverified"}):
            with self.subTest(fields=fields), self.assertRaises(AssertionError):
                b.verify_pin(r, dict(self.pin, **fields))

    def test_build_number_unique_per_attempt(self):
        with patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "4", "GITHUB_RUN_ATTEMPT": "1"}):
            first = int(b.build_number())
        with patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "4", "GITHUB_RUN_ATTEMPT": "2"}):
            self.assertGreater(int(b.build_number()), first)

if __name__ == "__main__":
    unittest.main()
