"""The bass's new vowels (2026-12-20): singer m3's O OO EE EH from VocalSet's forte takes; AH stays with the soft takes. Digivoice, AGPL-3.0-or-later. Voice data: VocalSet (CC BY 4.0).
usage: bass_forte_261220.py OLD_BANK.pkl NEW_BANK.pkl     (the old bank: data/voice_packs/voice_synth3_bank_261220-000705.pkl)"""
import sys,os,pickle; H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); import vsynth3 as Z
Z.HELD=("long_forte","scales_c_slow_forte","scales_f_slow_forte"); V=os.path.join(H,"..","..","..","external","vocalset_261219","wav")
if __name__=="__main__":
    b=pickle.load(open(sys.argv[1],"rb")); f=Z.build(V,None,{"m3":[45,49,52,56]},{"m3":{}})["m3"]["v"]; soft=b["m3"]["v"]; M=sorted({n for _,n in soft}); v={k:x for k,x in f.items() if k[0]!="a"}
    for n in sorted({n for _,n in f}): v["a",n]=soft["a",min(M,key=lambda q:abs(q-n))]
    b["m3"]=dict(b["m3"],v=v); pickle.dump(b,open(sys.argv[2],"xb")); print("m3 vowels",sorted(v))
