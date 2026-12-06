#!/usr/bin/env python3
"""Only edit the owner-authorized Pop Legends iOS 1.0 draft. Never submit or publish."""
import base64, hashlib, io, json, os, pathlib, re, sys, time
from urllib.parse import urlencode
import jwt, requests
from PIL import Image

ROOT="https://api.appstoreconnect.apple.com/v1"
APP="6843517985"
BUNDLE="com.rsm.poplegends"
VERSION="1.0"
config=json.loads(pathlib.Path("poplegends/docs/app-store/en-US.json").read_text())
assert (config["appStoreId"],config["bundleID"],config["version"],config["locale"])==(APP,BUNDLE,VERSION,"en-US")
for key,limit in {"appName":30,"subtitle":30,"description":4000,"keywords":100,"promotionalText":170}.items():
    assert 0<len(config[key].encode())<=limit,key
raw=os.environ["ASC_KEY_P8"].replace("\r","").strip()
if "BEGIN PRIVATE KEY" not in raw:
    raw=raw.replace("\\n","\n")
if "BEGIN PRIVATE KEY" not in raw:
    try:
        decoded=base64.b64decode(raw,validate=True).decode()
        if "BEGIN PRIVATE KEY" in decoded: raw=decoded
    except (ValueError,UnicodeDecodeError): pass
if "BEGIN PRIVATE KEY" not in raw:
    body=re.sub(r"\s+","",raw)
    raw="-----BEGIN PRIVATE KEY-----\n"+"\n".join(body[i:i+64] for i in range(0,len(body),64))+"\n-----END PRIVATE KEY-----\n"
def token():
    now=int(time.time())
    return jwt.encode({"iss":os.environ["ASC_ISSUER_ID"],"iat":now,"exp":now+600,"aud":"appstoreconnect-v1"},raw,algorithm="ES256",headers={"kid":os.environ["ASC_KEY_ID"]})
def api(method,path,body=None,params=None):
    url=path if path.startswith(ROOT+"/") else ROOT+path
    r=requests.request(method,url,params=params,json=body,headers={"Authorization":"Bearer "+token(),"Accept":"application/json"},timeout=60)
    if not r.ok:
        try: codes="; ".join(str(e.get("code",""))+": "+str(e.get("title","")) for e in r.json().get("errors",[])[:3])
        except Exception: codes="unknown"
        raise RuntimeError(f"Apple {method} {path.split('?')[0]}: HTTP {r.status_code} {codes}")
    return r.json() if r.content else {}
def data(path,params=None): return api("GET",path,params=params).get("data")
def rows(path,params=None):
    out=[]
    while path:
        r=api("GET",path,params=params);out+=r.get("data",[]);path=r.get("links",{}).get("next");params=None
    return out
def attr(item):return item.get("attributes",{})
def rel(kind,id):return {"data":{"type":kind,"id":id}}
def patch(kind,item,values=None,relationships=None):
    payload={"type":kind,"id":item["id"]}
    if values:
        changed={k:v for k,v in values.items() if attr(item).get(k)!=v}
        if changed:payload["attributes"]=changed
    if relationships:payload["relationships"]=relationships
    if len(payload)>2:api("PATCH","/"+kind+"/"+item["id"],{"data":payload})
    result=data("/"+kind+"/"+item["id"])
    if values:
        assert all(attr(result).get(k)==v for k,v in values.items()),"Readback mismatch: "+kind
    print("Verified",kind,sorted((values or {}).keys()),flush=True)
    return result
def create(kind,values,relationships):
    return api("POST","/"+kind,{"data":{"type":kind,"attributes":values,"relationships":relationships}})["data"]
def identity():
    items=rows("/apps",{"filter[bundleId]":BUNDLE,"limit":10})
    assert len(items)==1 and items[0]["id"]==APP and attr(items[0]).get("bundleId")==BUNDLE,"Wrong app identity"
    print("Verified exact Pop Legends app and bundle",flush=True)
    return items[0]
def draft():
    versions=rows(f"/apps/{APP}/appStoreVersions",{"limit":100})
    found=[v for v in versions if attr(v).get("platform")=="IOS" and attr(v).get("versionString")==VERSION]
    assert len(found)==1,"Owner-created iOS 1.0 draft required"
    v=found[0]
    assert attr(v).get("appStoreState") in {"PREPARE_FOR_SUBMISSION","DEVELOPER_REJECTED","REJECTED","METADATA_REJECTED","INVALID_BINARY"},"Version is not editable"
    return v
def localize(kind,relationship,parent,values):
    entries=rows("/"+parent["type"]+"/"+parent["id"]+"/"+kind,{"limit":100})
    en=next((e for e in entries if attr(e).get("locale")=="en-US"),None)
    if not en:en=create(kind,{"locale":"en-US",**values},{relationship:rel(parent["type"],parent["id"])})
    return patch(kind,en,values)
