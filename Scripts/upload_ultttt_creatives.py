"""Upload only the two approved creative placements to the existing editable UTTT iOS version.
Apple's Asset Library replaces the old screenshot-set endpoints for these new slots.
No deletion, replacement, review submission, publication, or unrelated changes.
"""
import base64, hashlib, json, os, re, sys, time
from pathlib import Path
from urllib.parse import urlparse

REQUEST = Path(".github/ultttt-creative-assets-request.json")
APP = "6835609349"
BUNDLE = "com.killjoy00.ultttt"
NAME = "Ultimate Tic/Tac/Toe"
KINDS = {"PRODUCT_PAGE_HEADER_ASSET": ("UltimateTTT-AppStore-Header.png", 3840, 1646),
         "APP_STORE_SEARCH_RESULTS_ASSET": ("UltimateTTT-AppStore-Search-Results.png", 3840, 2560)}
CATEGORY = "CREATIVE_ASSETS"
PREPARED = {"PREPARE_FOR_SUBMISSION", "APPROVED"}

def require(condition, message):
    if not condition: raise RuntimeError(message)

def check_request(r):
    require(all(r.get(k)==v for k,v in {
        "repository":"killjoy00/Ultttt","appID":APP,"bundleID":BUNDLE,"appName":NAME,
        "version":"1.0.1","locale":"en-US","ownerApproved":True,"mode":"apply",
        "sourceArtifact":16578245675,"sourceRun":48888388475,
        "sourceSHA256":"f14e75dc8699bca06493824107093f80c2f2b17e8505fed91a3fe9131cf613a8"
    }.items()) and r["ownerApproved"] is True, "Wrong or unapproved request")
    require(len(r["assets"])==2 and {a["placement"]:(a["file"],a["width"],a["height"]) for a in r["assets"]}==KINDS, "Unapproved artwork")
    return r

def attrs(row): return row.get("attributes",{})
def related(row,key): return (row.get("relationships",{}).get(key,{}).get("data") or {}).get("id")
def unique(rows,pred,label):
    found=[row for row in rows if pred(row)]
    require(len(found)==1,"Expected unique "+label)
    return found[0]
def get_name(x, keys):
    for key in keys:
        if isinstance(x.get(key),str): return x[key]
    return None

def choices(catalog, kind, width, height, size):
    # Runtime reference data is authoritative. Only select exact compatible PNG specs.
    specs=set()
    for s in catalog["imageSpecs"]:
        d=s.get("dimensions",{})
        if (kind in s.get("compatiblePlacementTypes",[]) and
            d.get("minWidth",width+1)<=width<=d.get("maxWidth",-1) and
            d.get("minHeight",height+1)<=height<=d.get("maxHeight",-1) and
            "image/png" in s.get("mimeTypes",[]) and size<=s.get("maxFileSize",0)):
            specs.add(s["specId"])
    require(specs,"Apple did not report a compatible PNG specification for "+kind)
    t=unique(catalog["placementTypes"],lambda p:p.get("placementTypeId")==kind,"placement type "+kind)
    require(CATEGORY in t.get("acceptsAssetCategories",[]),"Wrong asset category")
    feature=unique(catalog["features"],lambda p:p.get("featureId")=="APP_STORE_VERSIONS","App Store version feature")
    policy=unique(feature["placementPolicies"],lambda p:p.get("placementType")==kind,"placement policy "+kind)
    permitted=set()
    for limit in policy.get("groupLimits",[]):
        if limit.get("maxCount",0)>0:
            permitted.update(limit.get("groupIds",[]))
    candidates={}
    for mapping in t.get("specMappings",[]):
        group=mapping.get("placementGroupId")
        ids={v if isinstance(v,str) else v.get("specId") for v in mapping.get("specs",[])}
        if group in permitted and specs & ids:
            candidates[group]=specs & ids
    require(candidates,"No valid placement groups for "+kind)
    # These placements are one creative per slot. If there is more than one
    # compatible group, use the universal group or exact iOS group, never guess.
    if len(candidates)>1:
        profiles={p["placementProfileGroupId"]:p for p in catalog["placementProfileGroups"]}
        common={g:s for g,s in candidates.items() if profiles.get(g,{}).get("platform")=="ANY"}
        ios={g:s for g,s in candidates.items() if profiles.get(g,{}).get("platform")=="IPHONE_APP_STORE" and profiles.get(g,{}).get("displayClassId")=="DEFAULT"}
        candidates=common or ios or candidates
    require(len(candidates)==1,"Ambiguous groups for "+kind+": "+str(sorted(candidates)))
    return next(iter(candidates.items()))

