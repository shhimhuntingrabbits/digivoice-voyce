"""A stronger syllable test: two speech-sound recognisers listen to a clip and say which syllable of the whole list it is.
Digivoice, AGPL-3.0-or-later. Models (Apache-2.0, Meta AI; see CREDITS.md): wav2vec2-lv-60-espeak-cv-ft ("lv60", used for tuning) and
wav2vec2-xlsr-53-espeak-cv-ft ("xlsr53", trained apart, kept for checking only). Runs on this PC only, with tools/speech_judge_261219/pyvenv.
usage: judge.py CLIPS.npz OUT.json MODEL [MODEL]     CLIPS: x0 x1 ... (16 kHz), names = JSON list of target syllables
How: the model gives, every 20 ms, how likely each of its 392 speech sounds is. Near twins are added up (e.g. a, long a, ae). Every syllable of the list is then
scored as a whole (CTC likelihood) and the best one is the answer. 'margin' = how far the right one is ahead of the best wrong one (natural log)."""
import sys,json,pathlib,numpy as np
HERE=pathlib.Path(__file__).resolve().parent; MD=HERE.parents[2]/"tools/speech_judge_261219/models"
CL=dict(b="b bː bʲ bʰ",p="p pː pʰ ph pʲ",d="d dː d[ dʲ dʰ ɾ ð ɖ",t="t tː th tʲ tʰ t[ t̪",k="k kː kʰ kh kʲ q c",m="m mʲ",n="n nʲ ɲ n̩",l="l ɫ ɭ lː ʎ",w="w ʋ",j="j ʝ",h="h ħ ɦ x ç",S="ʃ ɕ ʂ ʃʲ",s="s sʲ s^ s̪",
 A="a aː ɑ ɑː æ ʌ ɐ ä ɐɐ ɒ æː",Q="ɔ ɔː ɒ ɑ ɑː",E="e eː ɛ ɛː eɪ ei e̞ ɛɪ",Y="eɪ ei ɛɪ eː",I="i iː ɪ ᵻ i.",O="o oː ɔ ɔː oʊ əʊ ou o̞",U="u uː ʊ ɯ u. ʉ",W="aʊ au ɑu5 au5",N="ɔ̃ õ ɑ̃")
SAY=dict(BAP=["bAp"],DAP=["dAp"],BOP=["bQp"],BOOP=["bUp"],DOOT=["dUt"],DOOWAH=["dUwA","dUA"],BA=["bA"],DA=["dA"],DOO=["dU"],BOO=["bU"],BEE=["bI"],DEE=["dI"],DAY=["dY","dEI","dEj"],DOH=["dO"],DWEE=["dwI","dUI"],DWAH=["dwA","dUA"],
 YAH=["jA","IA"],WAH=["wA","UA"],WEE=["wI","UI"],WOW=["wW","wAU","wAw","wAO","UW"],HEY=["hY","hEI","hEj"],LA=["lA"],NO=["nO"],MEE=["mI"],AH=["A"],OOH=["U"],SHOO=["SU"],SKEE=["skI"],
 OH=["O"],EH=["E"],EE=["I"],BOM=["bQm","bOm"],DOOM=["dUm"],BOH=["bO"],LEE=["lI"],LOO=["lU"],NA=["nA"],MAH=["mA"],MOO=["mU"],MOH=["mO"],
 NON=["nN"],MOI=["mwA","mUA"],TOI=["twA","tUA"],ALLO=["AlO"],AMI=["AmI"],ICI=["IsI"],COUCOU=["kUkU"],CHAT=["SA"],BEBE=["bEbE"],MIDI=["mIdI"],CADEAU=["kAdO"],PAPA=["pApA"],
 TEH=["tE"],PAH=["pA"],KAH=["kA"],KOH=["kO"],BEH=["bE"],MEH=["mE"],LAI=["lA"],YOH=["jO"],KOO=["kU"],LOH=["lO"])
