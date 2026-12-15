#!/usr/bin/env python3
"""Original owner-previewed header/search artwork, rendered from immutable native capture."""
from PIL import Image, ImageDraw, ImageFont, ImageFilter, features
import numpy as np
import hashlib, json, os
from pathlib import Path

OUT=Path(os.environ["CREATIVE_OUT"]); OUT.mkdir(parents=True, exist_ok=True)
WORK=Path(os.environ["CREATIVE_SOURCE"])
req=json.loads(Path(".github/ultttt-creative-assets-request.json").read_text())
capture=WORK/'board-contrast-dark.png'
if hashlib.sha256(capture.read_bytes()).hexdigest()!=req["sourceSHA256"]:
    raise SystemExit("Wrong original native gameplay capture")
BOARD=Image.open(capture).crop((48,810,1122,1888)).convert('RGB')
fonts=Path(os.environ["CREATIVE_FONTS"])
def exact_font(name,sha):
    matches=list(fonts.rglob(name))
    if len(matches)!=1 or hashlib.sha256(matches[0].read_bytes()).hexdigest()!=sha:
        raise SystemExit("Font source mismatch: "+name)
    return str(matches[0])
FONT=exact_font('InterDisplay-ExtraBold.otf','0c69ed0a858246e986f4205947fdb631cf0e0eda00bee13e3665e0745d47786b')
MED=exact_font('Inter-Medium.otf','6c222ed2c3660524dd0c14fb745e00fee65c5361ab28f60fba6730bf4e648763')
BOLD=exact_font('Inter-Bold.otf','9fc6261e817d0b1b2bf1953d8799bb1c837d11aeebbf83ae352e7b4d6de6425d')
WHITE=(242,249,253); MINT=(109,222,216); CORAL=(255,170,133); MUTED=(174,199,208)
def font(path,size):return ImageFont.truetype(path,size)
def textfit(draw,s,path,size,width):
    while draw.textlength(s,font=font(path,size))>width:size-=1
    return font(path,size)
def radial(w,h,kind):
    x=np.linspace(0,1,w//4)[None,:];y=np.linspace(0,1,h//4)[:,None]
    a=np.exp(-(((x-.67)/.41)**2+((y-.51)/.72)**2)*1.65)
    b=np.exp(-(((x-.10)/.45)**2+((y-.82)/.6)**2)*2.2)
    z=np.zeros((len(y),x.shape[1],3),dtype=np.float32)
    for k,v in enumerate([13,20,32]):z[:,:,k]=v
    z+=a[:,:,None]*np.array([8,36,39]);z+=b[:,:,None]*np.array([18,15,24]);
    return Image.fromarray(np.clip(z,0,255).astype('uint8')).resize((w,h),Image.Resampling.BICUBIC).convert('RGBA')
def xmark(d,c,s,width,fill):
    cx,cy=c; q=s*.5
    for a,b in [((cx-q,cy-q),(cx+q,cy+q)),((cx-q,cy+q),(cx+q,cy-q))]:
        d.line([a,b],fill=fill,width=width);r=width/2
        for px,py in (a,b):d.ellipse((px-r,py-r,px+r,py+r),fill=fill)
def background(w,h):
    im=radial(w,h,'');art=Image.new('RGBA',im.size);d=ImageDraw.Draw(art)
    s=int(h*.345); gap=int(h*.033)
    for cx,cy in [(int(w*.055),int(h*.50)),(int(w*.955),int(h*.50))]:
        for r in range(3):
            for c in range(3):
                x=cx+(c-1)*(s+gap)-s//2;y=cy+(r-1)*(s+gap)-s//2
                d.rounded_rectangle((x,y,x+s,y+s),radius=int(s*.16),outline=(115,219,218,23),width=max(4,int(h*.004)),fill=(48,110,116,10))
    xmark(d,(int(w*.105),int(h*.28)),int(h*.26),int(h*.055),(111,222,216,29))
    cx,cy=int(w*.91),int(h*.70); rr=int(h*.24)
    d.ellipse((cx-rr,cy-rr,cx+rr,cy+rr),outline=(255,170,133,30),width=int(h*.055))
    return Image.alpha_composite(im,art)
def board(im,x,y,s):
    sh=Image.new('RGBA',im.size);sd=ImageDraw.Draw(sh)
    sd.rounded_rectangle((x-10,y+15,x+s+10,y+s+34),radius=int(s*.065),fill=(0,0,0,155))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(int(s*.045))))
    d=ImageDraw.Draw(im);d.rounded_rectangle((x-5,y-5,x+s+5,y+s+5),radius=int(s*.06),fill=(70,111,123,255))
    img=BOARD.resize((s,s),Image.Resampling.LANCZOS).convert('RGBA'); mask=Image.new('L',(s,s));ImageDraw.Draw(mask).rounded_rectangle((0,0,s-1,s-1),radius=int(s*.052),fill=255)
    im.paste(img,(x,y),mask)
def eyebrow(d,x,y,label,size):
    a=int(size*.47);g=max(4,int(size*.12))
    for r in range(3):
        for c in range(3):d.rounded_rectangle((x+c*(a+g),y+r*(a+g),x+c*(a+g)+a,y+r*(a+g)+a),radius=max(2,a//5),fill=MINT)
    tx=x+3*(a+g)+int(size*.3)
    d.text((tx,y+int(size*.10)),label,font=font(BOLD,size),fill=MINT,anchor='lt')
def make_header():
    im=background(3840,1646);d=ImageDraw.Draw(im)
    x=1115;eyebrow(d,x,541,'ULTIMATE TIC TAC TOE',43)
    for y,t,col in [(671,'Nine boards.',WHITE),(826,'One big win.',MINT)]:
        d.text((x,y),t,font=textfit(d,t,FONT,148,980),fill=col,anchor='lt')
    board(im,2116,518,610)
    im.convert('RGB').save(OUT/'UltimateTTT-AppStore-Header.png',optimize=True)
def make_search():
    im=background(3840,2560);d=ImageDraw.Draw(im)
    x=858;eyebrow(d,x,824,'ULTIMATE TIC TAC TOE',54)
    for y,t,col in [(1010,'Tic tac toe,',WHITE),(1201,'with a twist.',MINT)]:
        d.text((x,y),t,font=textfit(d,t,FONT,181,1160),fill=col,anchor='lt')
    for y,t in [(1517,'Every move sends your opponent'),(1590,'to their next board.')]:
        d.text((x,y),t,font=textfit(d,t,MED,60,1160),fill=MUTED,anchor='lt')
    board(im,2040,790,938)
    im.convert('RGB').save(OUT/'UltimateTTT-AppStore-Search-Results.png',optimize=True)
make_header();make_search()
print("Rendering libraries",features.version("freetype2"),features.version("raqm"),np.__version__)
for a in req["assets"]:
    p=OUT/a["filename"]
    with Image.open(p) as im:
        digest=hashlib.sha256(im.tobytes()).hexdigest()
        if list(im.size)!=a["size"] or im.mode!="RGB" or digest!=a["pixelSHA256"]:
            raise SystemExit("Reconstruction differs from original approved pixels: "+p.name+" actual "+digest)
    print("VERIFIED approved original pixels",p.name,p.stat().st_size,hashlib.sha256(p.read_bytes()).hexdigest())
