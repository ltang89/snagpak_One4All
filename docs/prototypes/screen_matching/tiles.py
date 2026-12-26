import sys; sys.path.insert(0, ".")
from screens import *; from one4all.recorder.fingerprint import *
from PIL import Image, ImageChops, ImageFilter
import itertools, glob, time
T=32
def tiles(mask):
    w,h=mask.size
    return mask.resize((max(1,w//T),max(1,h//T)),Image.Resampling.BOX).tobytes()
def ink(g): 
    s=g.filter(ImageFilter.BoxBlur(1)); return ImageChops.difference(s,ImageChops.offset(s,2,2)).point(lambda v:255 if v>24 else 0)
def changed(a,b,limit=24):
    d=ImageChops.difference(a.convert("L").filter(ImageFilter.BoxBlur(1)),b.convert("L").filter(ImageFilter.BoxBlur(1)))
    return d.point(lambda v:255 if v>limit else 0)
def share(a,b):
    ga,gb=a.convert("L"),b.convert("L")
    c=tiles(changed(a,b)); i=tiles(ImageChops.lighter(ink(ga),ink(gb)))
    content=[k for k in range(len(c)) if i[k] or c[k]]
    return sum(1 for k in content if c[k])/max(1,len(content)), len(content)
if __name__=="__main__":
    a=all_screens(); b=all_screens("17:28")
    t=time.time(); print("clock",{k:tuple(round(v,3) for v in share(a[k],b[k])) for k in a}, (time.time()-t)/11)
    for d,s,x,y in sorted((hamming_distance(dhash_hex(a[x]),dhash_hex(a[y])),round(share(a[x],a[y])[0],3),x,y) for x,y in itertools.combinations(a,2)):
        if d<=17: print(d,s,x,y)
    D="elearn/examples/demo_course/media/"
    im={i:Image.open(f"{D}step{i}.png") for i in range(1,7)}
    print("demo",sorted((hamming_distance(dhash_hex(im[x]),dhash_hex(im[y])),round(share(im[x],im[y])[0],2),x,y) for x,y in itertools.combinations(im,2)))
