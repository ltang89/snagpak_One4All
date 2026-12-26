import sys; sys.path.insert(0, ".")
from screens import *
from PIL import Image, ImageChops, ImageFilter
import time, random, statistics
def corners(g, limit, r=3, nms=9, floor=12):
    s=g.filter(ImageFilter.BoxBlur(1))
    gx=ImageChops.difference(s,ImageChops.offset(s,2,0)).filter(ImageFilter.BoxBlur(r))
    gy=ImageChops.difference(s,ImageChops.offset(s,0,2)).filter(ImageFilter.BoxBlur(r))
    c=ImageChops.darker(gx,gy)
    w,h=c.size
    # best pixel in each cell: use maxfilter
    m=c
    for _ in range(nms//2): m=m.filter(ImageFilter.MaxFilter(3))
    peak=ImageChops.subtract(m,c).point(lambda v:255 if v==0 else 0)
    peak=ImageChops.darker(peak,c.point(lambda v:v if v>=floor else 0))
    data=peak.tobytes(); 
    pts=[(v,i%w,i//w) for i,v in enumerate(data) if v]
    pts.sort(key=lambda p:-p[0])
    taken=set(); out=[]
    for v,x,y in pts:
        if x<16 or y<16 or x>=w-16 or y>=h-16: continue
        k=(x//8,y//8)
        if any((k[0]+i,k[1]+j) in taken for i in(-1,0,1) for j in(-1,0,1)): continue
        taken.add(k); out.append((x,y))
        if len(out)==limit: break
    return out
def describe(g,x,y,R=16):
    p=g.resize((17,16),Image.Resampling.BOX,box=(x-R,y-R,x+R,y+R))
    l=p.crop((0,0,16,16)); r=p.crop((1,0,17,16))
    return int.from_bytes(ImageChops.subtract(l,r,1,-6).point(lambda v:255 if v else 0).convert("1").tobytes(),"big")
if __name__=="__main__":
    s=all_screens(); g=s["orders"].convert("L")
    t=time.time(); c=corners(g,600); print(len(c),time.time()-t); t=time.time(); D=[describe(g,*p) for p in c]; print(time.time()-t)
    t=time.time(); 
    for d in D: sorted((d^e).bit_count() for e in D)[:2]
    print("match",time.time()-t)
