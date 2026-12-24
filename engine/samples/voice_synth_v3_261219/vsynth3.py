"""The compact singing synth, version 3 (PC prototype; from ../voice_synth_v2_261219/vsynth2.py).
New: closed syllables last longer and end in a soft real P or T; WOW opens wide and closes slowly; K T P before any vowel; short French words
(chains of syllables inside one note); per-syllable settings from tuned.json, found with judge.py. Version 2's notes:
(PC prototype). Digivoice, AGPL-3.0-or-later. Voice data: VocalSet (CC BY 4.0).
Version 1: ../voice_synth_261219/vsynth.py. Changed after the owner found the new syllables distorted and wobbly:
- each consonant is a real one sung before (nearly) the same vowel; a borrowed one hands over to its vowel at once, not after 70 ms;
- vowels come from VocalSet's slow scales as well, so a recording at most about 2-3 semitones away is always used;
- the singer's own wobble is mostly taken out (it was looped, which sounds like vibrato); periods are read in an even order;
- stored sound is brightened before the 8-bit squeeze and darkened after it: less hiss;
- H = noise through the singer's own "eh" mouth shape; SH, S, K = short clips played as recorded."""
import sys,os; H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(H,"..","voice_synth_261219"))
import vsynth as Z, numpy as np, json, vt
BR,SR=Z.BR,Z.SR; PRE=.14; add,gain,slice_=Z.add,Z.gain,Z.slice_
# syllable: (consonant or None, vowels, when each vowel is reached (s), (start, length) of the hand-over from the consonant's recording)
OWN=(.07,.07); QUICK=(.012,.040); NAS=(-.018,.026)
def S_(c,v,t=None,j=OWN): return (c,v,t,j)
DIP=("rel",.45,.95)                                                       # a closing glide (day, way, hey, wow): over the last part of the note
SYL={"AH":S_(None,"a"),"OOH":S_(None,"u"),"EE":S_(None,"i"),"OH":S_(None,"o"),"EH":S_(None,"e"),
 "BA":S_("BA","a"),"DA":S_("DA","a"),"LA":S_("LA","a"),"NA":S_("NA","a"),"NO":S_("NO","o"),"MEE":S_("MEE","i",None,NAS),
 "DOO":S_("DOH","u",None,(.03,.05)),"DOH":S_("DOH","o"),"DEE":S_("DEE","i"),"DAY":S_("DEE","ei",DIP,(.0,.035)),"DWEE":S_("DOH","uei",[.03,.075,.12],QUICK),"DWAH":S_("DOH","uoa",[.03,.07,.11],QUICK),
 "BOO":S_("BOH","u",None,QUICK),"BEE":S_("BEE","i"),"BOH":S_("BOH","o"),"BOW":S_("BA","au",DIP),
 "LOO":S_("LA","u",None,NAS),"LEE":S_("LEE","i"),"NOO":S_("NO","u",None,NAS),"MAH":S_("MEH","a",None,QUICK),"MOH":S_("MEH","o",None,NAS),"MOO":S_("MEH","u",None,NAS),
 "YAH":S_("YOH","a",None,(.02,.05)),"YOH":S_(None,"ieo",[.03,.06,.10]),"WEE":S_(None,"uei",[.03,.07,.11]),"WAH":S_(None,"uoa",[.03,.07,.11]),"WAY":S_(None,"uoei",("w",.45,.95)),"WOW":S_(None,"uoaou",("wow",)),
 "HEY":S_("@H","ei",DIP),"HAH":S_("@H","a"),"SHOO":S_("@SH","u"),"SKEE":S_("@SK","i"),
 "TEH":S_("TEH","e"),"PAH":S_("PAH","a"),"KAH":S_("KAH","a"),"KOO":S_("KOH","u",None,QUICK),"KOH":S_("KOH","o"),"TWAH":S_("TEH","uoa",[.03,.07,.11],QUICK),"MWAH":S_("MEH","uoa",[.04,.08,.12],NAS),
 "SHAH":S_("@SH","a"),"SEE":S_("@S","i"),"BEH":S_("BEH","e"),"NOHN":S_("NO","o"),"KEE":S_("KAH","i",None,QUICK),"DOUX":S_("DOH","u",None,(.03,.05))}
