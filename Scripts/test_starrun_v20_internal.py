import unittest
from unittest.mock import Mock
from promote_starrun_v20 import NAME
from starrun_v20_internal import checked_release, verify_product


class Internal(unittest.TestCase):
    def setUp(self):
        self.bundles = [{"versionCode":20, "sha256":"a"*64}]
        self.prod = {"releases":[{"versionCodes":["19"],"status":"completed"}]}
        self.draft = {"name": NAME, "status":"draft", "versionCodes":["20"]}
        self.prior = {"status":"completed", "versionCodes":["2"]}

    def plan(self):
        return checked_release(self.bundles, {"releases":[self.draft,self.prior]}, self.prod,"a"*64)

    def test_only_internal_once(self):
        self.assertEqual(self.plan(),{"track":"internal","releases":[dict(self.draft,status="completed")]})
        self.draft["status"] = "completed"
        self.assertIsNone(self.plan())

    def test_replaces_current_internal_build(self):
        self.prior["versionCodes"] = ["19"]
        self.test_only_internal_once()

    def test_reject_other_artifacts(self):
        self.prior["versionCodes"] = ["8"]
        self.assertRaises(RuntimeError,self.plan)
        self.prior["versionCodes"] = ["2"]
        self.bundles[0]["sha256"] = "b"*64
        self.assertRaises(RuntimeError,self.plan)

    def test_permission_delay_only(self):
        fn = Mock(side_effect=[RuntimeError("request billing permission"),None])
        pause = Mock()
        verify_product(fn,pause)
        pause.assert_called_once_with(30)
        fn = Mock(side_effect=RuntimeError("wrong price"))
        self.assertRaises(RuntimeError,verify_product,fn,pause)
        self.assertEqual(fn.call_count,1)


if __name__ == "__main__":
    unittest.main()
