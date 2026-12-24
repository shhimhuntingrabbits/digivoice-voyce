"""Make clips for judge.py. usage: clips.py real VOCALSET_WAV OUT.npz | clips.py synth 2|3 BANK.pkl OUT.npz LEN SEED notes"""
import sys,os,json,pickle; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,os.path.join(H,"..","voice_synth_v2_261219")]
import numpy as np,vsynth3 as Z3,vt; from concurrent.futures import ProcessPoolExecutor
SCAT="BAP DAP BOP BOOP DOOT DOOWAH BA DA DOO BOO BEE DEE DAY DOH DWEE DWAH YAH WAH WEE WOW HEY LA NO MEE AH OOH SHOO SKEE".split(); BASS="DOOM BOM DOOT BOP DOO DOH BOO BOH OH OOH BA DA MOH".split(); FR=list(Z3.WORDS)
NOTE=dict(m2=(55,50),f1=(65,69),m3=(41,45)); _b={}
def syn(a):
    ver,bank,s,y,n,ln,seed,tune=a
    if bank not in _b: _b[bank]=pickle.load(open(bank,"rb"))
    if ver==3: Z=Z3; kw=dict(tune=tune) if tune else {}
    else: import vsynth2 as Z; kw={}
    x=Z.note(_b[bank],[(s,1.,0.,0.,1.)],y,n,ln,np.random.default_rng(seed),.178,**kw); x=vt.resample(x[:len(x)//3*3],1/3); return (x*.1/np.sqrt(np.mean(x**2))).astype(np.float32)
def real(a):
    V,s,k,g,c,v=a; x,sr=vt.rd(f"{V}/{s}_{g}_straight.wav"); p=int((c-.03)*sr); q=int((v+(.16 if k!="LAI" else .12))*sr); x=x[max(0,p):q].copy(); r=int(.02*sr); x[:r]*=np.linspace(0,1,r); x[-r:]*=np.linspace(1,0,r); n=int(round(len(x)/sr*16000)); x=vt.resample(x,16000/sr); return (x*.1/np.sqrt(np.mean(x**2))).astype(np.float32)
def save(p,X,names,info): np.savez(p,names=json.dumps(names),info=json.dumps(info),**{f"x{i}":x for i,x in enumerate(X)})
if __name__=="__main__":
    with ProcessPoolExecutor(6) as ex:
        if sys.argv[1]=="real":
            V,O=sys.argv[2:4]; C2=json.load(open(os.path.join(H,"..","voice_synth_v2_261219","cuts2.json"))); C1=json.load(open(os.path.join(H,"..","vocalset_study_261219","cuts.json"))); J=[(V,s,k,*q) for C in(C1,C2) for s in C for k,q in C[s].items() if k not in("DREAM",)]; save(O,list(ex.map(real,J,chunksize=8)),[j[2] for j in J],[j[1] for j in J])
        else:
            ver=int(sys.argv[2]); bank,O=sys.argv[3:5]; ln=float(sys.argv[5]); seed=int(sys.argv[6]); wn=int(sys.argv[7]); J=[]
            for s,L in (("m2",SCAT+FR*(ver==3)),("f1",SCAT+FR*(ver==3)),("m3",BASS)):
                for y in L:
                    if ver==2 and y=="BOOP": continue
                    J.append((ver,bank,s,y,NOTE[s][wn],.16 if ver==2 and y in("BAP","DAP","BOP","DOOT") else ln,seed,None))
            save(O,list(ex.map(syn,J,chunksize=4)),[j[3] for j in J],[j[2] for j in J])
