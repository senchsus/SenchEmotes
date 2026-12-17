import subprocess,hashlib
expected={"0":"4c95edaf0c517238600129a676f2876609e00a30","1":"cdc5f121085947370678e0657c4ad24b5dc267be","7":"1c74b69e4d2b7bcde497aea652f48c0d0cdfa8e3","8":"d7ac4e1ae09076c5885ea936940d5750a6c955c4"}
import cv2, mediapipe as mp, numpy as np
from pathlib import Path
for src in sorted(Path("motion").glob("*.mp4")):
    raw=src.read_bytes()
    assert hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==expected[str(int(src.stem)-1)]
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(src),'-vn','-ar','44100','-ac','2',f'scripts/emotes/{src.stem}.wav'],check=True)
    cap=cv2.VideoCapture(str(src))
    fps=cap.get(cv2.CAP_PROP_FPS)
    frames=[]
    with mp.solutions.pose.Pose(model_complexity=1,min_detection_confidence=.35,min_tracking_confidence=.35) as pose:
        while True:
            ok,frame=cap.read()
            if not ok: break
            if len(frames)*fps/30>cap.get(cv2.CAP_PROP_POS_FRAMES)-.5: continue
            rgb=cv2.cvtColor(cv2.resize(frame,(480,round(480*frame.shape[0]/frame.shape[1]))),cv2.COLOR_BGR2RGB)
            r=pose.process(rgb)
            frames.append([[p.x,p.z,-p.y,p.visibility] for p in r.pose_world_landmarks.landmark] if r.pose_world_landmarks else np.full((33,4),np.nan))
    cap.release()
    data=np.asarray(frames)
    print(src,len(data),np.isfinite(data[:,0,0]).mean(),flush=True)
    assert abs(len(data)-{1:1000,2:260,8:912,9:921}[int(src.stem)])<6
    assert np.isfinite(data[:,0,0]).mean()>.65
    np.savez_compressed(src.stem+'.npz',points=data)
