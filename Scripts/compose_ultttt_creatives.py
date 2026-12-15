"""Reproduce the previously approved header/search design from the exact captured board."""
import hashlib
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DARK_SHA = 'f14e75dc8699bca06493824107093f80c2f2b17e8505fed91a3fe9131cf613a8'
FONT = Path('/usr/share/fonts/truetype/lato')
TEAL = (109,222,216)
WHITE = (242,249,253)
MUTED = (174,199,208)
W=3840

def font(name,size):
    return ImageFont.truetype(str(FONT/('Lato-'+name+'.ttf')),size)

def text_top(d,x,y,text,face,size,color):
    f=font(face,size)
    d.text((x,y-f.getbbox(text)[1]),text,font=f,fill=color)

def compose(board,H,header):
    x=np.linspace(0,1,W,dtype=np.float32)[None,:]
    y=np.linspace(0,1,H,dtype=np.float32)[:,None]
    glow=np.exp(-(((x-.73)/.32)**2+((y-.53)/.54)**2)*1.15)
    violet=np.exp(-(((x-.09)/.35)**2+((y-.85)/.53)**2)*1.6)
    bg=np.empty((H,W,3),dtype=np.uint8)
    for i,(b,g,v) in enumerate(zip((14,24,35),(7,32,36),(15,11,20))):
        bg[:,:,i]=np.clip(b+glow*g+violet*v,0,255).astype(np.uint8)
    image=Image.fromarray(bg,'RGB').convert('RGBA')
    ink=Image.new('RGBA',image.size)
    d=ImageDraw.Draw(ink)
    side=round(H*.34); gap=round(H*.035); radius=round(side*.18)
    for base in ((491 if header else 649)-side,2765 if header else 2261):
        for col in range(2):
            for row in range(3):
                xx=base+col*(side+gap);yy=round(H*.294)-side+row*(side+gap)
                d.rounded_rectangle((xx,yy,xx+side,yy+side),radius,outline=(109,222,216,16),width=max(4,round(H*.004)))
    cx=round(W*.105);cy=round(H*.28);a=round(H*.13);s=round(H*.054)
    for ends in (((cx-a,cy-a),(cx+a,cy+a)),((cx-a,cy+a),(cx+a,cy-a))):
        d.line(ends,fill=(109,222,216,28),width=s)
        for xx,yy in ends:d.ellipse((xx-s//2,yy-s//2,xx+s//2,yy+s//2),fill=(109,222,216,28))
    cx=round(W*.91);cy=round(H*.70);r=round(H*.237)
    d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=(238,153,112,32),width=s)
    image=Image.alpha_composite(image,ink)
    if header:
        bx,by,bs=2110,514,620
        tx,ty=1114,542; label_size=45; icon=72
        lines=[('Nine boards.',671,154,WHITE),('One big win.',827,154,TEAL)]
    else:
        bx,by,bs=2035,785,948
        tx,ty=858,824; label_size=56; icon=88
        lines=[('Tic tac toe,',1010,193,WHITE),('with a twist.',1199,193,TEAL)]
    shadow=Image.new('RGBA',image.size);sd=ImageDraw.Draw(shadow)
    sd.rounded_rectangle((bx-12,by+20,bx+bs+12,by+bs+30),radius=round(bs*.06),fill=(0,0,0,145))
    image=Image.alpha_composite(image,shadow.filter(ImageFilter.GaussianBlur(round(bs*.05))))
    d=ImageDraw.Draw(image)
    d.rounded_rectangle((bx,by,bx+bs,by+bs),radius=round(bs*.055),fill=(17,30,42),outline=(83,125,139),width=4)
    margin=10 if header else 14
    panel=board.resize((bs-2*margin,bs-2*margin),Image.Resampling.LANCZOS)
    image.alpha_composite(panel,(bx+margin,by+margin))
    d=ImageDraw.Draw(image)
    unit=icon//3;g=3
    for yy in range(3):
        for xx in range(3):
            d.rounded_rectangle((tx+xx*unit,ty+yy*unit,tx+(xx+1)*unit-g,ty+(yy+1)*unit-g),radius=3,fill=TEAL)
    text_top(d,tx+icon+14,ty+2,'ULTIMATE TIC TAC TOE','Bold',label_size,TEAL)
    for line,y,size,color in lines:text_top(d,tx,y,line,'Heavy',size,color)
    if not header:
        text_top(d,tx,1517,'Every move sends your opponent','Medium',61,MUTED)
        text_top(d,tx,1593,'to their next board.','Medium',61,MUTED)
    return image.convert('RGB')

def main():
    source=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
    assert hashlib.sha256(source.read_bytes()).hexdigest()==DARK_SHA,'Original capture checksum mismatch'
    with Image.open(source) as im:
        assert im.size==(1170,2532)
        board=im.convert('RGBA').crop((48,810,1122,1888))
    for name,h,header in [('UltimateTTT-AppStore-Header.png',1646,True),('UltimateTTT-AppStore-Search-Results.png',2560,False)]:
        im=compose(board,h,header);im.save(out/name,optimize=True)
        assert im.size==(W,h) and im.mode=='RGB'
        print(name,im.size,hashlib.sha256((out/name).read_bytes()).hexdigest())

if __name__=='__main__':main()
