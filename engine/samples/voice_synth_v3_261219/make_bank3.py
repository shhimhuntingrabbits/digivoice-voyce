"""Build the version 3 voice bank (from ../voice_synth_v2_261219/make_bank2.py; adds K T P). usage: make_bank3.py VOCALSET_WAV OUT.pkl [full]"""
import sys,os,json,pickle; import vsynth3 as Z; from concurrent.futures import ProcessPoolExecutor; H=os.path.dirname(os.path.abspath(__file__))
C2=json.load(open(os.path.join(H,"..","voice_synth_v2_261219","cuts2.json"))); C1=json.load(open(os.path.join(H,"..","vocalset_study_261219","cuts.json")))
NOTES=dict(m2=[48,52,55,59,62],f1=[60,64,67,71,74],m3=[47,49,52,56]); OLD=("BA","DA","LA","NA","NO","MEE"); NEW=("BOH","BEE","DOH","DEE","LEE","MEH","KAH","KOH","TEH","PAH","BEH","YOH")
def one(a):
    V,s,eight=a; c={k:tuple(C1[s][k]) for k in OLD}; c.update({k:tuple(C2[s][k]) for k in NEW}); return Z.build(V,None,{s:NOTES[s]},{s:c},eight)
if __name__=="__main__":
    V,O=sys.argv[1:3]; b={}
    with ProcessPoolExecutor() as ex:
        for r in ex.map(one,[(V,s,len(sys.argv)<4) for s in NOTES]): b.update(r)
    pickle.dump(b,open(O,"xb")); print("KB (vowels, consonants)",Z.size(b))
    for s in b: print(s,{f"{v}{n}":(round(k["note"],1),round(k["wob"])) for (v,n),k in b[s]["v"].items()})
