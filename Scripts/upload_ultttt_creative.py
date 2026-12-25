#!/usr/bin/env python3
"""Upload the two approved creative images to the existing editable en-US 1.0.1.
No delete, replacement, version creation, IAP change or review submission.
"""
import base64, hashlib, json, os, re, sys, time
from pathlib import Path
from urllib.parse import urlparse

APP="6835609349"
BUNDLE="com.killjoy00.ultttt"
from ultttt_identity import is_app_store_name
NAME="Ultimate Tic/Tac/Toe"
CATEGORY="CREATIVE_ASSETS"
TYPES={"PRODUCT_PAGE_HEADER_ASSET":(3840,1646), "APP_STORE_SEARCH_RESULTS_ASSET":(3840,2560)}
READY={"PREPARE_FOR_SUBMISSION","READY_FOR_REVIEW","ACCEPTED","APPROVED"}
REQUEST=Path(".github/ultttt-creative-assets-request.json")

def only(rows,predicate,label):
    candidates=[r for r in rows if predicate(r)]
    if len(candidates)!=1: raise RuntimeError("Expected unique "+label)
    return candidates[0]

def placement_ready(state):
    return state in {"PARENT_PREPARE_FOR_SUBMISSION","PARENT_READY_FOR_REVIEW","ACTIVE"}

def attrs(r):return r["attributes"]
def rel(r,name):return (r.get("relationships",{}).get(name,{}).get("data") or {}).get("id")

def verify_request(r):
    expected={"repository":"killjoy00/Ultttt","bundleID":BUNDLE,"appName":NAME,"version":"1.0.1","locale":"en-US","ownerApproved":True,
              "sourceCommit":"08a454e2c1efc6bedf0edb8851a751c47b9b99b4","sourceRun":48888388475,"sourceArtifact":16578245675}
    if any(r.get(k)!=v for k,v in expected.items()) or r["ownerApproved"] is not True:
        raise RuntimeError("Unapproved creative request")
    if len(r["assets"])!=2 or {x["placementType"]:tuple(x["size"]) for x in r["assets"]}!=TYPES:
        raise RuntimeError("Wrong placement types or dimensions")
    for x in r["assets"]:
        if not re.fullmatch(r"UltimateTTT-AppStore-(Header|Search-Results)\.png",x["filename"]) or not re.fullmatch(r"[0-9a-f]{64}",x["pixelSHA256"]):raise RuntimeError("Wrong approved filename/hash")

def value(obj,*keys):
    for key in keys:
        if key in obj: return obj[key]
    return None

def groups_for(ref,ptype,w,h,size):
    # Runtime catalog: placement policy -> group -> compatible specification.
    specids={x["specId"] for x in ref["imageSpecs"]
        if ptype in x.get("compatiblePlacementTypes",[]) and not x.get("universalAsset",False)
        and ".png" in x.get("fileExtensions",[]) and x["dimensions"]["minWidth"]<=w<=x["dimensions"]["maxWidth"]
        and x["dimensions"]["minHeight"]<=h<=x["dimensions"]["maxHeight"] and size<=x["maxFileSize"]}
    if not specids: raise RuntimeError("No Apple image spec for "+ptype)
    feature=only(ref["features"],lambda x:value(x,"feature","featureId","id")=="APP_STORE_VERSIONS","app version feature")
    policy=only(feature["placementPolicies"],lambda x:value(x,"placementType","type","id")==ptype,"placement policy")
    supported={g for lim in policy["groupLimits"] if lim["maxCount"]>=1 for g in lim["groupIds"]}
    placement=only(ref["placementTypes"],lambda x:value(x,"placementTypeId","placementType","type","id")==ptype,"placement type")
    if CATEGORY not in placement["acceptsAssetCategories"]:raise RuntimeError("Creative category not accepted")
    out={}
    for m in placement["specMappings"]:
        gids=value(m,"groupIds","placementGroupIds","groups")
        if gids is None:
            g=value(m,"groupId","placementGroupId","placementGroup")
            gids=[g] if g else []
        specs=set(value(m,"specs","specIds") or []) & specids
        if specs:
            for g in gids:
                if g in supported:out.setdefault(g,set()).update(specs)
    if not out:raise RuntimeError("No valid placement group for "+ptype)
    # Creative placements normally share a platform-independent group. Never
    # guess between multiple disjoint profiles; only choose when unique.
    if len(out)!=1:
        profiles={p["placementProfileGroupId"]:p for p in ref["placementProfileGroups"]}
        common={g:s for g,s in out.items() if profiles.get(g,{}).get("platform")=="ANY"}
        iphone={g:s for g,s in out.items() if profiles.get(g,{}).get("platform")=="IPHONE_APP_STORE" and profiles.get(g,{}).get("displayClassId")=="DEFAULT"}
        candidates=common or iphone
        if len(candidates)==1:out=candidates
        else:raise RuntimeError("Ambiguous placement groups for "+ptype+": "+str(sorted(out)))
    return next(iter(out.items()))

