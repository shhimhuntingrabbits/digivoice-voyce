"""A compact singing synth for Digivoice: PC prototype. Digivoice, AGPL-3.0-or-later.
Voice data: VocalSet (CC BY 4.0). Method: pitch-synchronous overlap-add (Moulines & Charpentier 1990), done live per note.

A singer is stored as: for each vowel about 0.45 s of held sound, for each consonant about 0.2 s, at 24 kHz in 8 bits (mu-law),
plus the place of every vocal-cord pulse. A note makes its own pulses at its own pitch and gives each one the two-period slice of
sound round the nearest stored pulse. So any pitch, bend, glide or vibrato works and the mouth shape stays put; nothing is stored per key."""
import os,sys; H=os.path.dirname(os.path.abspath(__file__)); V2=os.path.join(H,"..","vocalset_v2_261219"); ST=os.path.join(H,"..","vocalset_study_261219")
for p in (V2,ST): sys.path.insert(0,p)
import numpy as np, pickle, vt
BR,SR=24000,48000; CONS=["BA","DA","DOO","LA","NA","NO","MEE"]; VOW="aeiou"
SYL={"AH":(None,"a"),"OOH":(None,"u"),"EE":(None,"i"),"OH":(None,"o"),"EH":(None,"e"),"BA":("BA","a"),"DA":("DA","a"),"DOO":("DOO","u"),"LA":("LA","a"),"NA":("NA","a"),"NO":("NO","o"),"MEE":("MEE","i"),
     "WAH":(None,"uoa"),"BAP":("BA","a"),"DAP":("DA","a"),"DOOT":("DOO","u"),"BOP":("BA","o"),"DOOWAH":("DOO","uoa"),"DOOM":("DOO","u"),"BOM":("BA","o"),"BOO":("BA","u")}
