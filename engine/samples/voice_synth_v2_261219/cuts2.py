"""More real sung syllables from VocalSet's three songs (CC BY 4.0). Digivoice, AGPL-3.0-or-later.
Two singers (f1, m2) were marked by eye on spectrograms; the others are lined up to them with align.py's DTW.
usage: cuts2.py VOCALSET_WAV OUTDIR  -> cuts2.json {singer: {name: [song, consonant start, vowel onset]}}, cuts2.png"""
import sys,os,json; H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,os.path.join(H,"..","vocalset_study_261219")); import align as A,vt,numpy as np
from concurrent.futures import ProcessPoolExecutor
# the word each comes from: caro: ca-ro mi-o ben, cre-di-mi al-men, sen-za di te lan-gui-sce il cor; row: your boat, gent-ly, mer-ri-ly, life; dona: do-na no-bis pa-cem
REF={("f1","caro"):dict(KAH=(.717,.835),BEH=(2.74,2.764),DEE=(5.38,5.40),MEH=(6.413,6.498),TEH=(10.315,10.366),WEE=(12.93,12.97),KOH=(13.95,13.998)),
     ("m2","caro"):dict(KAH=(.23,.375),BEH=(2.43,2.457),DEE=(5.275,5.308),MEH=(6.39,6.456),TEH=(10.09,10.138),WEE=(12.80,12.845),KOH=(13.70,13.775)),
     ("f1","row"):dict(YOH=(2.60,2.675),BOH=(2.955,2.973),LEE=(4.235,4.307),LEE2=(8.40,8.47),LAI=(10.365,10.445)),
     ("m2","row"):dict(YOH=(3.12,3.20),BOH=(3.597,3.623),LEE=(5.42,5.50),LEE2=(9.80,9.875),LAI=(13.32,13.435)),
     ("f1","dona"):dict(DOH=(.478,.53),BEE=(3.635,3.656),PAH=(5.30,5.39)),("m2","dona"):dict(DOH=(.335,.43),BEE=(4.045,4.065),PAH=(5.545,5.59))}
W9=["m2","f1","m3","m1","m4","m6","f3","f5","f7"]; LEN={"caro":15,"row":15,"dona":8}
def load(V,s,song): x,sr=vt.rd(f"{V}/{s}_{song}_straight.wav"); return x[:int(LEN[song]*sr)],sr
def job(a):
    V,s,song=a; r="f1" if s[0]=="f" else "m2"; ref=REF[r,song]; x,sr=load(V,s,song)
    if (s,song) in REF: return s,song,{k:[v[0],min((A.snap(x,sr,v[1],.02),v[1]),key=lambda q:abs(q-v[1])) if abs(A.snap(x,sr,v[1],.02)-v[1])>.02 else A.snap(x,sr,v[1],.02)] for k,v in ref.items()}
    y,sy=load(V,r,song); R=A.dtw(A.feat(y,sy),A.feat(x,sr)); g=lambda t:R[min(len(R)-1,int(t/.02))]*.02+(t%.02); out={}
    for k,(c,v) in ref.items(): vo=A.snap(x,sr,g(v)); out[k]=[vo-float(np.clip(g(v)-g(c),.02,.13)),vo]
    return s,song,out
if __name__=="__main__":
    V,OUT=sys.argv[1:3]; C={}
    with ProcessPoolExecutor(8) as ex:
        for s,g,o in ex.map(job,[(V,s,g) for s in W9 for g in ("caro","row","dona")]):
            for k,v in o.items(): C.setdefault(s,{})[k]=[g]+v
    json.dump(C,open(OUT+"/cuts2.json","w"),indent=1); rows=[]; K=list(C["m2"]); print(K)
    for s in W9:
        row=[]
        for k in K: g,c,v=C[s][k]; x,sr=load(V,s,g); a=max(0,v-.16); row+=[vt.spec(x[int(a*sr):int((a+.42)*sr)],sr,w=108,h=120,fmax=5000,marks=(c-a,v-a),tick=9),np.zeros((120,2,3))]
        rows+=[np.hstack(row),np.zeros((3,110*len(K),3))]
    vt.png(OUT+"/cuts2.png",np.vstack(rows))
