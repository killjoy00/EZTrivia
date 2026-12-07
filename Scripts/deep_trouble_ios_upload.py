#!/usr/bin/env python3
"""One exact, owner-authorized TestFlight upload. Never submit an App Store version."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import sys
import time
import zipfile

from deep_trouble_build import BUNDLE, SKU, VERSION, LIVE_ORIGIN, preflight, runtime_config
from portfolio_apple_status import api, token, collect

PIN = Path(".github/deep-trouble-ios-upload-request.json")
BUILD = "100501"
SOURCE = "a9526507f4973df9bbf05403f621b1e6c6197a83"
BACKEND = "9c96c9aed6e194f35afeb1a15c9f63a98c085680"
ARTIFACT = "deep-trouble-ios-signed-candidate-100501"
RUN = 47717713729
ARTIFACT_ID = 16015298811
ZIP_DIGEST = "4658646fd82e0659faddbf2f836ad7e0c6fa7b56a43d9b5245c20064c46cea42"

def request():
    p = json.loads(PIN.read_text())
    assert p == dict(target="testflight-upload-only", bundle=BUNDLE, sku=SKU,
                     version=VERSION, build=BUILD, source_sha=SOURCE, backend_sha=BACKEND,
                     origin=LIVE_ORIGIN, build_run=RUN, artifact_id=ARTIFACT_ID,
                     artifact_name=ARTIFACT, artifact_zip_sha256=ZIP_DIGEST,
                     gameplay_qa_run=47717933821)
    return p

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verify_candidate(folder, dist=None):
    p = request()
    folder = Path(folder)
    r = json.loads((folder / "build-receipt.json").read_text())
    expected = dict(source_sha=SOURCE, identity=BUNDLE, version=VERSION, build=BUILD,
                    platform="ios", network_mode="online", target="build-only", store_upload=False,
                    version_state="apple_get_verified_not_reserved", origin=LIVE_ORIGIN,
                    backend_sha=BACKEND, artifact="deep-trouble.ipa")
    assert all(r.get(k) == v for k,v in expected.items())
    ipa = folder / "deep-trouble.ipa"
    assert r["bytes"] == ipa.stat().st_size and r["sha256"] == digest(ipa)
    with zipfile.ZipFile(ipa) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist",n)]
        assert len(names) == 1
        prefix = names[0].removesuffix("Info.plist")
        info = plistlib.loads(z.read(names[0]))
        assert info["CFBundleIdentifier"] == BUNDLE
        assert info["CFBundleShortVersionString"] == VERSION and info["CFBundleVersion"] == BUILD
        assert info["CFBundleSupportedPlatforms"] == ["iPhoneOS"]
        assert prefix+"_CodeSignature/CodeResources" in z.namelist()
        assert prefix+"embedded.mobileprovision" in z.namelist()
        assert z.read(prefix+"public/runtime-config.js") == runtime_config({"network_mode":"online","origin":LIVE_ORIGIN})
        if dist:
            dist = Path(dist)
            assets = {str(f.relative_to(dist)):f for f in dist.rglob("*") if f.is_file()}
            assert {"index.html","app.js","scene.js","match.mjs","runtime-config.js"} <= set(assets)
            bundled = {n.removeprefix(prefix+"public/") for n in z.namelist()
                       if n.startswith(prefix+"public/") and not n.endswith("/")}
            # Compare every shipped source asset, allowing only generated Capacitor bridge files.
            assert set(assets) <= bundled
            for name,f in assets.items():
                assert z.read(prefix+"public/"+name)==f.read_bytes(), "Packaged asset mismatch: "+name
    print("Exact signed 1.0 (100501) candidate and online runtime verified, source asset parity: "+str(bool(dist)))

def verify_upload_output(path, code):
    # altool has historically returned zero even on failed delivery. Fail closed on JSON.
    if int(code) != 0:
        raise SystemExit("Apple upload command failed")
    try:
        d=json.loads(Path(path).read_text())
        assert isinstance(d,dict)
        for key in ("product-errors","productErrors","errors","error"):
            assert not d.get(key)
        msg = d.get("success-message") or d.get("successMessage")
        assert isinstance(msg,str) and (("no errors" in msg.lower() and "upload" in msg.lower())
                                         or "upload succeeded" in msg.lower()
                                         or "successfully uploaded" in msg.lower())
    except (ValueError,AssertionError):
        raise SystemExit("Apple upload did not return an unambiguous success receipt; do not retry blindly") from None
    print("Apple binary delivery returned a verified success response.")

def readback():
    # GET-only read-back; do not select, submit or distribute to new groups.
    for i in range(7):
        doc=collect(BUNDLE,api(token()))
        if doc.get("result") == "ok":
            hit=[b for b in doc["builds"] if b["version"] == VERSION and b["build"] == BUILD]
            if len(hit)==1:
                b=hit[0]
                receipt={"bundle":BUNDLE,"version":VERSION,"build":BUILD,"upload_accepted":True,
                         "source_sha":SOURCE,"backend_sha":BACKEND,"provider_build_visible":True,
                         "processing":b["processing"],"internal":b["internal"],"external":b["external"],
                         "expired":b["expired"],"public_review_submitted":False}
                print(json.dumps(receipt))
                Path(os.environ["RUNNER_TEMP"],"deep-trouble-upload-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
                if b["processing"] in ("INVALID","FAILED") or b["expired"]:
                    raise SystemExit("Apple reports invalid, failed or expired build")
                return
        if i<6:
            time.sleep(15)
    receipt={"bundle":BUNDLE,"version":VERSION,"build":BUILD,"upload_accepted":True,
             "source_sha":SOURCE,"backend_sha":BACKEND,"provider_build_visible":False,
             "processing":"not_yet_observed","public_review_submitted":False}
    Path(os.environ["RUNNER_TEMP"],"deep-trouble-upload-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt))

if __name__=="__main__":
    cmd=sys.argv[1]
    if cmd=="request":
        request()
    elif cmd=="verify":
        verify_candidate(*sys.argv[2:])
    elif cmd=="preflight":
        request()
        assert os.environ["BUILD_NUMBER"]==BUILD
        preflight()
    elif cmd=="upload-result":
        verify_upload_output(*sys.argv[2:])
    elif cmd=="readback":
        readback()
    else:
        raise SystemExit("Unknown command")