END={"BAP":"p","DAP":"p","BOP":"p","DOOWAH":"p","DOOT":"t","DOOM":"m","BOM":"m"}
MU=255.
def mulaw(x): return np.round(np.sign(x)*np.log1p(MU*np.abs(x))/np.log1p(MU)*127).astype(np.int8)
def unmu(b): y=b/127.; return np.sign(y)*np.expm1(np.abs(y)*np.log1p(MU))/MU
def build(V,singers,notes,donors,eight=True):
    """singers: name -> list of recorded notes to keep (low, high register); donors: singer -> whose consonants it uses"""
    a=sys.argv; sys.argv=["build2",V,"-"]; import build2 as X; sys.argv=a; X.setup(1.,0.); B=X.B; bank={}
    def pack(x,m,extra):
        y=vt.resample(x[:len(x)//4*4],.25); g=.98/np.abs(y).max(); m=m[(m[:,0]>0)&(m[:,0]<len(x)-1)]; d=mulaw(y*g); q=unmu(d) if eight else y*g
        return dict(x=q,q=m[:,0]/4,p=m[:,1]/4,bytes=len(d)+3*len(m)+16,**extra)
    for s in singers:
        S=dict(v={},c={})
        for n in singers[s]:
            for v in VOW:
                best=None
                x,m,f=B.tone(s,v,n,"straight"); pit=lambda m:69+12*np.log2(X.SR/np.median(m[:,1])/440)
                if abs(pit(m)-n)>3:                           # this take never holds the note: use the louder take if that one does
                    x2,m2,f2=B.tone(s,v,n,"forte")
                    if abs(pit(m2)-n)<3: x,m,f=x2,m2,f2
                for _ in (0,):
                    L=min(len(x),int(.45*X.SR))
                    e=np.array([np.sqrt(np.mean(x[i:i+L]**2)) for i in range(0,len(x)-L+1,2400)]); 
                    def rough(i): z=x[i:i+L]; w=2400; r=[np.sqrt(np.mean(z[k:k+w]**2)) for k in range(0,L-w,w)]; return np.std(np.log(np.array(r)+1e-9))
                    i=min(range(int(min(.1*X.SR,max(0,len(x)-L))),max(1,len(x)-L+1),4800),key=rough,default=0); z=x[i:i+L]; mm=m[(m[:,0]>=i)&(m[:,0]<i+L)]-[i,0]
                    k=pack(z,mm,{}); k["rms"]=float(np.sqrt(np.mean(k["x"]**2))); k["note"]=float(69+12*np.log2(BR/np.median(k["p"])/440)); calib(k); S["v"][v,n]=k
        for c in CONS:
            o=donors.get((s,c),donors.get(s,s))
            if o!=s: S["c"][c]=o; continue
            x,m,f,c0,v0=B.attack(s,c); z=x[:int(v0+.20*X.SR)]; k=pack(z,m,dict(c0=c0/4,v0=v0/4)); i=int(k["v0"]+.05*BR); k["rms"]=float(np.sqrt(np.mean(k["x"][i:i+int(.1*BR)]**2))); calib(k,k["v0"]+.04*BR,k["v0"]+.16*BR); S["c"][c]=k
        bank[s]=S
    return bank
def size(bank): return {s:(sum(k["bytes"] for k in S["v"].values()),sum(k["bytes"] for k in S["c"].values() if isinstance(k,dict))) for s,S in bank.items()}
def slice_(k,j,size,frac,voiced=True,src=None):
    """two periods round stored pulse j, read at `size` (above 1 = bigger head)"""
    q=k["q"][j] if src is None else src; h=(k["p"][j] if voiced and k["p"][j] else .006*BR)*2*size; n=np.arange(-int(h),int(h)+1); t=q+(n-frac)/(2*size); i=np.clip(np.floor(t).astype(int),1,len(k["x"])-3); f=np.clip(t-i,0,1); x=k["x"]; a,b,c,d=x[i-1],x[i],x[i+1],x[i+2]
    return (b+.5*f*(c-a+f*(2*a-5*b+4*c-d+f*(3*(b-c)+d-a))))*(.5+.5*np.cos(np.pi*np.clip((n-frac)/h,-1,1)))
def stream(bank,s,syl,cents,ln,rng,size=1.,human=.7,vowels=None,morph=None,reg=None):
    """one singer. cents(t) = pitch in cents above A4 = 440; t = 0 is the vowel's start. -> samples from t = -0.12 s"""
    c,vs=SYL[syl]; vs=vowels or vs; S=bank[s]; pre=int(.12*SR); N=pre+int(ln*SR); y=np.zeros(N+4000); C=S["c"][c] if c else None; 
    if isinstance(C,str): C=bank[C]["c"][c]
    n0=float(cents(0.05))/100+69; regs=sorted({n for _,n in S["v"]}); r=reg or min(regs,key=lambda q:abs(q-n0-(2.5 if regs[0]<55 else -1.))); join,jl=((0.,.035) if c=="MEE" else (.07,.07))
    W=[S["v"][v,r] for v in vs]; J=[int(rng.integers(len(w["q"])//4,3*len(w["q"])//4)) for w in W]; D=[1]*len(W); med=[np.median(w["p"]) for w in W]
    if C: t=(C["c0"]-C["v0"])/BR-.012; t=max(t,-.119)
    else: t=0.
    ph=0.
    while t<ln:
        i=int(np.floor((t+.12)*SR)); fr=(t+.12)*SR-i; wa=float(np.clip(1-(t-join)/jl,0,1)) if C else 0.; voiced=True; f0=440*2**(float(cents(t))/1200)
        if wa>0:
            st=C["v0"]+t*BR; j=int(np.argmin(np.abs(C["q"]-st))); voiced=C["p"][j]>0; g=slice_(C,j,size if voiced else 1.,fr,voiced,None if voiced else st); fade=np.clip((t-(C["c0"]-C["v0"])/BR+.012)/.010,0,1); add(y,i,g*wa*fade*(gain(C,j,f0) if voiced else .72/C["rms"]))
        if wa<1 and voiced:
            m=(morph(t) if morph else (np.clip((t-(.02 if c is None else .13))/.10,0,1)*(len(W)-1) if len(W)>1 else 0.)); a=int(min(m,len(W)-1)); 
            for k in {a,min(a+1,len(W)-1)}:
                w=(1-(m-a)) if k==a else (m-a)
                if k==a and a==len(W)-1: w=1.
                if w>0: add(y,i,slice_(W[k],J[k],size,fr)*(1-wa)*w*gain(W[k],J[k],f0))
            p=W[a]["p"][J[a]]; f0*=(med[a]/p)**human                          # the singer's own small drift and unevenness, kept
            for k in range(len(W)):
                u=len(W[k]["q"]); J[k]+=D[k]*int(rng.random()<BR/(W[k]["p"][J[k]]*f0))      # move through the recording at about its own speed, back and forth
                if J[k]>=u-2: J[k]=u-2; D[k]=-1
                elif J[k]<=1: J[k]=1; D[k]=1
                elif rng.random()<.004: D[k]=-D[k]
        t+=1/f0 if voiced else .006
    y=y[:N]
    if not C: a=pre; y[:a]=0; b=int(.03*SR); y[a:a+b]*=np.sin(np.linspace(0,np.pi/2,b))**2
    return y
RAT=np.array([.4,.5,.63,.8,1.,1.26,1.6,2.,2.6])
def calib(k,lo=0,hi=None):
    """the level each stored sound comes out at when its pitch is moved by these ratios -> 9 gains, so every pitch is equally loud"""
    J=[j for j in range(1,len(k["q"])-1) if k["p"][j]>0 and k["q"][j]>=lo and (hi is None or k["q"][j]<hi)]; G=[]
    for R in RAT:
        P=np.median(k["p"][J])*2/R; y=np.zeros(int(.35*SR)); t=600.; a=0.
        while t<len(y)-600: j=J[int(abs((a+len(J)-1)%(2*len(J)-2 or 1)-(len(J)-1)))] if len(J)>1 else J[0]; add(y,int(t),slice_(k,j,1.,t-int(t))); t+=P; a+=max(1./R,.0)
        G.append(1/np.sqrt(np.mean(y[2400:-2400]**2)))
    k["cal"]=np.array(G)
def gain(k,j,f0): return float(np.interp(np.log(k["p"][j]*f0/BR),np.log(RAT),k["cal"]))
def add(y,c,g):
    h=len(g)//2; a=c-h
    if a<0: g=g[-a:]; a=0
    g=g[:max(0,len(y)-a)]; y[a:a+len(g)]+=g
def lows(y,F=(230,450,1000,2400)):
    Y=np.fft.rfft(y,len(y)+4096); fr=np.fft.rfftfreq(len(y)+4096,1/SR); return [np.fft.irfft(Y/np.sqrt(1+(fr/f)**6),len(y)+4096)[:len(y)] for f in F]+[y]
def mouth(y,cut):
    """one moving low-pass per voice = the lips: cut(t) from 0 (shut, only a hum gets out) to 4 (open)"""
    L=lows(y); c=np.clip(cut,0,4); o=np.zeros(len(y))
    for k in range(5): o+=L[k]*np.clip(1-np.abs(c-k),0,1)
    return o
def note(bank,who,syl,n,ln,rng,level=1.,tone=4.,vib=0.,scoop=0.,glide=None,cents=None,**k):
    """a whole voice: one or more singers, lips, release. ln = key held (s). who = [(singer, size, cents off, late s, gain)...]"""
    end=END.get(syl); body=max(ln,{"p":.15,"t":.15,"m":.18}.get(end,0.)); body=max(body,.36) if syl=="DOOWAH" else .20 if end=="m" else body; tail={"p":.0,"t":.0,"m":max(ln-.2,0.)+.45,None:.07}[end]; T=body+tail; o=np.zeros(int(.12*SR)+int(T*SR)+int(.06*SR))
    for s,size,off,late,g in who:
        q,dr=rng.uniform(0,6.28),rng.uniform(.5,.9); rate=rng.uniform(4.8,5.8); vv=vib*rng.uniform(.6,1.3) if len(who)>1 else vib; d2=rng.normal()*4 if len(who)>1 else 0
        base=cents or (lambda t:(n-69)*100.); f=lambda t:base(t)+off+d2*np.sin(6.28*dr*t+q)+vv*np.clip((t-.3)/.3,0,1)*np.sin(6.28*rate*t+q)-scoop*np.exp(-max(t,0)/.028)
        y=stream(bank,s,syl,f,T,rng,size=size,**k); a=int(late*SR); o[a:a+len(y)]+=y[:len(o)-a]*g
    t=np.arange(len(o))/SR-.12; cut=np.full(len(o),float(tone)); c=SYL[syl][0]
    if c=="BA": cut=np.clip((t+.006)/.030,0,1)*tone; o*=np.where(t<-.06,0,np.where(t<0,.75,1.)); 
    if end in("p","m"): cut=np.minimum(cut,tone*(1-np.clip((t-body+.05)/.05,0,1)))
    o=mouth(o,cut)
    if end=="m": o*=np.where(t>body,.8*np.exp(-np.clip(t-body,0,None)/.16),1)*np.clip((T-t)/.1,0,1)
    elif end: o*=np.clip((body-t)/(.016 if end=="t" else .022),0,1)
    else: o*=np.clip((T-t)/tail,0,1)**2
    return o*level
