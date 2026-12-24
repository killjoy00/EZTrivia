import os
import unittest
from pathlib import Path

os.chdir(Path(__file__).resolve().parent.parent)
import poplegends_store_images as s


class StoreImages(unittest.TestCase):
    def test_files_match_the_request(self):
        s.check_files()

    def test_only_recognized_screenshots_are_replaced(self):
        new = s.shot_name("phone", "01-aim")[0]
        keep, remove = s.plan_shots("phone", ["poplegends-phone-v017-01-welcome.png", "IMG_0211.png", new,
                                              "poplegends-phone-v11-02-guardians-00000000.jpg"])
        self.assertEqual(keep, ["IMG_0211.png"])
        self.assertEqual(remove, ["poplegends-phone-v017-01-welcome.png", "poplegends-phone-v11-02-guardians-00000000.jpg"])

    def test_live_file_names_are_recognized(self):
        for name in ("poplegends-phone-v017-07-popocalypse.png", "poplegends-tablet-v017-03-shooting.png"):
            self.assertTrue(s.OLD_SHOT.fullmatch(name))
        self.assertFalse(s.OLD_SHOT.fullmatch("06homedark.png"))


if __name__ == "__main__":
    unittest.main()