OPEN_O=("at",.5)                                                          # "o" as in "bop": half way from a to o
SYL.update(BAP=SYL["BA"],DAP=SYL["DA"],BOP=S_("BA","ao",OPEN_O),DOOT=SYL["DOO"],DOOM=SYL["DOO"],BOM=S_("BA","ao",("at",.6)),BOOP=SYL["BOO"],DOOWAH=S_("DOH","uoa",[.10,.16,.22],(.03,.05)))
END=dict(Z.END,BOOP="p"); END.pop("DOOWAH"); CLOSE=dict(p=.22,t=.24,m=.26)             # the shortest vowel a closed syllable gets (s); a longer note makes it longer
LIPW={"WAH","WEE","WOW","WAY"}                                            # these begin with a real W: quieter while the lips are round
# French words from the same sounds: (syllable, how long it lasts before the next one) ...; the last one lasts as long as the note
WORDS=dict(OUI=[("WEE",0)],NON=[("NOHN",0)],MOI=[("MWAH",0)],TOI=[("TWAH",0)],ALLO=[("AH",.17),("LOH",0)],AMI=[("AH",.17),("MEE",0)],ICI=[("EE",.17),("SEE",0)],COUCOU=[("KOO",.19),("KOO",0)],
 CHAT=[("SHAH",0)],CHOU=[("SHOO",0)],DOUX=[("DOUX",0)],BEAU=[("BOH",0)],BEBE=[("BEH",.19),("BEH",0)],MIDI=[("MEE",.18),("DEE",0)],CADEAU=[("KAH",.18),("DOH",0)],PAPA=[("PAH",.18),("PAH",0)])
SYL["LOH"]=S_("LA","o",None,NAS); TUNE={}                                # (singer or "", syllable) -> settings that replace the table's: c, join, jl, cg (consonant level), vs
_t=os.environ.get("VOX_TUNE") or os.path.join(H,"tuned.json")         # VOX_TUNE=none: the table's own settings
if os.path.exists(_t): TUNE={tuple(k.split("/")):v for k,v in json.load(open(_t)).items()}
LIKE=dict(classic="m2",**{s:"m2" for s in("m1","m4","m6","m8")},**{s:"f1" for s in("f2","f3","f5","f7")})      # whose settings the choir singers and Classic follow
def tuned(s,syl): return dict(TUNE.get(("",syl),{}),**(TUNE.get((s,syl)) or TUNE.get((LIKE.get(s,s),syl),{})))
CLIP=dict(m=dict(SH=("caro",13.17,13.295),S=("caro",8.155,8.25),K=("caro",4.165,4.225)),f=dict(SH=("caro",13.315,13.43),S=("caro",8.34,8.46),K=("caro",4.28,4.345)))
HELD=("long_straight","scales_straight"); _L={}
def takes(V,B,s,v):
    """every steady note this singer holds on this vowel: (note, start, end, wobble in cents, file)"""
    if (s,v) in _L: return _L[s,v]
    L=[]
    for k in HELD:
        p=f"{V}/{s}_{k}_{v}.wav"
        if not os.path.exists(p): continue
        x,sr=vt.rd(p); f,e=vt.track(x,sr); m=np.where(f>0,69+12*np.log2(np.maximum(f,1)/440),0); i=0
        while i<len(m):
            if not m[i]: i+=1; continue
            j=i
            while j+1<len(m) and m[j+1] and abs(m[j+1]-np.median(m[max(i,j-40):j+1]))<.8: j+=1
            if j-i>=84:                                                    # the steadiest 0.36 s inside it
                w=72; a=min(range(i+6,j-w-5,4),key=lambda q:np.std(m[q:q+w])+.5*np.std(np.log(e[q:q+w]+1e-6))) if j-w-5>i+6 else i+6; z=m[a:a+w]; L.append((float(np.median(z)),a*.005+.02,(a+w)*.005+.02,float(np.std(z)*100),p))
            i=j+1
    _L[s,v]=L; return L
