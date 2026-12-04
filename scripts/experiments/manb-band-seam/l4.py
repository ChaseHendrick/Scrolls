import numpy as np, urllib.request, concurrent.futures as cf
B="https://vesuvius-challenge-open-data.s3.amazonaws.com/PHercMANB/volumes/20260323091048-2.399um-0.2m-78keV-masked.zarr/4/"
C=128; N=14  # 1671/128
def get(t):
    z,y,x=t
    try: return t,np.frombuffer(urllib.request.urlopen(f"{B}{z}/{y}/{x}",timeout=90).read(),np.uint8).reshape(C,C,C)
    except Exception: return t,None
res={}
for name,zc in [('top',range(11,15)),('bot',range(21,25))]:
    jobs=[(z,6,x) for z in zc for x in range(N)]+[(z,y,6) for z in zc for y in range(N)]
    with cf.ThreadPoolExecutor(16) as ex:
        got=dict(ex.map(get,jobs))
    xz=np.zeros((4*C,N*C),np.uint8); yz=np.zeros((4*C,N*C),np.uint8)
    for (z,y,x),a in got.items():
        if a is None: continue
        zi=(z-zc[0])*C
        if y==6: xz[zi:zi+C,x*C:(x+1)*C]=a[:,835-768,:]
        if x==6: yz[zi:zi+C,y*C:(y+1)*C]=a[:,:,835-768]
    res[name+'_xz']=xz; res[name+'_yz']=yz; res[name+'_z0']=zc[0]*C
np.savez_compressed('data/l4.npz',**res); print('ok')
