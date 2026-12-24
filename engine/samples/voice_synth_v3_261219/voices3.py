"""The choirs and Classic, built with the version 3 method, and all six ready-made voices. Digivoice, AGPL-3.0-or-later. Voice data: VocalSet (CC BY 4.0).
usage: voices3.py VOCALSET_WAV LEADS_BANK.pkl OUT.pkl     (adds eight choir singers and "classic" to the leads' bank)
Choir singers: one short recording per vowel each, their own D L N M (cuts.json), other consonants borrowed from m2 or f1.
Classic: the mouth shapes of singer m1 (m2 for OO and some consonants), measured with linear prediction, driven by a plain steady pulse or noise; no human wobble."""
import sys,os,json,pickle; H=os.path.dirname(os.path.abspath(__file__)); import numpy as np, vsynth3 as Z; from concurrent.futures import ProcessPoolExecutor
MEN=["m1","m6","m4","m8"]; WOM=["f3","f7","f5","f2"]; NOTES=dict(m1=[48],m6=[50],m4=[57],m8=[60],f3=[60],f7=[64],f5=[69],f2=[67]); OLD=("DA","LA","NA","NO","MEE","BA"); BR=Z.BR
C1=json.load(open(os.path.join(H,"..","vocalset_study_261219","cuts.json")))
def mouth_of(F,order=26):
    """average mouth shape of some frames -> its impulse response (minimum phase), 24 kHz"""
    M=2048; R=np.fft.irfft((np.abs(np.fft.rfft(F,M))**2).mean(0))[:order+1]*np.exp(-.5*(2*np.pi*35/BR*np.arange(order+1))**2); R[0]=R[0]*1.0003+1e-9; a=np.linalg.solve(R[np.abs(np.subtract.outer(np.arange(order),np.arange(order)))],R[1:]); g=np.sqrt(max(R[0]-a@R[1:],1e-12))
    w=np.arange(M//2+1)*2*np.pi/M; A=np.log(np.abs(g/(1-np.exp(-1j*np.outer(w,np.arange(1,order+1)))@a)/(1-Z.PE*np.exp(-1j*w)))+1e-9); c=np.fft.irfft(A,M); f=np.zeros(M); f[0]=1; f[1:M//2]=2; f[M//2]=1
    return np.fft.irfft(np.exp(np.fft.rfft(c*f,M)),M)[:900]*np.interp(np.arange(900),[600,899],[1,0])
def frames(x,at,n=720): y=np.append(x[0],x[1:]-Z.PE*x[:-1]); y=np.pad(y,n); return np.array([y[int(a)+n//2:int(a)+n//2+n] for a in at])*np.hanning(n)
def repack(x,q,p,old,**e):
    """the new sound in the form the synth reads (8 bits, like every other recording)"""
    h=np.append(x[0],x[1:]-Z.PE*x[:-1]); g=.98/np.abs(h).max(); d=Z.Z.mulaw(h*g); o=np.zeros(len(h)); a=0.
    for i,c in enumerate(Z.Z.unmu(d).tolist()): a=c+Z.PE*a; o[i]=a
    k=dict(x=o,q=np.asarray(q,float),p=np.asarray(p,float),bytes=len(d)+3*len(q)+16,**e); return k
def buzz_vowel(k,note=50):
    h=mouth_of(frames(k["x"],np.arange(400,len(k["x"])-400,240))); P=BR/(440*2**((note-69)/12)); n=int(.16*BR); x=np.zeros(n+1000); q=[]
    for j in range(int(n/P)): c=200+j*P; i=int(c); f=c-i; x[i:i+900]+=h*(1-f); x[i+1:i+901]+=h*f; q.append(c+6)
    q=np.array(q[3:-3]); r=repack(x[:n],q,np.full(len(q),P),k); r["rms"]=float(np.sqrt(np.mean(r["x"][int(q[0]):int(q[-1])]**2))); r["note"]=float(note); r["wob"]=0.; r["dr"]=np.ones(len(q)); Z.Z.calib(r); return r
def buzz_cons(k,note=50):
    """a consonant: the recording's own mouth shapes and loudness, its own timing, a steady pulse or noise"""
    x=k["x"]; rng=np.random.default_rng(9); P=BR/(440*2**((note-69)/12)); y=np.zeros(len(x)+1000); Q=[]; PP=[]; t=20.
    while t<len(x)-20:
        j=int(np.argmin(np.abs(k["q"]-t))); v=k["p"][j]>0; st=P if v else 48.; h=mouth_of(frames(x,[t],480 if not v else 600))
        if v: i=int(t); f=t-i; y[i:i+900]+=h*(1-f); y[i+1:i+901]+=h*f
        else:
            e=rng.standard_normal(48)*np.sqrt(1/48.)*3.5; z=np.convolve(h[:300],e); w=x[int(t):int(t)+48]; z*=np.sqrt(np.sum(w**2)/np.sum(z**2)); y[int(t):int(t)+len(z)]+=z
        Q.append(t+(6 if v else 0)); PP.append(P if v else 0.); t+=st
    r=repack(y[:len(x)],Q,PP,k,c0=k["c0"],v0=k["v0"]); i=int(r["v0"]+.05*BR); r["rms"]=float(np.sqrt(np.mean(r["x"][i:i+int(.1*BR)]**2))); Z.Z.calib(r,r["v0"]+.04*BR,r["v0"]+.15*BR); return r
def one(a):
    V,s=a; c={k:tuple(C1[s][k]) for k in OLD} if s in C1 else {}; return Z.build(V,None,{s:NOTES[s]},{s:c})
def choir(n,k,big=False):
    """k singers on this note: men low, women high, each with a head size, a tuning and a lateness of their own (hidden part of the CHOIR voices)"""
    r=np.random.default_rng(n*7+k); nm=k if n<54 else round(k*.75) if n<60 else k//2 if n<67 else round(k*.25); who=[MEN[i%4] for i in range(nm)]+[WOM[i%4] for i in range(k-nm)]; o=r.permutation(np.linspace(-26,26,k)) if k>1 else [0.]; L=[]
    for i,s in enumerate(who): L.append((s,[.97,1.03,1.,1.05,.95,1.02,.98,1.04][i%8]*(1. if i%k<8 else [1.05,.96,1.06,.95][i%4]),float(o[i]),float(r.uniform(0,.04)),float(r.uniform(.8,1.1))/np.sqrt(k)))
    return L+([(s,1.07,float(r.normal()*8)-1200.,.02,.36*np.sqrt(4/m)) for m in(4 if k>8 else 2,) for s in ["m6","m1","m4","m1"][:m]] if big else [])
VOICES=dict(SCAT=dict(who=lambda n:[("m2",1.,0.,0.,1.)]),SCATF=dict(who=lambda n:[("f1",1.,0.,0.,1.)]),BASS=dict(who=lambda n:[("m3",1.,0.,0.,1.)]),CLASSIC=dict(who=lambda n:[("classic",1.,0.,0.,1.)],human=0.,scoop=0.,vib=0.),
 CHOIR=dict(who=lambda n:choir(n,16),vib=10.,scoop=25.,human=.7),BIG=dict(who=lambda n:choir(n,16,True),vib=10.,scoop=25.,human=.7),CHOIR8=dict(who=lambda n:choir(n,8),vib=10.,scoop=25.,human=.7),CHOIR4=dict(who=lambda n:choir(n,4),vib=10.,scoop=25.,human=.7))
CHOIR_SYL="AH OOH OH EH EE|MAH MOO MEE MOH|LA LOO LEE|NO NOO|WAH DOO".split("|"); CLASSIC_SYL="AH OOH OH EH EE|YAH WAH WEE WOW|MAH MEE MOO|LA NO DOO BA".split("|")
def sing(bank,v,y,n,ln,rng,level=.178): d=dict(VOICES[v]); w=d.pop("who")(n); return Z.note(bank,w,y,n,ln,rng,level,**d)
if __name__=="__main__":
    V,L,O=sys.argv[1:4]; b=pickle.load(open(L,"rb"))
    with ProcessPoolExecutor(4) as ex:
        for r in ex.map(one,[(V,s) for s in NOTES]):
            for s,S in r.items():
                lead="m2" if s[0]=="m" else "f1"
                for c in b[lead]["c"]:
                    if c[0]!="@": S["c"].setdefault(c,lead)
                b[s]=S
    m1,m2=b["m1"],b["m2"]; K=dict(v={(v,50):buzz_vowel((m2 if v=="u" else m1)["v"][v,48]) for v in "aeiou"},c={})  # OO from m2: m1's was heard as "ee" (2 - 2.6 kHz 10 dB strong)
    for c in m2["c"]:
        if c[0]!="@": K["c"][c]=buzz_cons(m1["c"][c] if isinstance(m1["c"][c],dict) and c!="LA" else m2["c"][c])
    b["classic"]=K; pickle.dump(b,open(O,"xb")); z=Z.size(b); print("KB (vowels, consonants)",z,"all",sum(map(sum,z.values())))
    for s in NOTES: print(s,{f"{v}{n}":(round(k["note"],1),round(k["wob"])) for (v,n),k in b[s]["v"].items()})
