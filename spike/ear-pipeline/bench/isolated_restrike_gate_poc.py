"""Research-only isolated/silent-gap restrike recovery; no reference truth read."""
from pathlib import Path
import json,sys
import numpy as np,soundfile as sf,pretty_midi
from scipy.ndimage import uniform_filter1d,binary_closing
from scipy.signal import correlate,find_peaks
p=Path(sys.argv[1]);mode=sys.argv[2] if len(sys.argv)>2 else 'safe'
out=p/'recovered';out.mkdir(exist_ok=True)
# Fixed settings; tune only on development diagnostics.
settings={'safe':(.045,.005,.65),'middle':(.025,.005,.55),'loose':(.015,.004,.45)}
relative,gap_min,corr_min=settings[mode]
for f in sorted((p/'input').glob('*.wav')):
 y,sr=sf.read(f)
 if y.ndim==2:y=y.mean(axis=1)
 q=[(int(n.pitch),n.start,n.end) for i in pretty_midi.PrettyMIDI(str(p/'midi'/(f.stem+'.mid'))).instruments if not i.is_drum for n in i.notes]
 # 2 ms RMS with direct sample boundaries and minimum 5 ms gap.
 env=np.sqrt(np.maximum(0,uniform_filter1d(y*y,size=max(3,round(sr*.002)))))
 peak=float(np.quantile(env,.995));noise=float(np.quantile(env,.20))
 thresh=max(peak*relative,noise*6.,1e-6)
 active=env>thresh
 active=binary_closing(active,structure=np.ones(max(1,round(sr*gap_min)),bool))
 starts=np.where(np.diff(active.astype(np.int8),prepend=0)==1)[0]
 ends=np.where(np.diff(active.astype(np.int8),append=0)==-1)[0]+1
 segments=[(a/sr,b/sr) for a,b in zip(starts,ends) if (b-a)/sr>=.014]
 proposals=[];used=set()
 # Group segments by same-pitch unique nearby model note; preserve model notes
 # if the evidence is non-monophonic or a segment has no reliable candidate.
 for a,b in segments:
  if b-a>.28:continue
  peers=[(j,m,s,t) for j,(m,s,t) in enumerate(q) if s<=b+.12 and t>=a-.045]
  pitches=set(m for j,m,s,t in peers)
  if len(pitches)!=1:continue
  m=next(iter(pitches));f0=440*2**((m-69)/12);period=sr/f0
  x=y[round(a*sr):round(b*sr)]
  if len(x)<max(round(period*2.2),32):continue
  x=x-x.mean();L=len(x);best=0.
  for lag in range(max(1,round(period*.98)),round(period*1.02)+1):
   if lag>=L*.7:continue
   u=x[:-lag];v=x[lag:];best=max(best,float(np.dot(u,v)/(np.linalg.norm(u)*np.linalg.norm(v)+1e-12)))
  if best<corr_min:continue
  # no proposed note if evidence is an isolated attack already matching a model note within 25ms.
  # At least two distinct gated attacks must be bound to one model event in close proximity.
  j,m,s,t=min(peers,key=lambda r:abs(r[2]-a))
  proposals.append((j,m,a,b,best))
 by={}
 for j,m,a,b,c in proposals:by.setdefault(j,[]).append((m,a,b,c))
 result=list(q);ret=0
 for j,pp in by.items():
  if len(pp)<2:continue
  pp=sorted(pp,key=lambda x:x[1])
  # Separate attacks in clearly isolated signal and only within 180ms same-pitch cluster.
  if len(pp)!=2 or pp[1][1]-pp[0][1]>.18 or pp[1][1]-pp[0][2]<gap_min*.8:continue
  m,s,t=q[j]
  if any(k!=j and m==n and abs(u-a)<=.025 for k,(n,u,v) in enumerate(q) for _,a,b,c in pp):continue
  # No overlap with another model note after replacement.
  if any(k!=j and n!=m and any(a<v and u<b for _,a,b,c in pp) for k,(n,u,v) in enumerate(q)):continue
  result[j]=tuple(pp[0][:3]);result.append(tuple(pp[1][:3]));ret+=1
 (out/(f.stem+'.json')).write_text(json.dumps(dict(notes=result,baseline=q,split=ret,segments=len(segments),threshold=thresh),indent=2))
print(mode,'splits',sum(json.load(open(f))['split'] for f in out.glob('*.json')))
