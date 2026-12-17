import subprocess,hashlib
expected={"0":"4c95edaf0c517238600129a676f2876609e00a30","1":"cdc5f121085947370678e0657c4ad24b5dc267be","7":"1c74b69e4d2b7bcde497aea652f48c0d0cdfa8e3","8":"d7ac4e1ae09076c5885ea936940d5750a6c955c4"}
import cv2, mediapipe as mp, numpy as np
from pathlib import Path
for src in sorted(Path("motion").glob("*.mp4")):
    raw=src.read_bytes()
    assert hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==expected[str(int(src.stem)-1)]
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(src),'-vn','-af','apad','-t',str({1:1999,2:521,8:1824,9:1842}[int(src.stem)]/60),'-ar','44100','-ac','2',f'scripts/emotes/{src.stem}.wav'],check=True)
    cap=cv2.VideoCapture(str(src))
    fps=cap.get(cv2.CAP_PROP_FPS)
    frames=[]
    screen=[]
    total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    rescued=[]
    retry=mp.solutions.pose.Pose(static_image_mode=True,min_detection_confidence=.12)
    with mp.solutions.pose.Pose(model_complexity=1,min_detection_confidence=.35,min_tracking_confidence=.35) as pose:
        while True:
            ok,frame=cap.read()
            if not ok: break
            rgb=cv2.cvtColor(cv2.resize(frame,(480,round(480*frame.shape[0]/frame.shape[1]))),cv2.COLOR_BGR2RGB)
            r=pose.process(rgb)
            def points(result):
                if not result.pose_world_landmarks: return None
                return np.array([[p.x,p.z,-p.y,p.visibility] for p in result.pose_world_landmarks.landmark])
            pts=points(r)
            screen.append([[p.x*rgb.shape[1],-p.y*rgb.shape[0]] for p in r.pose_landmarks.landmark] if r.pose_landmarks else np.full((33,2),np.nan))
            if pts is None:
                for k in (2,1,3,0):
                    rot=retry.process(np.ascontiguousarray(np.rot90(rgb,k)))
                    test=points(rot)
                    if test is None: continue
                    for _ in range(k):
                        test[:,[0,2]]=test[:,[2,0]]*[1,-1]
                    uv=np.array([[p.x,p.y] for p in rot.pose_landmarks.landmark])
                    for _ in range(k):
                        uv=np.column_stack([1-uv[:,1],uv[:,0]])
                    screen[-1]=uv*[rgb.shape[1],-rgb.shape[0]]
                    pts=test
                    rescued.append(len(frames))
                    break
            frames.append(pts if pts is not None else np.full((33,4),np.nan))
    retry.close()
    cap.release()
    data=np.asarray(frames)
    print(src,len(data),np.isfinite(data[:,0,0]).mean(),flush=True)
    missing=np.flatnonzero(~np.isfinite(data[:,0,0]))
    print('coverage',src,len(data),total,fps,'rescued',rescued,'missing',missing.tolist(),flush=True)
    assert len(data)==total and len(missing)==0
    if src.stem=='2': assert total==521 and fps==60
    assert np.isfinite(data[:,0,0]).mean()>.65
    np.savez_compressed(src.stem+'.npz',points=data,fps=fps,screen=screen)
