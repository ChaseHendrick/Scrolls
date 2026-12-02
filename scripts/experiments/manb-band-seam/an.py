import numpy as np, sys
d=np.load(sys.argv[1]); s=d['slab'].astype(np.float32)
Z=s.shape[0]
m=s>0
mean=np.array([s[z][m[z]].mean() if m[z].sum()>500 else np.nan for z in range(Z)])
frac=m.mean(axis=(1,2))
gx=np.abs(np.diff(s,axis=2))[:, :, :]; 
hf=np.array([gx[z][(m[z,:,1:]&m[z,:,:-1])].mean() if m[z].sum()>500 else np.nan for z in range(Z)])
dz=np.abs(np.diff(s,axis=0)); both=m[1:]&m[:-1]
zj=np.array([dz[z][both[z]].mean() if both[z].sum()>500 else np.nan for z in range(Z-1)])
# phase correlation shift between consecutive slices (x-y plane)
def shift(a,b):
    A=np.fft.fft2(a-a.mean());Bf=np.fft.fft2(b-b.mean());R=A*np.conj(Bf);R/=np.abs(R)+1e-9
    r=np.fft.ifft2(R).real; i=np.unravel_index(r.argmax(),r.shape)
    return [(v if v<n//2 else v-n) for v,n in zip(i,r.shape)], r.max()
sh=[];pk=[]
for z in range(Z-1):
    if m[z].sum()<2000: sh.append((np.nan,np.nan));pk.append(np.nan);continue
    v,p=shift(s[z],s[z+1]); sh.append(v);pk.append(p)
sh=np.array(sh,float);pk=np.array(pk)
np.savez(sys.argv[2],mean=mean,frac=frac,hf=hf,zj=zj,sh=sh,pk=pk)
def rep(name,a):
    med=np.nanmedian(a); mad=np.nanmedian(np.abs(a-med))+1e-9
    zsc=(a-med)/mad; idx=np.argsort(-np.nan_to_num(np.abs(zsc)))[:8]
    print(name,'median %.2f'%med,'top |robust z|:',[(int(i),round(float(zsc[i]),1)) for i in idx])
for n,a in [('mean',mean),('hf',hf),('zjump',zj),('peak',pk)]: rep(n,a)
print('nonzero shifts:',[(z,tuple(int(x) for x in sh[z])) for z in range(len(sh)) if not np.isnan(sh[z,0]) and (sh[z]!=0).any()][:30])
valid=np.where(frac>0.01)[0]; print('object z range L5',valid.min(),valid.max())