def safe_stage(name,fn):
    try:fn();print("COMPLETE",name,flush=True);return True
    except Exception as exc:print("::warning::"+name+" incomplete: "+str(exc)[:300],flush=True);return False

identity()
if sys.argv[1]=="preflight":
    draft();sys.exit(0)
v=draft()
if sys.argv[1]=="metadata":
    infos=rows(f"/apps/{APP}/appInfos",{"limit":20})
    info=next((i for i in infos if attr(i).get("appStoreState") in {"PREPARE_FOR_SUBMISSION","DEVELOPER_REJECTED","REJECTED","METADATA_REJECTED","INVALID_BINARY"}),None)
    if info is None and len(infos)==1:info=infos[0]
    assert info is not None,"No editable app info"
    safe_stage("name, subtitle and policy URL",lambda:localize("appInfoLocalizations","appInfo",info,{"name":config["appName"],"subtitle":config["subtitle"],"privacyPolicyUrl":config["privacyPolicyUrl"]}))
    safe_stage("description, keywords and URLs",lambda:localize("appStoreVersionLocalizations","appStoreVersion",v,{k:config[k] for k in ["description","keywords","promotionalText","supportUrl","marketingUrl"]}))
    def categories():
        links={"primaryCategory":rel("appCategories","GAMES"),"primarySubcategoryOne":rel("appCategories","GAMES_PUZZLE"),"primarySubcategoryTwo":rel("appCategories","GAMES_ACTION")}
        for r in links.values():data("/appCategories/"+r["data"]["id"])
        patch("appInfos",info,relationships=links)
        for key,r in links.items():assert data("/appInfos/"+info["id"]+"/relationships/"+key)["id"]==r["data"]["id"]
    safe_stage("Games / Puzzle / Action categories",categories)
    def age():
        dec=data("/appInfos/"+info["id"]+"/ageRatingDeclaration")
        values={"advertising":False,"parentalControls":False,"ageAssurance":False,"unrestrictedWebAccess":False,"userGeneratedContent":False,"socialMedia":False,"messagingAndChat":False,"healthOrWellnessTopics":False,"gambling":False,"lootBox":False,"alcoholTobaccoOrDrugUseOrReferences":"NONE","contests":"NONE","gamblingSimulated":"NONE","gunsOrOtherWeapons":"NONE","medicalOrTreatmentInformation":"NONE","profanityOrCrudeHumor":"NONE","sexualContentGraphicAndNudity":"NONE","sexualContentOrNudity":"NONE","horrorOrFearThemes":"NONE","matureOrSuggestiveThemes":"NONE","violenceCartoonOrFantasy":"INFREQUENT_OR_MILD","violenceRealistic":"NONE","violenceRealisticProlongedGraphicOrSadistic":"NONE"}
        patch("ageRatingDeclarations",dec,values)
        print("Apple computed rating:",attr(data("/appInfos/"+info["id"])).get("appStoreAgeRating"))
    safe_stage("content and age-rating questionnaire",age)
    def review():
        d=data("/appStoreVersions/"+v["id"]+"/appStoreReviewDetail")
        if d:patch("appStoreReviewDetails",d,{"demoAccountRequired":False,"notes":config["reviewNotes"]})
        else:create("appStoreReviewDetails",{"demoAccountRequired":False,"notes":config["reviewNotes"]},{"appStoreVersion":rel("appStoreVersions",v["id"])})
    safe_stage("review notes",review)
    safe_stage("manual release preference",lambda:patch("appStoreVersions",v,{"releaseType":"MANUAL"}))
    print("App Privacy data-use questionnaire, review contact details, price and territorial availability are not changed. No submission.")