def test():
    r=check_request(json.loads(REQUEST.read_text()))
    bad=dict(r,version="1.0")
    try:check_request(bad)
    except RuntimeError:pass
    else:raise RuntimeError("Version guard failed")
    k="PRODUCT_PAGE_HEADER_ASSET"
    c={"imageSpecs":[{"specId":"test","dimensions":{"minWidth":3840,"maxWidth":3840,"minHeight":1646,"maxHeight":1646},"compatiblePlacementTypes":[k],"mimeTypes":["image/png"],"maxFileSize":999999}],
       "placementTypes":[{"placementTypeId":k,"acceptsAssetCategories":[CATEGORY],"specMappings":[{"placementGroupId":"UNIVERSAL","specs":["test"]}]}],
       "features":[{"featureId":"APP_STORE_VERSIONS","placementPolicies":[{"placementType":k,"groupLimits":[{"groupIds":["UNIVERSAL"],"maxCount":1}]}]}]}
    require(choices(c,k,3840,1646,100)==("UNIVERSAL",{"test"}),"Catalog mapping test")
    for w,h,n in [(3840,2560,100),(3840,1646,1000000)]:
        try:choices(c,k,w,h,n)
        except RuntimeError:pass
        else:raise RuntimeError("Image spec guard failed")
    print("Request, version, catalog, dimension and size guards passed.")

