import numpy as np, urllib.request, sys, concurrent.futures as cf, os
B="https://vesuvius-challenge-open-data.s3.amazonaws.com/PHercMANB/volumes/20260323091048-2.399um-0.2m-78keV-masked.zarr/5/"
Z,Y,X=2272,836,836; C=128
def get(z,y,x):
    try: b=urllib.request.urlopen(f"{B}{z}/{y}/{x}",timeout=60).read()
    except Exception as e: return (z,y,x,None)
    return (z,y,x,np.frombuffer(b,np.uint8).reshape(C,C,C))
jobs=[(z,3,x) for z in range(18) for x in range(7)]+[(z,y,3) for z in range(18) for y in range(7) if y!=3]
vol={}
with cf.ThreadPoolExecutor(16) as ex:
    for z,y,x,a in ex.map(lambda t:get(*t),jobs): vol[(z,y,x)]=a
xz=np.zeros((18*C,7*C),np.uint8); yz=np.zeros((18*C,7*C),np.uint8)
miss=0
for (z,y,x),a in vol.items():
    if a is None: miss+=1; continue
    if y==3: xz[z*C:(z+1)*C, x*C:(x+1)*C]=a[:,418-384,:]
    if x==3: yz[z*C:(z+1)*C, y*C:(y+1)*C]=a[:,:,418-384]
# also keep the 3D central-y slab (z, 128 y, x) for stats
slab=np.zeros((18*C,C,7*C),np.uint8)
for z in range(18):
    for x in range(7):
        a=vol.get((z,3,x))
        if a is not None: slab[z*C:(z+1)*C,:,x*C:(x+1)*C]=a
np.savez_compressed(sys.argv[1],xz=xz[:Z,:X],yz=yz[:Z,:Y],slab=slab[:Z,:,:X])
print("missing",miss)
