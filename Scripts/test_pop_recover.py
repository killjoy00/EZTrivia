import unittest
from unittest.mock import patch
import hashlib
import pop_recover as p


class Recovery(unittest.TestCase):
    def test_transaction(self):
        bundle = {"versionCode": 2, "sha256": hashlib.sha256(b"file").hexdigest()}
        prior = ({"bundles": [{"versionCode": 1}]}, {"tracks": [{"track": "internal", "releases": [
            {"status": "draft", "versionCodes": ["1"]}]}]}, {})
        final = ({"bundles": [bundle]}, {"tracks": [{"track": "internal", "releases": [
            {"status": "draft", "versionCodes": ["2"]}]}]}, {})
        production = (prior[0], {"tracks": [{"track": "production", "releases": [
            {"status": "completed", "versionCodes": ["1"]}]}]}, {})
        for state, uploaded, success in [(prior, bundle, True), (final, bundle, False), (production, bundle, False), (prior, {}, False)]:
            with patch.object(p, "play_api", return_value={"id": "edit"}) as api, \
                    patch.object(p, "inventory", side_effect=[state, final]), \
                    patch.object(p, "upload", return_value=uploaded) as upload:
                if success:
                    p.recover(b"file")
                else:
                    with self.assertRaises(ValueError):
                        p.recover(b"file")
                self.assertEqual(upload.called, state == prior)
                commits = [c.args[1] for c in api.call_args_list if ":commit" in c.args[1]]
                self.assertEqual(commits, ["/edits/edit:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW"] if success else [])
                self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/edit"))
