import numpy as np
d=np.load('data/l5.npz'); s=d['slab'][:, :, 320:540].astype(np.float32)
Z=s.shape[0]; zs=np.arange(140,2240)
mean=s.mean((1,2)); std=s.std((1,2))
hf=np.abs(np.diff(s,axis=2)).mean((1,2))
zj=np.abs(np.diff(s,axis=0)).mean((1,2))
# NCC of consecutive slices, and subpixel x/y shift via centroid of xcorr peak
def ncc(a,b): a=a-a.mean(); b=b-b.mean(); return (a*b).sum()/np.sqrt((a*a).sum()*(b*b).sum())
nc=np.array([ncc(s[z],s[z+1]) for z in range(Z-1)])
def sub(a,b):
    A=np.fft.fft2(a-a.mean());B=np.fft.fft2(b-b.mean());R=A*np.conj(B);R/=np.abs(R)+1e-9
    r=np.fft.fftshift(np.fft.ifft2(R).real); i,j=np.unravel_index(r.argmax(),r.shape)
    w=r[i-1:i+2,j-1:j+2]; 
    if w.shape!=(3,3): return np.nan,np.nan
    dy=(w[2,1]-w[0,1])/(2*(2*w[1,1]-w[0,1]-w[2,1])+1e-9); dx=(w[1,2]-w[1,0])/(2*(2*w[1,1]-w[1,0]-w[1,2])+1e-9)
    return i-r.shape[0]//2+dy, j-r.shape[1]//2+dx
sh=np.array([sub(s[z],s[z+1]) for z in range(Z-1)])
np.savez('data/inner.npz',mean=mean,std=std,hf=hf,zj=zj,nc=nc,sh=sh)
def rep(n,a,lo=140,hi=2230):
    a=a[lo:hi]; med=np.median(a); mad=np.median(np.abs(a-med))+1e-9; z=(a-med)/mad
    idx=np.argsort(-np.abs(z))[:10]; print(n,'med %.3f'%med,[(int(i+lo),round(float(z[i]),1)) for i in idx])
for n,a in [('mean',mean),('std',std),('hf',hf),('zjump',zj),('ncc',nc),('shy',sh[:,0]),('shx',sh[:,1])]: rep(n,a)
for b in range(128,2240,128): print(b,'mean %.1f std %.1f hf %.2f ncc %.3f |sh| %.2f'%(mean[b:b+128].mean(),std[b:b+128].mean(),hf[b:b+128].mean(),nc[b:b+128].mean(),np.nanmean(np.abs(sh[b:b+128]))))
