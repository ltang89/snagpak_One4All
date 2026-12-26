import sys; sys.path.insert(0, ".")
from screens import *
from tiles import share
from PIL import Image, ImageChops, ImageFilter
import time, random, statistics, itertools
from feat import describe
B=ImageFilter.BoxBlur
def corners(g, limit, floor=10, cell=10):
    s=g.filter(B(1)); w,h=g.size
    gx=ImageChops.difference(s,ImageChops.offset(s,2,0)).filter(B(3))
    gy=ImageChops.difference(s,ImageChops.offset(s,0,2)).filter(B(3))
    data=ImageChops.darker(gx,gy).tobytes()
    order=sorted((i for i,v in enumerate(data) if v>=floor),key=data.__getitem__,reverse=True)
    taken=set(); out=[]
    for i in order:
        y,x=divmod(i,w)
        if not(16<=x<w-16 and 16<=y<h-16): continue
        cx,cy=x//cell,y//cell
        if (cx,cy) in taken: continue
        taken.update((cx+a,cy+b) for a in(-1,0,1) for b in(-1,0,1)); out.append((x,y))
        if len(out)==limit: break
    return out
def features(im, limit=400, step=1.2, levels=6):
    g=im.convert("L"); out=[]
    for l in range(levels):
        f=step**l; size=(round(g.width/f),round(g.height/f))
        if min(size)<48: break
        lv=g if l==0 else g.resize(size,Image.Resampling.BOX if 0 else Image.Resampling.BILINEAR,reducing_gap=None)
        for x,y in corners(lv,limit):
            d=describe(lv,x,y); 
            if d.bit_count()>=16: out.append((x*f,y*f,f,d))
    return out
def match(part,whole,maxd=.35,ratio=.85):
    out=[]
    W=[(d,d.bit_count(),x,y,f) for x,y,f,d in whole]
    for px,py,pf,d in part:
        n=d.bit_count(); best=(9,);second=9
        for e,m,x,y,f in W:
            if m>n*1.6 or n>m*1.6: continue
            c=(d&e).bit_count(); j=1-c/(n+m-c)
            if j<best[0]:
                if best[0]<9 and abs(best[1]-x)+abs(best[2]-y)>12: second=best[0]
                best=(j,x,y,f)
            elif j<second and abs(best[1]-x)+abs(best[2]-y)>12: second=j
        if best[0]<=maxd and best[0]<ratio*second: out.append((px,py,best[1],best[2],best[3]/pf,best[0]))
    return out
def fit(ms,tol=2.5,trials=400):
    r=random.Random(0); best=[]
    for _ in range(trials):
        if len(ms)<4: break
        a,b=r.sample(ms,2); dp=(b[0]-a[0],b[1]-a[1]); dw=(b[2]-a[2],b[3]-a[3])
        L=max(map(abs,dp))
        if L<40: continue
        s=(dp[0]*dw[0]+dp[1]*dw[1])/(dp[0]**2+dp[1]**2)
        if not .3<s<3.3 : continue
        dx,dy=a[2]-s*a[0],a[3]-s*a[1]
        inl=[m for m in ms if abs(m[0]*s+dx-m[2])<tol*max(1,s) and abs(m[1]*s+dy-m[3])<tol*max(1,s)]
        if len(inl)>len(best): best=inl;model=(s,dx,dy)
    if len(best)<4: return None
    n=len(best); mp=[sum(m[i] for m in best)/n for i in range(4)]
    s=sum((m[0]-mp[0])*(m[2]-mp[2])+(m[1]-mp[1])*(m[3]-mp[3]) for m in best)/sum((m[0]-mp[0])**2+(m[1]-mp[1])**2 for m in best)
    return s,mp[2]-s*mp[0],mp[3]-s*mp[1],best
if __name__=="__main__":
    S=all_screens(); C=all_screens("17:28")
    t=time.time(); F={k:features(v) for k,v in S.items()}; print("feat",(time.time()-t)/len(S),[len(v) for v in F.values()])
    def cut(im,a,b): 
        o=Image.new("RGB",(im.width,im.height-(b-a))); o.paste(im.crop((0,0,im.width,a)),(0,0)); o.paste(im.crop((0,b,im.width,im.height)),(0,a)); return o
    for k,im in C.items():
        parts={"crop":im.crop((180,40,1300,700)),"small":im.crop((220,120,900,480)),"r75":im.crop((180,40,1300,700)).resize((840,495),Image.Resampling.LANCZOS),"r50":im.resize((800,450),Image.Resampling.LANCZOS),"r130":im.crop((180,40,1000,600)).resize((1066,728),Image.Resampling.BICUBIC),"cut":cut(im,300,520),"cutcrop60":cut(im,300,520).crop((180,40,1300,600)).resize((672,336),Image.Resampling.LANCZOS)}
        for n,p in parts.items():
            t=time.time(); f=features(p); t1=time.time(); ms=match(f,F[k]); t2=time.time(); r=fit(ms); t3=time.time()
            print(k,n,len(f),len(ms),r and (round(r[0],3),round(r[1],1),round(r[2],1),len(r[3])),[round(q,2) for q in (t1-t,t2-t1,t3-t2)])
