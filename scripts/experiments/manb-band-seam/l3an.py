import numpy as np
s=np.load('data/l3col.npy',mmap_mode='r'); Z=s.shape[0]
mean=np.zeros(Z);hf=np.zeros(Z);zj=np.zeros(Z-1);nc=np.zeros(Z-1);fr=np.zeros(Z);sh=np.zeros((Z-1,2))
def sub(a,b):
    A=np.fft.fft2(a-a.mean());Bf=np.fft.fft2(b-b.mean());R=A*np.conj(Bf);R/=np.abs(R)+1e-9
    r=np.fft.fftshift(np.fft.ifft2(R).real); i,j=np.unravel_index(r.argmax(),r.shape); w=r[i-1:i+2,j-1:j+2]
    if w.shape!=(3,3): return np.nan,np.nan
    return i-r.shape[0]//2+(w[2,1]-w[0,1])/(2*(2*w[1,1]-w[0,1]-w[2,1])+1e-9), j-r.shape[1]//2+(w[1,2]-w[1,0])/(2*(2*w[1,1]-w[1,0]-w[1,2])+1e-9)
prev=None
for z in range(Z):
    a=s[z].astype(np.float32); fr[z]=(a>0).mean(); mean[z]=a.mean(); hf[z]=np.abs(np.diff(a,axis=1)).mean()
    if prev is not None:
        zj[z-1]=np.abs(a-prev).mean(); p=prev-prev.mean(); q=a-a.mean(); nc[z-1]=(p*q).sum()/np.sqrt((p*p).sum()*(q*q).sum()+1e-9)
        if z%2==0: sh[z-1]=sub(prev,a)
    prev=a
np.savez('data/l3prof.npz',mean=mean,hf=hf,zj=zj,nc=nc,fr=fr,sh=sh)
ok=np.where(fr>0.99)[0]; lo,hi=ok.min()+20,ok.max()-20; print('full-tissue z',lo,hi)
def rep(n,a):
    a2=a[lo:hi]; med=np.median(a2); mad=np.median(np.abs(a2-med))+1e-9; zz=(a2-med)/mad
    idx=np.argsort(-np.abs(zz))[:12]; print(n,'med %.3f'%med,sorted([(int(i+lo),round(float(zz[i]),1)) for i in idx]))
for n,a in [('mean',mean),('hf',hf),('zjump',zj),('ncc',nc)]: rep(n,a)
v=sh[lo:hi:2]; print('shift L3px: median |dy| %.3f |dx| %.3f, max |dy| %.2f |dx| %.2f'%(np.nanmedian(np.abs(v[:,0])),np.nanmedian(np.abs(v[:,1])),np.nanmax(np.abs(v[:,0])),np.nanmax(np.abs(v[:,1]))))
# step test: compare mean of 30 slices above vs below every z, in units of local noise
m=mean; best=[]
for z in range(lo+30,hi-30):
    d=m[z:z+30].mean()-m[z-30:z].mean(); best.append((abs(d),z,d))
best.sort(reverse=True); print('largest 30-slice mean steps (abs,z,d):',[(round(a,2),z) for a,z,d in best[:6]], 'mean range',round(m[lo:hi].min(),1),round(m[lo:hi].max(),1))
# periodicity at helical pitch 2131 L0 = 266.4 L3
x=hf[lo:hi]-np.convolve(hf[lo:hi],np.ones(401)/401,'same'); F=np.abs(np.fft.rfft(x)); f=np.fft.rfftfreq(len(x))
per=1/f[1:]; k=np.argsort(-F[1:])[:6]; print('top hf periods (L3 slices):',[round(per[i],1) for i in k])
