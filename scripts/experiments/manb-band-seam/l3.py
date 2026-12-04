import numpy as np, urllib.request, concurrent.futures as cf
B="https://vesuvius-challenge-open-data.s3.amazonaws.com/PHercMANB/volumes/20260323091048-2.399um-0.2m-78keV-masked.zarr/3/"
C=128; NZ=71
# L3 shape 9086x3341x3341; centre ~1670 -> y chunk 13 (1664-1791), x chunks 12,13 (1536-1791)
def get(z,x):
    try: b=urllib.request.urlopen(f"{B}{z}/13/{x}",timeout=90).read(); return z,x,np.frombuffer(b,np.uint8).reshape(C,C,C)
    except Exception: return z,x,None
out=np.zeros((NZ*C,C,2*C),np.uint8)
with cf.ThreadPoolExecutor(16) as ex:
    for z,x,a in ex.map(lambda t:get(*t),[(z,x) for z in range(NZ) for x in (12,13)]):
        if a is not None: out[z*C:(z+1)*C,:,(x-12)*C:(x-11)*C]=a
np.save('data/l3col.npy',out[:9086]); print('ok')