elif sys.argv[1]=="screenshots":
    locs=rows("/appStoreVersions/"+v["id"]+"/appStoreVersionLocalizations",{"limit":50})
    loc=next(l for l in locs if attr(l).get("locale")=="en-US")
    for folder,display,size in [("phone","APP_IPHONE_61",(1206,2622)),("tablet","APP_IPAD_PRO_3GEN_129",(2064,2752))]:
        def upload():
            sets=rows("/appStoreVersionLocalizations/"+loc["id"]+"/appScreenshotSets",{"limit":50})
            ss=next((s for s in sets if attr(s).get("screenshotDisplayType")==display),None)
            paths=sorted((pathlib.Path("store-screenshots")/folder).glob("*.png"))
            assert paths,"No genuine UI captures"
            images=[]
            for p in paths:
                with Image.open(p) as im:
                    assert im.size==size,(p.name,im.size)
                    out=io.BytesIO();im.convert("RGB").save(out,format="PNG")
                images.append(("poplegends-"+folder+"-"+p.name,out.getvalue()))
            assert len(images)<=10
            if not ss:ss=create("appScreenshotSets",{"screenshotDisplayType":display},{"appStoreVersionLocalization":rel("appStoreVersionLocalizations",loc["id"])})
            existing=rows("/appScreenshotSets/"+ss["id"]+"/appScreenshots",{"limit":50})
            names={attr(x).get("fileName"):x for x in existing}
            # Replace only the earlier pipeline-owned captures; retain any manually supplied images.
            # Commit and verify each replacement before deleting its old counterpart.
            images=[(n.replace("poplegends-"+folder+"-","poplegends-"+folder+"-v017-",1),b) for n,b in images]
            previous={n:n.replace("-v017-","-v016-",1) for n,_ in images}
            preserved=[x for x in existing if attr(x).get("fileName") not in set(previous.values())|set(previous)]
            assert len(preserved)+len(images)<=10,"Not enough screenshot slots without changing manually supplied art"
            def complete(item_id):
                for _ in range(24):
                    item=data("/appScreenshots/"+item_id)
                    status=attr(item).get("assetDeliveryState",{}).get("state")
                    if status=="COMPLETE":return
                    if status=="FAILED":raise RuntimeError("Apple rejected replacement screenshot")
                    time.sleep(5)
                raise RuntimeError("Replacement screenshot still processing")
            for name,b in images:
                existing=rows("/appScreenshotSets/"+ss["id"]+"/appScreenshots",{"limit":50})
                names={attr(x).get("fileName"):x for x in existing}
                old=names.get(previous[name])
                if name in names:
                    complete(names[name]["id"])
                    if old:api("DELETE","/appScreenshots/"+old["id"])
                    continue
                assert len(existing)<10,"No spare screenshot slot for safe replacement"
                shot=create("appScreenshots",{"fileName":name,"fileSize":len(b)},{"appScreenshotSet":rel("appScreenshotSets",ss["id"])})
                ops=attr(shot).get("uploadOperations",[]);assert ops
                for op in ops:
                    off,n=int(op["offset"]),int(op["length"]);assert 0<=off<off+n<=len(b)
                    res=requests.request(op["method"],op["url"],headers={h["name"]:h["value"] for h in op.get("requestHeaders",[])},data=b[off:off+n],timeout=120)
                    if not res.ok:raise RuntimeError("Screenshot binary upload HTTP "+str(res.status_code))
                api("PATCH","/appScreenshots/"+shot["id"],{"data":{"type":"appScreenshots","id":shot["id"],"attributes":{"uploaded":True,"sourceFileChecksum":hashlib.md5(b).hexdigest()}}})
                complete(shot["id"])
                if old:api("DELETE","/appScreenshots/"+old["id"])
                print("Committed and verified",name,flush=True)
            for _ in range(18):
                rows_now=rows("/appScreenshotSets/"+ss["id"]+"/appScreenshots",{"limit":50})
                states={attr(r).get("fileName"):attr(r).get("assetDeliveryState",{}).get("state") for r in rows_now}
                if all(states.get(n)=="COMPLETE" for n,_ in images):
                    print("Apple confirmed",len(images),display,"screenshots");return
                if any(states.get(n)=="FAILED" for n,_ in images):raise RuntimeError("Apple rejected screenshot processing")
                time.sleep(5)
            raise RuntimeError("Apple screenshot processing still pending")
        safe_stage(display,upload)
elif sys.argv[1]=="attach":
    build_number=os.environ["POP_BUILD"]
    for _ in range(30):
        builds=rows("/builds",{"filter[app]":APP,"filter[version]":build_number,"include":"preReleaseVersion","limit":20})
        if builds:
            matches=[b for b in builds if attr(b).get("version")==build_number]
            if len(matches)==1:
                b=matches[0];state=attr(b).get("processingState")
                print("Build",build_number,"processing state",state,flush=True)
                if state=="VALID":
                    pre=data("/builds/"+b["id"]+"/preReleaseVersion")
                    assert attr(pre).get("version")==VERSION and attr(pre).get("platform")=="IOS","Build version mismatch"
                    api("PATCH","/appStoreVersions/"+v["id"]+"/relationships/build",rel("builds",b["id"]))
                    assert data("/appStoreVersions/"+v["id"]+"/relationships/build")["id"]==b["id"]
                    print("VERIFIED build attached to iOS 1.0 draft. Not submitted for review.");sys.exit(0)
                if state in {"FAILED","INVALID"}:raise RuntimeError("Apple rejected build processing")
        time.sleep(20)
    print("::warning::Upload completed, processing/attachment not yet verified")
else:raise SystemExit("Unexpected mode")
