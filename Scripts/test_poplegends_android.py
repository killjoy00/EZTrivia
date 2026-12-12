import copy
import pathlib
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from poplegends_android import EXPECTED, validate_request, version_gradle, verify_manifest, verify_assets, require_empty_history

class FirstUploadTests(unittest.TestCase):
    def test_request(self):
        self.assertEqual(validate_request(EXPECTED.copy()), EXPECTED)
        for change in ({"track": "production"}, {"version_code": True}, {"package": "com.example.other"}, {"target": "production"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_request({**EXPECTED, **change})

    def test_empty_play_history(self):
        require_empty_history({}, {"tracks": [{"track": "internal"}, {"track": "production", "releases": []}]}, {})
        for bundles, tracks, apks in [
            ({"bundles": [{"versionCode": 1}]}, {"tracks": []}, {}),
            ({}, {"tracks": [{"track": "internal", "releases": [{"status": "draft"}]}]}, {}),
            ({}, {"tracks": []}, {"apks": [{"versionCode": 1}]}),
            ({}, {}, {}),
        ]:
            with self.assertRaises(ValueError):
                require_empty_history(bundles, tracks, apks)

    def test_gradle(self):
        src = 'applicationId "com.rsm.poplegends"\n versionCode 2\n versionName "1.0"\n'
        out = version_gradle(src, EXPECTED)
        self.assertIn("versionCode 1", out)
        self.assertIn('versionName "0.27.0"', out)
        with self.assertRaises(ValueError):
            version_gradle(src.replace("com.rsm.poplegends", "com.example"), EXPECTED)

    def test_manifest(self):
        src = '''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.rsm.poplegends" android:versionCode="1" android:versionName="0.27.0"><uses-sdk android:targetSdkVersion="36"/><uses-permission android:name="android.permission.INTERNET"/><application><activity android:name="com.rsm.poplegends.MainActivity" android:screenOrientation="portrait"/></application></manifest>'''
        verify_manifest(ET.fromstring(src), EXPECTED)
        for value in ("1", "0x1", "0x00000001"):
            verify_manifest(ET.fromstring(src.replace("portrait", value)), EXPECTED)
        for invalid in (src.replace("portrait", "0"), src.replace("portrait", "2"), src.replace("portrait", "0x2"), src.replace(' android:screenOrientation="portrait"', ""), src.replace('Version="36"', 'Version="35"'), src.replace("INTERNET", "CAMERA"), src.replace("portrait", "landscape"), src.replace("<application>", '<application android:debuggable="true">')):
            with self.assertRaises(ValueError):
                verify_manifest(ET.fromstring(invalid), EXPECTED)

    def test_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            for i in range(50):
                (dist / str(i)).write_bytes(str(i).encode())
            (dist / "commerce.mjs").write_bytes(b"configured=false;adsConfigured=false")
            bundle = root / "aab"
            with zipfile.ZipFile(bundle, "w") as z:
                for p in dist.iterdir():
                    z.write(p, "base/assets/public/" + p.name)
            with zipfile.ZipFile(bundle) as z:
                verify_assets(z, dist)
                (dist / "0").write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    verify_assets(z, dist)
