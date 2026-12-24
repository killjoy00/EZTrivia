#!/usr/bin/env python3
"""Read-only Apple app and build verification; only xcodebuild exports/uploads."""
import os, pathlib, time, sys
import jwt, requests

ROOT="https://api.appstoreconnect.apple.com/v1"
APP="6843517985"
BUNDLE="com.rsm.poplegends"
VERSION="1.2"
# The game treats builds up to this one as given away in full, so a build that sells must be newer.
LAST_FREE_BUILD=100093

kid=os.environ["ASC_KEY_ID"]
key=(pathlib.Path.home()/"private_keys"/("AuthKey_"+kid+".p8")).read_text()

def get(path, params=None):
    now=int(time.time())
    token=jwt.encode({"iss":os.environ["ASC_ISSUER_ID"],"iat":now,"exp":now+600,"aud":"appstoreconnect-v1"},key,algorithm="ES256",headers={"kid":kid})
    url=path if path.startswith(ROOT+"/") else ROOT+path
    assert url.startswith(ROOT+"/")
    r=requests.get(url,params=params,headers={"Authorization":"Bearer "+token,"Accept":"application/json"},timeout=45)
    if not r.ok:
        raise RuntimeError("Apple GET "+path.split("?")[0]+": HTTP "+str(r.status_code))
    return r.json()

def rows(path,params=None):
    out=[]
    while path:
        r=get(path,params); out+=r.get("data",[]); path=r.get("links",{}).get("next");params=None
    return out

def attrs(item): return item.get("attributes",{})
apps=rows("/apps",{"filter[bundleId]":BUNDLE,"limit":10})
assert len(apps)==1 and apps[0]["id"]==APP and attrs(apps[0]).get("bundleId")==BUNDLE,"Wrong Apple app"
assert os.environ["POP_VERSION"]==VERSION
print("Verified Pop Legends",APP,BUNDLE,flush=True)

if sys.argv[1]=="allocate":
    builds=rows("/builds",{"filter[app]":APP,"limit":200})
    numbers=[int(attrs(b)["version"]) for b in builds if str(attrs(b).get("version","")).isdigit()]
    number=max([LAST_FREE_BUILD]+numbers)+1
    with open(os.environ["GITHUB_ENV"],"a") as f:f.write("POP_BUILD="+str(number)+"\n")
    print("Allocated exact next numeric build",number,flush=True)
elif sys.argv[1]=="verify":
    number=os.environ["POP_BUILD"]
    for _ in range(45):
        builds=rows("/builds",{"filter[app]":APP,"filter[version]":number,"limit":20})
        for b in builds:
            pre=get("/builds/"+b["id"]+"/preReleaseVersion")["data"]
            if attrs(pre).get("version")!=VERSION or attrs(pre).get("platform")!="IOS":continue
            state=attrs(b).get("processingState")
            print("TestFlight build",number,"processing state",state,flush=True)
            if state=="VALID":
                detail=get("/builds/"+b["id"]+"/buildBetaDetail").get("data",{})
                status=attrs(detail)
                msg=f"VERIFIED TestFlight {VERSION} ({number}), Apple build ID {b['id']}, internal state {status.get('internalBuildState')}, external state {status.get('externalBuildState')}. No store version attachment, metadata changes, review submission or group assignment."
                print(msg,flush=True)
                with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write(msg+"\n")
                sys.exit(0)
            if state in {"FAILED","INVALID"}:raise RuntimeError("Apple rejected build "+number)
        time.sleep(20)
    raise RuntimeError("Upload completed, but Apple processing could not be verified in this run")
else:raise SystemExit("Unexpected mode")
