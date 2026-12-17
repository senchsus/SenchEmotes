import cv2, mediapipe as mp, numpy as np
from pathlib import Path
for src in sorted(Path("motion").glob("*.mp4")):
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
    np.savez_compressed(src.stem+'.npz',points=data)