def main():
    r=check_request(json.loads(REQUEST.read_text()))
    from PIL import Image
    import jwt, requests
    source=Path(os.environ["CREATIVE_DIR"])
    files={}
    for a in r["assets"]:
        p=source/a["file"];data=p.read_bytes()
        with Image.open(p) as im:
            require(im.format=="PNG" and im.mode=="RGB" and im.size==(a["width"],a["height"]),"Unexpected image")
        files[a["placement"]]=(a,p,data,hashlib.sha256(data).hexdigest())
    raw=os.environ["ASC_KEY_P8"].replace("\r","").strip()
    if "BEGIN PRIVATE KEY" not in raw:
        if "\\n" in raw: raw=raw.replace("\\n","\n")
        else:
            try:
                d=base64.b64decode(raw).decode()
                if "BEGIN PRIVATE KEY" in d:raw=d
            except (ValueError,UnicodeDecodeError):pass
    if "BEGIN PRIVATE KEY" not in raw:
        s="".join(raw.split())
        raw="-----BEGIN PRIVATE KEY-----\n"+"\n".join(s[i:i+64] for i in range(0,len(s),64))+"\n-----END PRIVATE KEY-----\n"
    token=jwt.encode({"iss":os.environ["ASC_ISSUER_ID"],"iat":int(time.time()),"exp":int(time.time())+1100,"aud":"appstoreconnect-v1"},raw,algorithm="ES256",headers={"kid":os.environ["ASC_KEY_ID"]})
    session=requests.Session();session.headers.update({"Authorization":"Bearer "+token,"Accept":"application/json"})
    root="https://api.appstoreconnect.apple.com/v1"
    def call(method,path,body=None,params=None):
        require(method in ("GET","POST","PATCH"),"Unexpected HTTP operation")
        if method=="POST":require(path in ("/appAssetLibraryImages","/appAssetLibraryPlacements"),"Unapproved POST")
        if method=="PATCH":require(re.fullmatch(r"/appAssetLibraryImages/[A-Za-z0-9-]+",path) is not None and body["data"]["attributes"]=={"uploaded":True},"Unapproved PATCH")
        resp=session.request(method,root+path,json=body,params=params,timeout=45)
        if not resp.ok:
            try: errors=[(x.get("code"),x.get("title"),x.get("detail","")[:220]) for x in resp.json().get("errors",[])[:2]]
            except ValueError:errors=[]
            raise RuntimeError(f"Apple {method} {path.split('/')[1]} HTTP {resp.status_code}: {errors}")
        return resp.json() if resp.content else {}
    def rows(path,params=None):
        response=call("GET",path,params=params)
        require(not response.get("links",{}).get("next"),"Unexpected pagination; no changes")
        return response["data"]
    app=unique(rows("/apps",{"filter[bundleId]":BUNDLE,"limit":5}),lambda x:x["id"]==APP and attrs(x).get("name")==NAME and attrs(x).get("bundleId")==BUNDLE,"UTTT app")
    v=unique(rows(f"/apps/{APP}/appStoreVersions",{"limit":50}),lambda x:attrs(x).get("platform")=="IOS" and attrs(x).get("versionString")=="1.0.1" and (attrs(x).get("appStoreState") or attrs(x).get("appVersionState"))=="PREPARE_FOR_SUBMISSION","editable iOS 1.0.1")
    loc=unique(rows(f"/appStoreVersions/{v['id']}/appStoreVersionLocalizations",{"limit":50}),lambda x:attrs(x).get("locale")=="en-US","English US localization")
    library=call("GET",f"/apps/{APP}/assetLibrary")["data"]
    require(library.get("type")=="appAssetLibraries","No asset library")
    catalog=unique(rows("/appAssetLibraryRefData"),lambda x:x.get("type")=="appAssetLibraryRefData","asset library ref data")["attributes"]
    locpath=f"/appStoreVersionLocalizations/{loc['id']}/placements"
    old=rows(locpath,{"limit":200,"include":"image"})
    def placement(kind):return [x for x in old if attrs(x).get("placementType")==kind]
    def image_record(i):return call("GET","/appAssetLibraryImages/"+i)["data"]
    plans=[]
    for kind,(a,p,data,digest) in files.items():
        group,specs=choices(catalog,kind,a["width"],a["height"],len(data))
        name="UTTT "+("Header" if kind=="PRODUCT_PAGE_HEADER_ASSET" else "Search Results")+" "+digest[:16]
        prior=placement(kind)
        require(len(prior)<=1,"Existing placements need inspection")
        asset=None
        if prior:
            ident=related(prior[0],"image")
            require(ident is not None,"Existing video placement: preserve it")
            asset=image_record(ident)
            require(attrs(asset).get("referenceName")==name and attrs(prior[0]).get("placementGroup")==group,"Different existing artwork: preserve it")
        else:
            found=rows(f"/appAssetLibraries/{library['id']}/images",{"filter[referenceName]":name,"limit":50})
            exact=[x for x in found if attrs(x).get("referenceName")==name]
            require(len(exact)<=1,"Duplicate existing image")
            if exact: asset=exact[0]
        if asset:
            require(attrs(asset).get("category")==CATEGORY and attrs(asset).get("fileSize")==len(data),"Existing asset mismatch")
            require(attrs(asset).get("state") in PREPARED|{"UPLOAD_COMPLETE"},"Existing asset not reusable; preserve it")
        plans.append((kind,a,p,data,digest,group,specs,name,asset,prior))
        print("PRECHECK",kind,group,sorted(specs),name,flush=True)
    # No mutations before both placements and files pass the above preflight.
    for kind,a,p,data,digest,group,specs,name,asset,prior in plans:
        if not asset:
            item=call("POST","/appAssetLibraryImages",{"data":{"type":"appAssetLibraryImages","attributes":{"fileName":p.name,"fileSize":len(data),"category":CATEGORY,"referenceName":name},"relationships":{"assetLibrary":{"data":{"type":"appAssetLibraries","id":library["id"]}}}}})["data"]
            iid=item["id"]; ops=attrs(item).get("uploadOperations") or []
            require(ops,"No Apple upload operations")
            ranges=sorted((int(o["offset"]),int(o["length"])) for o in ops)
            end=0
            for off,length in ranges:
                require(off==end and length>0 and off+length<=len(data),"Invalid byte ranges")
                end=off+length
            require(end==len(data),"Incomplete byte range")
            for op in ops:
                url=urlparse(op["url"])
                require(url.scheme=="https" and url.hostname and url.hostname.endswith(".apple.com") and not url.username and not url.password,"Unexpected Apple upload destination")
                off,length=int(op["offset"]),int(op["length"])
                h={x["name"]:x["value"] for x in op.get("requestHeaders",[])}
                response=requests.request(op["method"],op["url"],headers=h,data=data[off:off+length],timeout=90,allow_redirects=False)
                require(response.ok,"Apple byte upload HTTP "+str(response.status_code))
            call("PATCH","/appAssetLibraryImages/"+iid,{"data":{"type":"appAssetLibraryImages","id":iid,"attributes":{"uploaded":True}}})
            print("COMMITTED",kind,digest,flush=True)
        else:iid=asset["id"]
        for i in range(30):
            current=image_record(iid); at=attrs(current)
            if at.get("state") in PREPARED:break
            require(at.get("state")=="UPLOAD_COMPLETE","Asset processing state "+str(at.get("state")))
            time.sleep(4)
        else:raise RuntimeError("Asset still processing; no duplicate reservations")
        require(at.get("specId") in specs,"Apple matched an unexpected image spec")
        image=at.get("imageAsset") or {}
        require(image.get("width")==a["width"] and image.get("height")==a["height"],"Apple image dimensions mismatch")
        print("VERIFIED_LIBRARY",kind,at["state"],a["width"],a["height"],digest,flush=True)
        if not prior:
            # Fresh readback immediately before write; never replace other artwork.
            current=rows(locpath,{"filter[placementType]":kind,"limit":50,"include":"image"})
            require(not current,"Another placement appeared; preserving it")
            created=call("POST","/appAssetLibraryPlacements",{"data":{"type":"appAssetLibraryPlacements","attributes":{"placementType":kind,"placementGroup":group},"relationships":{"image":{"data":{"type":"appAssetLibraryImages","id":iid}},"appStoreVersionLocalization":{"data":{"type":"appStoreVersionLocalizations","id":loc["id"]}}}}})["data"]
            pid=created["id"]
        else:pid=prior[0]["id"]
        final=rows(locpath,{"filter[placementType]":kind,"include":"image","limit":50})
        placed=unique(final,lambda x:x["id"]==pid and related(x,"image")==iid,"saved placement "+kind)
        require(attrs(placed).get("placementType")==kind and attrs(placed).get("placementGroup")==group and attrs(placed).get("state") in {"PARENT_PREPARE_FOR_SUBMISSION","PARENT_READY_FOR_REVIEW"},"Placement not ready")
        print("VERIFIED_PLACEMENT",kind,attrs(placed)["state"],flush=True)
    print("SUCCESS: both creative assets saved on the iOS 1.0.1 en-US draft. No review submission, publication, or screenshot changes.")
if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:test()
    elif not sys.argv[1:]:main()
    else:raise SystemExit("Unexpected arguments")