PE=.85
SHUT=dict(p=dict(a="BA",o="BOH",u="BOH"),m=dict(a="BA",o="BOH",u="BOH"),t=dict(a="DA",o="DOH",u="DOH"))   # whose start, read backwards, makes the mouth close
ROUND=dict(WAH=(0.,.13,.7),WEE=(0.,.12,.7),WAY=(0.,.13,.7),WOW=(0.,.15,.7),DWEE=(.02,.11,.6),DWAH=(.02,.12,.6),DOOWAH=(.13,.14,.6),TWAH=(.0,.13,.6),MWAH=(.0,.14,.6))   # W: the mouth shape itself slides open (start, length, how far)
def pack(x,m,B,eight=True,**extra):
    y=vt.resample(x[:len(x)//4*4],.25); m=m[(m[:,0]>0)&(m[:,0]<len(x)-1)]; h=np.append(y[0],y[1:]-PE*y[:-1]); g=.98/np.abs(h).max(); d=Z.mulaw(h*g); q=(Z.unmu(d) if eight else h*g); o=np.zeros(len(q)); a=0.
    for i,c in enumerate(q.tolist()): a=c+PE*a; o[i]=a
    return dict(x=o,q=m[:,0]/4,p=m[:,1]/4,bytes=len(d)+3*len(m)+16,**extra)
def build(V,W,singers,cons,eight=True):
    """singers: name -> notes to keep per vowel; cons: singer -> {consonant: (song, start, onset) or another singer's name}"""
    a=sys.argv; sys.argv=["build2",V,"-"]; import build2 as X; sys.argv=a; X.setup(1.,0.); B=X.B; bank={}
    for s in singers:
        S=dict(v={},c={})
        for v in "aeiou":
            T=takes(V,B,s,v)
            for n in singers[s]:
                t=min(T,key=lambda q:abs(q[0]-n)+q[3]/25); x=B.seg(t[4],t[1],t[2]); m,f=B.marks(x); m=m[m[:,1]>0]; k=pack(x,m,B,eight); k["rms"]=float(np.sqrt(np.mean(k["x"]**2))); k["note"]=float(69+12*np.log2(BR/np.median(k["p"])/440)); k["wob"]=t[3]
                p=k["p"]; w=np.ones(9)/9; pp=np.pad(p,4,mode="edge"); k["dr"]=np.convolve(pp,w,"valid")/np.median(p)       # slow drift only; the fast part is left out
                Z.calib(k); S["v"][v,n]=k
        for c,q in cons[s].items():
            if isinstance(q,str): S["c"][c]=q; continue
            g,c0,v0=q; c0=min(c0,v0-(.045 if c[0] in "BD" else .05)); a0=max(0,c0-.02); x=B.seg(f"{V}/{s}_{g}_straight.wav",a0,v0+.22); m,f=B.marks(x); k=pack(x,m,B,eight,c0=(c0-a0)*BR,v0=(v0-a0)*BR); i=int(k["v0"]+.05*BR); k["rms"]=float(np.sqrt(np.mean(k["x"][i:i+int(.1*BR)]**2))); Z.calib(k,k["v0"]+.04*BR,k["v0"]+.15*BR); S["c"][c]=k
        if s in("m2","f1"):
            for c,(g,a0,b0) in CLIP[s[0]].items():
                x=B.seg(f"{V}/{s}_{g}_straight.wav",a0,b0); y=vt.resample(x[:len(x)//2*2],.5); r=np.sqrt(np.mean(B.seg(f"{V}/{s}_{g}_straight.wav",b0+.06,b0+.2)**2)); S["c"]["@"+c]=dict(clip=y/r,bytes=len(y)//2)
            L=[]                                                          # the singer's "eh" mouth shape, smoothed, for H
            k=S["v"]["e",singers[s][len(singers[s])//2]]; x=k["x"]; F=np.array([np.abs(np.fft.rfft(x[i:i+1024]*np.hanning(1024)))**2 for i in range(0,len(x)-1024,512)]).mean(0); c=np.fft.irfft(np.log(F+1e-12)); c[26:-25]=0; S["h"]=np.exp(np.fft.rfft(c).real/2)
        bank[s]=S
    return bank
def size(b): return {s:(round(sum(k["bytes"] for k in S["v"].values())/1024),round(sum(k["bytes"] for k in S["c"].values() if isinstance(k,dict))/1024)) for s,S in b.items()}
def breath(S,rng,dur=.10):
    """H: noise through the mouth shape, rising, gone soon after the voice starts"""
    n=int(dur*BR); w=rng.standard_normal(n+2048); f=np.arange(513)*BR/1024; E=S["h"]*np.sqrt(1/(1+(500/np.maximum(f,1))**2))*(1+f/2500); o=np.zeros(n+2048)
    for i in range(0,n+1024,256): o[i:i+1024]+=np.fft.irfft(np.fft.rfft(w[i:i+1024]*np.hanning(1024))*E)*np.hanning(1024)
    o=o[512:512+n]; o/=np.sqrt(np.mean(o**2)); t=np.arange(n)/n; return np.interp(np.arange(2*n)/2,np.arange(n),o*np.interp(t,[0,.35,.75,1],[0,.8,1,0]))
def reach(spec,k,ln,c,glide=None,wow=None,first=2):
    """time -> position along the vowels"""
    if k==1: return lambda t:0.
    if glide:                                                             # a real W or Y: (when the mouth starts to open, how long that takes), held closed before it
        a,d=glide; n=first; P,Y=list(np.linspace(a,a+d,n+1)),list(range(n+1))
        if spec and spec[0]=="wow": q=float(np.clip(ln,.36,1.)); e,o,u,z=wow or (.35,.75,.98,3.6); P,Y=P+[max(e*q,a+d+.01),max(o*q,a+d+.06),max(u*q,a+d+.09)],Y+[n,n+1,z-2+n]
        elif spec and spec[0]=="w": P,Y=P+[max(min(spec[1]*ln,.32),a+d+.02),max(min(spec[2]*ln,.48),a+d+.14)],Y+[n,n+1]
        return lambda t:float(np.interp(t,P,Y))
    if spec[0]=="at": return lambda t:spec[1]
    if spec[0]=="wow":                                                    # W, wide open, then round the O slowly to a weak "oo"
        q=float(np.clip(ln,.36,1.)); P,Y=[.05,.09,.14,.40*q,.62*q,.95*q],[0,1,2,1.95,3,4]; return lambda t:float(np.interp(t,P,Y))
    if isinstance(spec,tuple):
        a,b=max(.10,spec[1]*ln),max(.20,spec[2]*ln); a=min(a,.32); b=min(b,a+.16)
        if spec[0]=="rel": P,Y=[a,b],[0,1]
        else: P,Y=[.03,.07,.11,max(a,.14),max(b,.26)],[0,1,2,2,3]
    else: P,Y=spec,list(range(len(spec)))
    if isinstance(spec,tuple) and spec[0]=="w" and k==4: pass
    return lambda t:float(np.interp(t,P,Y))
def stream(bank,s,syl,cents,ln,rng,size=1.,human=.35,reg=None,body=None,tune=None,end=None):
    """one singer. cents(t) = pitch in cents from A4; t = 0 is the vowel's start -> samples from t = -PRE"""
    c,vs,tm,(join,jl)=SYL[syl]; S=bank[s]; T=tuned(s,syl); T.update(tune or {}); tm=tuple(T["tm"]) if "tm" in T else tm; c=T.get("c",c) or None; vs=T.get("vs",vs); join=T.get("join",join); jl=T.get("jl",jl); cg=T.get("cg",1.); pre=int(PRE*SR); y=np.zeros(pre+int(ln*SR)+4000); clip=c and c[0]=="@"; C=S["c"][c] if c and not clip else None
    if isinstance(C,str): C=bank[C]["c"][c]
    n0=float(cents(.12))/100+69; regs=sorted({n for _,n in S["v"]}); r=reg or min(regs,key=lambda q:abs(q-n0)); W=[S["v"][v,r] for v in vs]; J=[float(rng.integers(len(w["q"])//4,3*len(w["q"])//4)) for w in W]; D=[1]*len(W); gl=T.get("gl"); ld=gl[0] if gl and not c else 0.; morph=reach(tm,len(W),body or ln,c,(gl[1],gl[2]) if gl else None,T.get("wow"),1 if vs[:2] in("oa","ia") else 2)
    rd=T.get("w",ROUND.get(syl)); rd=(gl[1],gl[2],rd[2]) if gl and rd else rd; E=M=None
    if end:
        g=lambda q: bank[S["c"][q]]["c"][q] if isinstance(S["c"][q],str) else S["c"][q]
        E=g(T.get("shut",SHUT[end].get(vs[-1],"BA"))); M=g("MEH") if end=="m" else None
    BT=body or ln; CL=T.get("cl",.075)
    t=max((C["c0"]-C["v0"])/BR-.010,-PRE+.002) if C else -ld
    while t<ln:
        i=int(np.floor((t+PRE)*SR)); fr=(t+PRE)*SR-i; wa=float(np.clip(1-(t-join)/jl,0,1)) if C else 0.; lg=cg+(1-cg)*float(np.clip((t-.005)/.02,0,1)) if C else 1.; voiced=True; f0=440*2**(float(cents(t))/1200)
        if wa>0:
            st=C["v0"]+t*BR; j=int(np.argmin(np.abs(C["q"]-st))); voiced=C["p"][j]>0; g=lg*slice_(C,j,size if voiced else 1.,fr,voiced,None if voiced else st); fade=np.clip((t-(C["c0"]-C["v0"])/BR+.010)/.008,0,1); add(y,i,g*np.sqrt(wa)*fade*(gain(C,j,f0) if voiced else .72/C["rms"]) if 0<wa<1 else g*fade*(gain(C,j,f0) if voiced else .72/C["rms"]))
        we=float(np.clip((t-BT+CL)/.03,0,1)) if E else 0.
        if we>0:
            if t>=BT-.004 and not M: break
            wm=float(np.clip((t-BT+.012)/.02,0,1)) if M else 0.; j=int(np.argmin(np.abs(E["q"]-(E["v0"]+max(BT-t,.003)*BR))))
            if E["p"][j]>0 and wm<1: add(y,i,slice_(E,j,size,fr)*np.sqrt(we)*np.sqrt(1-wm)*gain(E,j,f0))
            if wm>0:                                                      # the hum of a real M, held by walking there and back
                A=M["c0"]+.012*BR; U=max(A+.02*BR,M["v0"]-.012*BR); x=(max(t-BT,0)*BR)%(2*(U-A)); j=int(np.argmin(np.abs(M["q"]-(U-x if x<U-A else A+x-(U-A))))); 
                if M["p"][j]>0: add(y,i,slice_(M,j,size,fr)*np.sqrt(wm)*gain(M,j,f0))
        if wa<1 and voiced and we<1:
            m=morph(t); a=int(min(m,len(W)-1)); b=min(a+1,len(W)-1); fm=m-a
            for k,w in {a:1-fm,b:fm}.items() if b!=a else ((a,1.),):
                if w>0: 
                    sz=size*(1+rd[2]*.5*(1+np.cos(np.pi*np.clip((t-rd[0])/rd[1],0,1)))) if rd and vs[k]!="u" else size
                    if syl=="WOW" and k==(q_:=vs.index("a")): sz*=1+.35*float(np.clip(m-q_,0,1))
                    add(y,i,slice_(W[k],int(J[k]),sz,fr)*np.sqrt((1-wa)*(1-we))*w*gain(W[k],int(J[k]),f0))
            f0*=W[a]["dr"][int(J[a])]**-human
            for k,w in enumerate(W):                                      # an even walk through the recording, there and back
                u=len(w["q"])-2; J[k]+=D[k]*BR/(w["p"][int(J[k])]*f0)
                if J[k]>=u: J[k]=2*u-J[k]-.01; D[k]=-1
                elif J[k]<1: J[k]=2-J[k]; D[k]=1
                J[k]=float(np.clip(J[k],1,u))
        t+=1/f0 if voiced else .006
    y=y[:pre+int(ln*SR)]
    if not C: b=int((.045 if clip else max(.025,.6*ld))*SR); pp=pre-int(ld*SR); y[:pp]=0; y[pp:pp+b]*=np.sin(np.linspace(0,np.pi/2,b))**2
    if clip:
        q=S["c"]; e=pre
        def put(z,end,g):
            z=z*g; n=min(96,len(z)//4); z[:n]*=np.linspace(0,1,n); z[-n:]*=np.linspace(1,0,n); a=int(end*SR)+pre-len(z); k=max(0,-a); y[a+k:a+len(z)]+=z[k:]
        if c=="@H": put(breath(S,rng),.035,.33*cg)
        else:
            q=q if "@SH" in q else bank["m2"]["c"]
            if c=="@SH": put(q["@SH"]["clip"].copy(),.004,.9*cg)
            elif c=="@S": put(q["@S"]["clip"].copy(),.004,.8*cg)
            else: z=q["@K"]["clip"]; put(q["@S"]["clip"][-int(.07*SR):].copy(),-.062,.9); put(z[:int(.042*SR)].copy(),.004,1.1)
    return y
def release(S,bank,end,clean=False):
    """the small puff after a closing P or T, from the singer's own recording"""
    c=S["c"].get(dict(p="PAH",t="TEH")[end]); c=bank[c]["c"][dict(p="PAH",t="TEH")[end]] if isinstance(c,str) else c
    if c is None: return None
    if clean:                                                             # only the burst and its breath, before the voice comes back; nothing below 1 kHz (2026-12-20: the voice coming back was a hiccup)
        m=int(min(q for q,p in zip(c["q"],c["p"]) if p>0)-.006*BR); a=np.append(np.zeros(240),c["x"][:m]); X=np.fft.rfft(a,4*len(a)); f=np.fft.rfftfreq(4*len(a),1/BR); a=np.fft.irfft(X/(1+(1000/np.maximum(f,1))**6)**.5,4*len(a))[:len(a)]
        n=len(a); k=int(np.argmax(np.abs(a))); a*=np.exp(-np.clip(np.arange(n)-k,0,None)/(.014*BR)); a[-120:]*=np.linspace(1,0,120); a=a[max(0,k-96):]; a[:24]*=np.linspace(0,1,24); n=len(a); z=np.interp(np.arange(2*n)/2,np.arange(n),a); return z/np.abs(z).max()
    a=c["x"][max(0,int(c["v0"]-.035*BR)):int(c["v0"])].copy(); a-=a.mean(); n=len(a); a[:24]*=np.linspace(0,1,24); a*=np.exp(-np.clip(np.arange(n)-int(np.argmax(np.abs(a))),0,None)/(.010*BR)); a[-48:]*=np.linspace(1,0,48); z=np.interp(np.arange(2*n)/2,np.arange(n),a); return z/np.abs(z).max()
PUFF=dict(p=.30,t=.42)
def note(bank,who,syl,n,ln,rng,level=1.,tone=4.,vib=0.,scoop=20.,cents=None,tune=None,**k):
    if syl in WORDS and len(WORDS[syl])>1: return word(bank,who,syl,n,ln,rng,level,tone=tone,vib=vib,scoop=scoop,cents=cents,**k)
    if syl in WORDS: syl,_=WORDS[syl][0]
    T0=dict(TUNE.get(("",syl),{})); T0.update(tune or {}); TT=tuned(who[0][0],syl); TT.update(tune or {}); T0.update({q:TT[q] for q in ("gap","puff","min","ext","clean") if ("art" in TT or "clean" in TT) and q in TT}); end=END.get(syl); body=max(ln+T0.get("ext",0.),T0.get("min",CLOSE.get(end,0.)) if ln>=.08 or not end else .17); body=max(body,.36) if syl=="DOOWAH" else min(body,.5) if end=="m" else body; tail={"p":.11,"t":.11,"m":max(ln-body,0.)+.40,None:.07}[end]; T=body+tail; o=np.zeros(int(PRE*SR)+int(T*SR)+int(.06*SR)); P=np.zeros(len(o))
    for s,size,off,late,g in who:
        q=rng.uniform(0,6.28); rate=rng.uniform(4.8,5.6); dr=rng.uniform(.3,.6); base=cents or (lambda t:(n-69)*100.)
        f=lambda t:base(t)+off+3*np.sin(6.28*dr*t+q)+vib*np.clip((t-.45)/.4,0,1)*np.sin(6.28*rate*t+q)-scoop*np.exp(-max(t,0)/.028)
        y=stream(bank,s,syl,f,T,rng,size=size,body=body,tune=tune,end=end,**k); a=int(late*SR); o[a:a+len(y)]+=y[:len(o)-a]*g
        if end in PUFF:
            z=release(bank[s],bank,end,T0.get("clean",False))
            if z is not None: a=int((PRE+body+T0.get("gap",.045)+late)*SR); P[a:a+len(z)]+=z[:len(P)-a]*g*PUFF[end]*T0.get("puff",1.)*3.
    t=np.arange(len(o))/SR-PRE; cut=np.full(len(o),float(tone))          # no "lips" at the start: every B is a real one, and the lips were muffling its burst
    if end=="p": cut=np.minimum(cut,tone*(1-np.clip((t-body+.02)/.02,0,1)))
    if cut.min()<tone: o=Z.mouth(o,cut)
    elif tone<4: o=Z.mouth(o,cut)
    if syl=="NOHN": o=nasal(o)
    if "art" in TT: o=articulate(o,t,body,TT["art"],end,release(bank[who[0][0]],bank,"t" if TT["art"]["k"]=="D" else "p") if TT["art"]["k"] else None)
    o*=np.where(t>.10,1-.25*np.clip((t-.10)/.5,0,1),1.)                   # a sung note eases off a little
    gl=TT.get("gl")
    if syl in LIPW: o*=np.interp(t,[gl[1]-.02,gl[1]+.35*gl[2],gl[1]+gl[2]],[gl[3],.5+.5*gl[3],1.]) if gl else np.interp(t,[0,.05,.13],[.42,.55,1.])
    if syl=="WOW": q=float(np.clip(ln,.36,1.)); o*=np.interp(t,[.10,.18,.60*q,.95*q],[1.,1.3,1.35,.7])       # the weight sits on the open middle
    if end=="m": o*=np.where(t>body,np.exp(-np.clip(t-body,0,None)/.30),1)*np.clip((T-t)/.12,0,1)
    elif end: of=TT.get("off",.010); o*=np.clip((body+.004-t)/of,0,1); o+=P
    else: o*=np.clip((T-t)/tail,0,1)**2
    return o*level
def articulate(o,t,body,a,end,burst):
    """clearer speech for a dark voice (the bass, 2026-12-20). a: k = "D", "B" or "" (how it starts), lo = how strong the moving colour is, ln = how long it lasts (s),
    bu = level of the burst, pr = presence (dB, 900-2400 Hz), ac = accent of the first moment (dB). D: the second formant falls from 1700 Hz; B: the mouth opens from dull to clear"""
    n=len(o); X=np.fft.rfft(o,2*n); f=np.fft.rfftfreq(2*n,1/SR); bp=lambda c,w: np.fft.irfft(X*np.exp(-(np.log2(np.maximum(f,1)/c)/w)**2),2*n)[:n]
    y=o+(10**(a.get("pr",0.)/20)-1)*bp(1450.,.55); u=np.clip(t/a.get("ln",.09),0,1); lv=float(np.sqrt(np.mean(o[(t>.12)&(t<.2)]**2)))
    def sweep(C,G,x,env):                                                 # the moving formant: three fixed bands, faded from one to the next
        return sum(g*bp(c,.2)*np.clip(1-np.abs(x-i),0,1)*env for i,(c,g) in enumerate(zip(C,G)))
    if a["k"]=="D": y=y+a.get("lo",0.)*sweep((1700.,1350.,1050.),(9.,7.,2.5),2*u,(1-u)**.7*(t>-.004))
    if a["k"]=="B": m=np.clip((t+.005)/a.get("ln",.09),0,1); y=y*1.-a.get("lo",0.)*(y-np.fft.irfft(np.fft.rfft(y,2*n)/np.sqrt(1+(f/420)**4),2*n)[:n])*(1-m)
    if end=="t": v=np.clip((t-body+.075)/.06,0,1)*(t<body); y=y+a.get("lo",0.)*.8*sweep((1050.,1350.,1700.),(2.5,7.,9.),2*v,v)
    if end=="p": v=np.clip((t-body+.075)/.06,0,1); y=y-.8*min(a.get("lo",0.),1.)*(y-np.fft.irfft(np.fft.rfft(y,2*n)/np.sqrt(1+(f/420)**4),2*n)[:n])*v
    y=y*10**(a.get("ac",0.)/20*np.exp(-np.clip(t-.03,0,None)/.06)*(t>-.02))
    if burst is not None and a.get("bu",0.)>0: z=burst*a["bu"]*lv; k=int((PRE-.016)*SR); y[k:k+len(z)]+=z
    return y
def nasal(o):
    """a French "on": the sound through the nose: a dip near 800 Hz, a hum near 250 Hz, a duller top"""
    n=len(o); X=np.fft.rfft(o,2*n); f=np.fft.rfftfreq(2*n,1/SR); return np.fft.irfft(X*(1-.75*np.exp(-((f-850)/260)**2)+.7*np.exp(-((f-250)/90)**2))/(1+(f/2600)**2)**.5,2*n)[:n]
def word(bank,who,w,n,ln,rng,level,cents=None,**k):
    """a word: its syllables one after the other in one voice; only the last one follows the note's length"""
    L=WORDS[w]; G=[]
    for s,_ in L[1:]:                                                     # the time the next consonant needs before its vowel
        nx=tuned(who[0][0],s).get("c") or SYL[s][0]; C=bank[who[0][0]]["c"].get(nx) if nx[0]!="@" else None; C=bank[C]["c"][nx] if isinstance(C,str) else C; G.append(min((C["v0"]-C["c0"])/BR,.12) if C else .11)
    first=sum(d for _,d in L)+sum(G); ln=max(ln,first+.22); out=np.zeros(int((PRE+ln+.2)*SR)); at=0.
    for i,(s,d) in enumerate(L):
        last=i==len(L)-1; z=note(bank,who,s,n,ln-at if last else d+.06,rng,1. if last else .85,cents=(lambda t,a=at:cents(t+a)) if cents else None,**dict(k,scoop=k.get("scoop",20.) if i==0 else 0.))
        if not last: t=np.arange(len(z))/SR-PRE; z*=np.clip((d+.015-t)/.03,0,1)      # the vowel stops where the next consonant begins
        a=int(at*SR); m=min(len(z),len(out)-a); out[a:a+m]+=z[:m]; at+=d+(0 if last else G[i])
    return out*level
