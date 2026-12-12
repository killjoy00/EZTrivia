import unittest
from unittest.mock import patch
import hashlib
import pop_recover as p


class Recovery(unittest.TestCase):
    def test_transaction(self):
        bundle = {"versionCode": 1, "sha256": hashlib.sha256(b"file").hexdigest()}
        empty = ({}, {"tracks": [{"track": "internal"}, {"track": "production"}]}, {})
        final = ({"bundles": [bundle]}, {"tracks": [{"track": "internal", "releases": [
            {"status": "draft", "versionCodes": ["1"]}]}]}, {})
        for state, uploaded, success in [(empty, bundle, True), (final, bundle, False), (empty, {}, False)]:
            with patch.object(p, "play_api", return_value={"id": "edit"}) as api, \
                    patch.object(p, "inventory", side_effect=[state, final]), \
                    patch.object(p, "upload", return_value=uploaded) as upload:
                if success:
                    p.recover(b"file")
                else:
                    with self.assertRaises(ValueError):
                        p.recover(b"file")
                self.assertEqual(upload.called, state == empty)
                commits = [c.args[1] for c in api.call_args_list if ":commit" in c.args[1]]
                self.assertEqual(commits, ["/edits/edit:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW"] if success else [])
                self.assertEqual(api.call_args_list[-1].args, ("DELETE", "/edits/edit"))
