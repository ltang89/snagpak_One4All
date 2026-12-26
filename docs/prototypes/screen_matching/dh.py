import sys; sys.path.insert(0, ".")
from screens import *; from one4all.recorder.fingerprint import *
a=all_screens(); b=all_screens("17:28")
import itertools
from PIL import ImageDraw
print("clock change:",{k:hamming_distance(dhash_hex(a[k]),dhash_hex(b[k])) for k in a})
rows=sorted((hamming_distance(dhash_hex(a[x]),dhash_hex(a[y])),x,y) for x,y in itertools.combinations(a,2))
for r in rows: print(*r)
import glob
from PIL import Image
D="elearn/examples/demo_course/media/"
im={i:Image.open(f"{D}step{i}.png") for i in range(1,7)}
print("demo",sorted((hamming_distance(dhash_hex(im[x]),dhash_hex(im[y])),x,y) for x,y in itertools.combinations(im,2)))
