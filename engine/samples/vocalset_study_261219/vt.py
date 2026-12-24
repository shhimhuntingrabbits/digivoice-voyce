"""Voice tools for the VocalSet one-shot study (Digivoice, AGPL-3.0-or-later). numpy only."""
import numpy as np, wave, zlib, struct
def rd(p):
    with wave.open(p) as w:
        n,c,b,sr=w.getnframes(),w.getnchannels(),w.getsampwidth(),w.getframerate(); d=w.readframes(n)
    if b==2: x=np.frombuffer(d,"<i2").astype(np.float64)/32768
    elif b==3:
        a=np.frombuffer(d,np.uint8).reshape(-1,3).astype(np.int32); x=(((a[:,0]|a[:,1]<<8|a[:,2]<<16)^0x800000)-0x800000)/8388608.
    else: raise ValueError(b)
    return x.reshape(-1,c).mean(1),sr
def wr(p,y,sr):
    with wave.open(p,"wb") as w: w.setnchannels(1);w.setsampwidth(2);w.setframerate(sr);w.writeframes((np.clip(y,-1,1)*32767).round().astype("<i2").tobytes())
def resample(x,r):            # r = out/in, band-limited by FFT
    n=len(x); m=int(round(n*r)); X=np.fft.rfft(x); k=min(len(X),m//2+1); Y=np.zeros(m//2+1,complex); Y[:k]=X[:k]; return np.fft.irfft(Y,m)*m/n
def track(x,sr,lo=75,hi=900,hop=.005,win=.04):
    """f0 (0 = unvoiced) and rms every hop seconds; normalised autocorrelation on a decimated copy"""
    d=max(1,sr//11025); X=resample(x,1/d) if d>1 else x; s=sr/d; n=int(win*s); h=hop*s; N=int((len(X)-n)/h)
    if N<1: return np.zeros(1),np.zeros(1)
    ix=(np.arange(N)*h).astype(int)[:,None]+np.arange(n); F=X[ix]; e=np.sqrt((F**2).mean(1)); F=F-F.mean(1,keepdims=True)
    w=np.hanning(n); M=2**int(np.ceil(np.log2(2*n))); A=np.fft.irfft(np.abs(np.fft.rfft(F*w,M))**2)[:,:n]; aw=np.fft.irfft(np.abs(np.fft.rfft(w,M))**2)[:n]
    R=A/(A[:,:1]+1e-12)/(aw/aw[0]+1e-3); a,b=int(s/hi),min(n-2,int(s/lo)); P=R[:,a:b]; mx=P.max(1)
    pk=(P[:,1:-1]>P[:,:-2])&(P[:,1:-1]>=P[:,2:])&(P[:,1:-1]>.88*mx[:,None]); l=np.where(pk.any(1),pk.argmax(1)+1,P.argmax(1))+a
    r=np.arange(N); y0,y1,y2=R[r,l-1],R[r,l],R[r,l+1]; o=np.clip(.5*(y0-y2)/(y0-2*y1+y2-1e-12),-.5,.5)
    return np.where((mx>.6)&(e>.02*e.max()),s/(l+o),0),e
def png(p,im):
    im=np.clip(im,0,255).astype(np.uint8); h,w=im.shape[:2]; raw=b"".join(b"\0"+im[i].tobytes() for i in range(h))
    ch=lambda t,d: struct.pack(">I",len(d))+t+d+struct.pack(">I",zlib.crc32(t+d))
    open(p,"wb").write(b"\x89PNG\r\n\x1a\n"+ch(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2 if im.ndim==3 else 0,0,0,0))+ch(b"IDAT",zlib.compress(raw))+ch(b"IEND",b""))
def spec(x,sr,w=1500,h=240,fmax=7000,f0=None,marks=(),tick=.5):
    """spectrogram picture, time left to right, with f0 in red and a tick line every `tick` s"""
    n=int(.012*sr); c=np.linspace(n,len(x)-n-1,w).astype(int); F=np.abs(np.fft.rfft(np.pad(x,n)[c[:,None]+np.arange(2*n)]*np.hanning(2*n),4096))
    L=20*np.log10(F+1e-7); fb=(np.linspace(fmax,0,h)/sr*4096).astype(int); im=np.clip((L[:,fb].T-L.max()+65)/65*255,0,255); im=np.repeat((255-im)[:,:,None],3,2)
    T=len(x)/sr
    for t in np.arange(0,T,tick): im[:,int(t/T*w)]=[120,160,255] if abs(t-round(t))<1e-6 else [200,215,255]
    for t in marks: im[:,min(w-1,int(t/T*w))]=[0,160,0]
    if f0 is not None:
        for i,f in enumerate(f0):
            if f: im[int(np.clip((1-f*4/fmax)*h,0,h-1)),min(w-1,int((i*.005+.02)/T*w))]=[255,0,0]   # f0 drawn x4
    return im