SAME=dict(OUI="WEE",DOUX="DOO",CHOU="SHOO",BEAU="BOH",LEE2="LEE",NOHN="NON",TWAH="TOI",MWAH="MOI",SHAH="CHAT",LAI="LA"); KEYS=[k for k in SAY if k!="LAI"]
def ctc_all(L,bl,SQ):
    """the same for many class sequences at once"""
    n=2*max(map(len,SQ))+1; S=np.full((len(SQ),n),bl)
    for i,q in enumerate(SQ): S[i,1:2*len(q):2]=q
    a=np.full(S.shape,-np.inf); r=np.arange(len(SQ)); a[:,0]=L[0,bl]; a[:,1]=L[0,S[:,1]]; ok=np.zeros(S.shape,bool); ok[:,2:]=(S[:,2:]!=bl)&(S[:,2:]!=S[:,:-2]); inf=np.full((len(SQ),2),-np.inf)
    with np.errstate(invalid="ignore"):
        for t in range(1,len(L)):
            b=np.logaddexp(a,np.hstack([inf[:,:1],a[:,:-1]])); b=np.where(ok,np.logaddexp(b,np.hstack([inf,a[:,:-2]])),b); a=b+L[t][S]
    e=np.array([2*len(q) for q in SQ]); return np.logaddexp(a[r,e],a[r,e-1])
def ctc(L,bl,seq):
    """log likelihood of the class sequence; L = frames x classes"""
    S=[bl]; 
    for c in seq: S+=[c,bl]
    a=np.full(len(S),-np.inf); a[0]=L[0,S[0]]; a[1]=L[0,S[1]]; S=np.array(S); ok=np.zeros(len(S),bool); ok[2:]=(S[2:]!=bl)&(S[2:]!=S[:-2])
    for t in range(1,len(L)):
        b=np.logaddexp(a,np.append(-np.inf,a[:-1])); c=np.append([-np.inf,-np.inf],a[:-2]); b=np.where(ok,np.logaddexp(b,c),b); a=b+L[t,S]
    return float(np.logaddexp(a[-1],a[-2]))
class Judge:
    def __init__(s,name):
        import torch,transformers as T; transformers_log=T.logging.set_verbosity_error(); torch.set_num_threads(int(__import__("os").environ.get("JT","6"))); s.t=torch; d=MD/name; s.m=T.Wav2Vec2ForCTC.from_pretrained(d,weights_only=True).eval(); s.v=json.load(open(d/"vocab.json",encoding="utf8")); s.c=list(CL); s.inv={i:p for p,i in s.v.items()}
    def logp(s,X):
        n=max(len(x) for x in X)+8000; n=-(-n//3200)*3200; B=np.zeros((len(X),n),np.float32); M=np.zeros((len(X),n),np.int64)
        for i,x in enumerate(X): x=np.pad(np.asarray(x,float),4000); x=(x-x.mean())/(x.std()+1e-7); B[i,:len(x)]=x; M[i,:len(x)]=1
        with s.t.inference_mode(): o=s.m(s.t.from_numpy(B),attention_mask=s.t.from_numpy(M)).logits.log_softmax(-1).numpy().astype(float)
        k=s.m._get_feat_extract_output_lengths(s.t.from_numpy(M.sum(1))).numpy(); return [o[i,:k[i]] for i in range(len(X))]
    def run(s,X,names,bs=24):
        R=[None]*len(X); SQ=[];IX={}
        for k in KEYS: IX[k]=list(range(len(SQ),len(SQ)+len(SAY[k]))); SQ+=[[s.c.index(c) for c in w] for w in SAY[k]]
        od=sorted(range(len(X)),key=lambda i:len(X[i])); bl=len(s.c)
        for a in range(0,len(od),bs):
            for i,o in zip(od[a:a+bs],s.logp([X[i] for i in od[a:a+bs]])):
                L=np.stack([np.logaddexp.reduce(o[:,[s.v[p] for p in CL[c].split() if p in s.v]],1) for c in s.c]+[np.logaddexp(o[:,0],o[:,1]) if False else o[:,s.v["<pad>"]]],1)
                ll=ctc_all(L,bl,SQ); q={k:max(ll[j] for j in IX[k]) for k in KEYS}; t=SAME.get(names[i],names[i]); r=sorted(q,key=q.get,reverse=True); g=o.argmax(1); raw="".join(s.inv[x] for j,x in enumerate(g) if x!=s.v["<pad>"] and (j==0 or g[j-1]!=x))
                R[i]=dict(name=names[i],top=r[:3],rank=r.index(t)+1,margin=round(q[t]-max(v for k,v in q.items() if k!=t),2),heard=raw)
        return R
if __name__=="__main__":
    z=np.load(sys.argv[1]); names=json.loads(str(z["names"])); X=[z[f"x{i}"] for i in range(len(names))]; json.dump({m:Judge(m).run(X,names) for m in sys.argv[3:]},open(sys.argv[2],"w",encoding="utf8"),ensure_ascii=False)