def self_test():
    import unittest
    class Guards(unittest.TestCase):
        def test_request(self):
            r=json.loads(REQUEST.read_text());verify_request(r)
            for changes in ({"ownerApproved":False},{"version":"1.0"},{"bundleID":"wrong"}):
                with self.assertRaises(RuntimeError):verify_request(dict(r,**changes))
        def test_live_placement_states(self):
            for state in ("PARENT_PREPARE_FOR_SUBMISSION","PARENT_READY_FOR_REVIEW","ACTIVE"):
                self.assertTrue(placement_ready(state))
            for state in ("FAILED","ASSET_PROCESSING","PARENT_APPROVED",None):
                self.assertFalse(placement_ready(state))
        def test_catalog(self):
            p="PRODUCT_PAGE_HEADER_ASSET"
            ref={"imageSpecs":[{"specId":"s","compatiblePlacementTypes":[p],"universalAsset":False,"fileExtensions":[".png"],"dimensions":{"minWidth":3840,"maxWidth":3840,"minHeight":1646,"maxHeight":1646},"maxFileSize":1000000}],"features":[{"featureId":"APP_STORE_VERSIONS","placementPolicies":[{"placementType":p,"groupLimits":[{"groupIds":["g"],"maxCount":1}]}]}],"placementTypes":[{"placementTypeId":p,"acceptsAssetCategories":[CATEGORY],"specMappings":[{"placementGroupId":"g","specs":["s"]}]}]}
            self.assertEqual(groups_for(ref,p,3840,1646,10),("g",{"s"}))
            with self.assertRaises(RuntimeError):groups_for(ref,p,1,1,10)
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Guards)).wasSuccessful():raise SystemExit(1)

