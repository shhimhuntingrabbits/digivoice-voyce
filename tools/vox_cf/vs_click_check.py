"""clicks: how loud the loudest moment above 13 kHz is (the recordings have nothing there), old and new, while knobs and notes move"""
import sys; import os; D=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace("\\","/")+"/"; sys.dont_write_bytecode=True; old=sys.argv[1]=="v1"; sys.path.insert(0,D+"tools/vox_cf"+("/singtest_v1_261220" if old else "")); import numpy as np, vs_ref as R
T=R.Tables(); fr=lambda on=0,**a: R.make_frame({3:a},on=8*on)
X={"held":lambda k:fr(k==0,note=55,SRC=0x3800),"SIZE turned":lambda k:fr(k==0,note=72,SRC=0x3800,SIZE=int(0x4000+0x3000*np.sin(k/40))),"pitch bent":lambda k:fr(k==0,note=72+4*np.sin(k/40),SRC=0x3800),
 "SRC turned":lambda k:fr(k==0,note=48,SRC=int(0x3C00+0x3C00*np.cos(k/90))),"note over note":lambda k:fr(k%60==0,note=[50,57,62][k//60%3],SRC=0x3800),"very high note":lambda k:fr(k==0,note=96,SRC=0x3800)}
for nm,g in X.items():
    V=R.Voice(T,3); x=np.concatenate([V.frame(R.word(g(k))) for k in range(680)]).astype(float); F=np.fft.rfft(x); f=np.fft.rfftfreq(len(x),1/48000); y=np.fft.irfft(F*(f>13000),len(x)); e=np.sqrt(np.convolve(y**2,np.ones(96)/96,"same"))[1500:-3000]; print(sys.argv[1],nm.ljust(15),"loudest click %.0f dB below the singing"%(20*np.log10(np.sqrt(np.mean(x**2))/e.max())),flush=True)