def main():
    import jwt, requests
    from PIL import Image
    req=json.loads(REQUEST.read_text());verify_request(req)
    directory=Path(os.environ["CREATIVE_OUT"])
    images=[]
    for plan in req["assets"]:
        p=directory/plan["filename"];raw=p.read_bytes()
        with Image.open(p) as im:
            if im.mode!="RGB" or list(im.size)!=plan["size"] or hashlib.sha256(im.tobytes()).hexdigest()!=plan["pixelSHA256"]:
                raise RuntimeError("Image does not match approved original "+p.name)
        images.append((plan,p,raw))
    raw=os.environ["ASC_KEY_P8"].replace("\r","").strip()
    if "BEGIN PRIVATE KEY" not in raw:
        if "\\n" in raw:raw=raw.replace("\\n","\n")
        else:
            try:
                decoded=base64.b64decode(raw).decode()
                if "BEGIN PRIVATE KEY" in decoded:raw=decoded
            except (ValueError,UnicodeDecodeError):pass
    if "BEGIN PRIVATE KEY" not in raw:
        compact="".join(raw.split())
        raw="-----BEGIN PRIVATE KEY-----\n"+"\n".join(compact[i:i+64] for i in range(0,len(compact),64))+"\n-----END PRIVATE KEY-----\n"
    now=int(time.time());token=jwt.encode({"iss":os.environ["ASC_ISSUER_ID"],"iat":now,"exp":now+1100,"aud":"appstoreconnect-v1"},raw,algorithm="ES256",headers={"kid":os.environ["ASC_KEY_ID"]})
    session=requests.Session();session.headers.update({"Authorization":"Bearer "+token,"Accept":"application/json"})
    def api(method,path,params=None,body=None):
        if method not in ("GET","POST","PATCH"):raise RuntimeError("Unexpected method")
        if method=="POST" and path not in ("/appAssetLibraryImages","/appAssetLibraryPlacements"):raise RuntimeError("Unexpected create path")
        if method=="PATCH" and not re.fullmatch(r"/appAssetLibraryImages/[a-zA-Z0-9-]+",path):raise RuntimeError("Unexpected update path")
        response=session.request(method,"https://api.appstoreconnect.apple.com/v1"+path,params=params,json=body,timeout=60)
        if not response.ok:
            try:errors=[{"code":x.get("code"),"title":x.get("title"),"detail":x.get("detail","")[:240]} for x in response.json().get("errors",[])[:2]]
            except (ValueError,TypeError):errors=[]
            raise RuntimeError("Apple "+method+" "+path.split("/")[1]+" HTTP "+str(response.status_code)+" "+str(errors))
        return response.json() if response.content else {}
    def rows(path,params=None):
        response=api("GET",path,params=params)
        if response.get("links",{}).get("next"):raise RuntimeError("Paginated result; refuse partial inventory")
        return response["data"]
    def data(path):return api("GET",path)["data"]
    only(rows("/apps",{"filter[bundleId]":BUNDLE,"limit":5}),lambda x:x["id"]==APP and is_app_store_name(attrs(x).get("name")) and attrs(x).get("bundleId")==BUNDLE,"exact app")
    version=only(rows(f"/apps/{APP}/appStoreVersions",{"limit":50}),lambda x:attrs(x).get("platform")=="IOS" and attrs(x).get("versionString")=="1.0.1" and attrs(x).get("appStoreState")=="PREPARE_FOR_SUBMISSION","editable 1.0.1")
    loc=only(rows(f"/appStoreVersions/{version['id']}/appStoreVersionLocalizations",{"limit":50}),lambda x:attrs(x).get("locale")=="en-US","en-US draft")
    lid=data(f"/apps/{APP}/assetLibrary")["id"]
    ref=attrs(only(rows("/appAssetLibraryRefData"),lambda x:True,"reference catalog"))
    plans=[]
    for plan,p,binary in images:
        ptype=plan["placementType"]
        group,specs=groups_for(ref,ptype,*plan["size"],len(binary))
        print("Verified placement catalog",ptype,group,sorted(specs),flush=True)
        name=p.stem+" "+plan["pixelSHA256"][:12]
        existing=rows(f"/appAssetLibraries/{lid}/images",{"filter[referenceName]":name,"limit":100})
        if len(existing)>1:raise RuntimeError("Duplicate creative assets; inspect before writes")
        previous=rows(f"/appStoreVersionLocalizations/{loc['id']}/placements",{"filter[placementType]":ptype,"filter[placementGroup]":group,"include":"image","limit":100})
        if previous and (len(previous)!=1 or not existing or rel(previous[0],"image")!=existing[0]["id"]):
            raise RuntimeError("Existing unrelated creative placement; not replacing")
        if existing:
            item=existing[0]
            if attrs(item).get("fileName")!=p.name or attrs(item).get("fileSize")!=len(binary) or attrs(item).get("category")!=CATEGORY:
                raise RuntimeError("Existing image identity mismatch")
            if attrs(item).get("state") not in READY|{"UPLOAD_COMPLETE"}:
                raise RuntimeError("Existing image needs inspection before retry")
        plans.append((plan,p,binary,name,group,specs,existing,previous))
    # All dimensions, placements, and identities validated before first mutation.
    evidence=[]
    for plan,p,binary,name,group,specs,existing,previous in plans:
        ptype=plan["placementType"]
        if existing:
            item=existing[0]
        else:
            item=api("POST","/appAssetLibraryImages",body={"data":{"type":"appAssetLibraryImages","attributes":{"fileName":p.name,"fileSize":len(binary),"category":CATEGORY,"referenceName":name},"relationships":{"assetLibrary":{"data":{"type":"appAssetLibraries","id":lid}}}}})["data"]
            ops=attrs(item).get("uploadOperations",[])
            ranges=sorted((int(x["offset"]),int(x["length"])) for x in ops)
            total=0
            for offset,length in ranges:
                if offset!=total or length<=0 or offset+length>len(binary):raise RuntimeError("Invalid Apple byte ranges")
                total+=length
            if not ops or total!=len(binary):raise RuntimeError("Incomplete Apple upload operations")
            for op in ops:
                u=urlparse(op["url"])
                if u.scheme!="https" or not u.hostname or u.username or u.password or op["method"]!="PUT":raise RuntimeError("Unsafe Apple upload operation")
                offset,length=int(op["offset"]),int(op["length"])
                headers={x["name"]:x["value"] for x in op.get("requestHeaders",[])}
                # Separate unauthenticated client; never leak ASC bearer token.
                response=requests.put(op["url"],data=binary[offset:offset+length],headers=headers,timeout=120,allow_redirects=False)
                if response.status_code>=300:raise RuntimeError("Apple byte upload HTTP "+str(response.status_code))
            api("PATCH","/appAssetLibraryImages/"+item["id"],body={"data":{"type":"appAssetLibraryImages","id":item["id"],"attributes":{"uploaded":True}}})
            print("Committed",p.name,flush=True)
        for _ in range(24):
            item=data("/appAssetLibraryImages/"+item["id"])
            state=attrs(item).get("state")
            if state in READY:break
            if state in ("FAILED","REJECTED","ARCHIVED"):raise RuntimeError("Creative processing failed "+p.name+" "+str(state))
            time.sleep(5)
        else:raise RuntimeError("Apple still processing "+p.name)
        if attrs(item).get("specId") not in specs:raise RuntimeError("Apple matched unexpected spec "+p.name)
        img=attrs(item).get("imageAsset",{})
        if [img.get("width"),img.get("height")]!=plan["size"]:raise RuntimeError("Apple processed size mismatch")
        if previous:
            placement=previous[0]
        else:
            placement=api("POST","/appAssetLibraryPlacements",body={"data":{"type":"appAssetLibraryPlacements","attributes":{"placementType":ptype,"placementGroup":group},"relationships":{"image":{"data":{"type":"appAssetLibraryImages","id":item["id"]}},"appStoreVersionLocalization":{"data":{"type":"appStoreVersionLocalizations","id":loc["id"]}}}}})["data"]
        after=only(rows(f"/appStoreVersionLocalizations/{loc['id']}/placements",{"filter[placementType]":ptype,"filter[placementGroup]":group,"include":"image","limit":100}),lambda x:x["id"]==placement["id"] and rel(x,"image")==item["id"] and attrs(x).get("placementType")==ptype and attrs(x).get("placementGroup")==group,"placed original")
        # The live 4.5 API returned ACTIVE after the exact placement was
        # created on the verified editable draft (run 49449815264).
        # This is the placement's status, not evidence of public release.
        if not placement_ready(attrs(after).get("state")):
            raise RuntimeError("Unexpected placement state "+str(attrs(after).get("state")))
        row={"file":p.name,"dimensions":plan["size"],"pixelSHA256":plan["pixelSHA256"],"fileSHA256":hashlib.sha256(binary).hexdigest(),"imageState":attrs(item)["state"],"placementType":ptype,"placementState":attrs(after)["state"]}
        evidence.append(row);print("VERIFIED CREATIVE",json.dumps(row),flush=True)
    (directory/"verified-placements.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print("SUCCESS: both originals processed and placed on iOS 1.0.1. No review submission.")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:self_test()
    elif not sys.argv[1:]:main()
    else:raise SystemExit("Unexpected arguments")
