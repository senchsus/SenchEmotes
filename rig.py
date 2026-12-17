"""VIAN v3 with native limb axes and bind-relative torso. Source X is the dancer's left."""
import numpy as np
from scipy.spatial.transform import Rotation as R
from scipy.ndimage import gaussian_filter1d
import struct

def bounded(r, degrees):
    v=r.as_rotvec()
    a=np.linalg.norm(v,axis=1,keepdims=True)
    return R.from_rotvec(v*np.minimum(1,np.deg2rad(degrees)/np.maximum(a,1e-8)))

def smooth(r,maxstep):
    q=r.as_quat()
    q[1:]*=np.cumprod(np.where((q[1:]*q[:-1]).sum(1)<0,-1.,1.))[:,None]
    target=R.from_quat(gaussian_filter1d(q,1.35,axis=0))
    result=[target[0]]
    for t in target[1:]:
        delta=(result[-1].inv()*t).as_rotvec()
        result.append(result[-1]*R.from_rotvec(delta*min(1,np.deg2rad(maxstep)/max(np.linalg.norm(delta),1e-7))))
    return R.concatenate(result)

def aim(parent,neutral,direction,limit):
    # Shortest swing in parent space, avoiding arbitrary axial roll.
    d=parent.inv().apply(direction)
    a=np.broadcast_to(neutral,d.shape)
    cross=np.cross(a,d)
    sine=np.linalg.norm(cross,axis=1)
    angle=np.arctan2(sine,(a*d).sum(1))
    v=cross*(np.minimum(angle,np.deg2rad(limit))/np.maximum(sine,1e-7))[:,None]
    return parent*R.from_rotvec(gaussian_filter1d(v,.85,axis=0))

def retarget(q,header,count,key,donor):
    def axis(k): return R.from_quat(q[k]).as_matrix()[:,:,0]
    # Source character faces camera (-Y), anatomical right is -X.
    struct.pack_into('<9f',header,32,1,0,0,0,1,0,0,0,1)
    for j in range(count):
        off=68+j*32+16
        flags=struct.unpack_from('<I',header,off)[0]
        struct.pack_into('<I',header,off,flags & ~3)
    pelvis=smooth(R.from_quat(q['Pelvis']),16)
    spine=aim(pelvis,[0,0,1],axis('Spine_Root'),38)
    # Spine_Root columns are up, back and lateral; derive yaw from clavicles.
    lateral=spine.inv().apply(axis('L_Clavicle')-axis('R_Clavicle'))
    yaw=np.zeros_like(lateral)
    yaw[:,2]=gaussian_filter1d(np.clip(np.arctan2(lateral[:,1],lateral[:,0]),-.45,.45),2)
    chest=spine*R.from_rotvec(yaw)
    result={'Pelvis':pelvis,'Spine_Root':pelvis}
    bend=(pelvis.inv()*chest).as_rotvec()
    for j in range(7):
        result['Spine'+str(j)]=pelvis*R.from_rotvec(bend*((j+1)/7))
    # A head measurement cannot directly set world roll on a RAGE joint.
    gaze=bounded(chest.inv()*R.from_quat(q['Head']),32).as_rotvec()
    gaze=gaussian_filter1d(gaze,3,axis=0)*.65
    for name,f in [('Neck0',.32),('Neck2',.64),('Head',1.)]:
        result[name]=chest*R.from_rotvec(gaze*f)
    # Use the VI Emotes v3 +X child convention only for limb chains.
    # Preserve the donor's wrist, finger and toe offsets, including left/right roll.
    def unit(v):
        return v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)
    def hinge(a,b,normal,knee=False):
        z=np.cross(a,b)
        if knee:
            z[np.sum(z*normal,axis=1)<0]*=-1
            z+=.12*normal
        weak=np.linalg.norm(z,axis=1)<.08
        ok=np.flatnonzero(~weak)
        if len(ok):
            for col in range(3):
                z[weak,col]=np.interp(np.flatnonzero(weak),ok,z[ok,col])
        else:
            z=normal.copy()
        z=gaussian_filter1d(z,1,axis=0)
        def frame(x):
            y=unit(np.cross(z,x))
            bad=np.linalg.norm(y,axis=1)<.9
            y[bad]=unit(np.cross(np.eye(3)[np.argmin(abs(x[bad]),axis=1)],x[bad]))
            return R.from_matrix(np.stack([x,y,np.cross(x,y)],axis=2))
        return frame(a),frame(b)
    rows=[struct.unpack_from('<IIiiI3f',header,68+j*32) for j in range(count)]
    index={row[0]:j for j,row in enumerate(rows)}
    ref=np.frombuffer(donor,dtype='<f4',offset=68+32*count).reshape(-1,3+4*count)
    def original(name):
        j=index[key(name)]
        return R.from_quat(ref[:,3+4*j:7+4*j])
    def local(a,b):
        return (original(a).inv()*original(b)).mean()
    for tag,sign in [('L_',1),('R_',-1)]:
        arm=[sign,0,0]
        clav=aim(chest,arm,axis(tag+'Clavicle'),10)
        shoulder=chest.inv().apply(clav.apply(arm))*.21
        u=chest.inv().apply(axis(tag+'UpperArm'))
        f=chest.inv().apply(axis(tag+'Forearm'))
        # Elliptical chest envelope expanded by the forearm radius.
        def clearance(a,b):
            d=b-a
            t=np.clip(-np.sum(a[:,:2]*d[:,:2],1)/np.maximum(np.sum(d[:,:2]**2,1),1e-8),0,1)
            p=a+t[:,None]*d
            return np.where((p[:,2]<.025)&(p[:,2]>-.58),np.linalg.norm(p[:,:2],axis=1),1.)
        before=clearance(shoulder+.303*u,shoulder+.303*u+.265*f)
        # Keep the elbow outside the ribcage; allow a crossing arm in front.
        for _ in range(6):
            elbow=shoulder+.303*u
            inside=(elbow[:,2]<.06)&(elbow[:,2]>-.58)&(abs(elbow[:,1])<.20)
            u[inside,0]=sign*np.maximum(sign*u[inside,0],(.221-sign*shoulder[inside,0])/.303)
            u=unit(u)
        # A forearm cannot clear the ribs if its starting point is already inside.
        # Keep the elbow outside the cylinder, including entries from above.
        radial=sign*u[:,0]
        low=(.205-sign*shoulder[:,0])/.303
        change=radial<low
        v=unit(u[change,1:])
        v[np.linalg.norm(v,axis=1)<.5]=[0,-1]
        u[change,0]=sign*low[change]
        u[change,1:]=v*np.sqrt(1-low[change,None]**2)
        elbow=shoulder+.303*u
        # Rotate a penetrating forearm towards the front tangent, retaining its length.
        for _ in range(12):
            hit=clearance(elbow,elbow+.39*f)<.197
            if not hit.any(): break
            f[hit,1]-=.18
            f[hit,0]+=.10*sign
            f=unit(f)
        hit=clearance(elbow,elbow+.39*f)<.19
        f[hit,:2]=elbow[hit,:2]
        f=unit(f)
        # Enforce a tangent half-space along the entire wrist and hand path.
        normal=unit(elbow[:,:2])
        along=(normal*f[:,:2]).sum(1)
        radius=np.linalg.norm(elbow[:,:2],axis=1)
        limit=np.clip((.19-radius)/.41,-1,0)
        fix=along<limit
        tangent=f.copy()
        tangent[:,:2]-=normal*along[:,None]
        tangent=unit(tangent)
        tangent[np.linalg.norm(tangent,axis=1)<.5]=[0,0,-1]
        corrected=tangent*np.sqrt(1-limit[:,None]**2)
        corrected[:,:2]+=limit[:,None]*normal
        f[fix]=corrected[fix]
        u=chest.apply(u)
        f=chest.apply(f)
        upper,fore=hinge(u,f,chest.apply([0,0,1]))
        fore=fore*R.from_rotvec([sign*np.deg2rad(7.8),0,0])
        hand=fore*local(tag+'Forearm',tag+'Hand')
        # Limit inward thigh swing near the pelvis while retaining crossed steps.
        thighdir=pelvis.inv().apply(axis(tag+'Thigh'))
        thighdir[:,0]=sign*np.maximum(-.18,sign*thighdir[:,0])
        thighdir=pelvis.apply(unit(thighdir))
        calfdir=axis(tag+'Calf')
        thigh,calf=hinge(thighdir,calfdir,pelvis.apply([1,0,0]),knee=True)
        # Match the native knee hinge sign and roll from the reference clip.
        kneeref=original(tag+'Thigh').inv()*original(tag+'Calf')
        bend=kneeref.apply([1,0,0])
        roll=np.arctan2(np.median(bend[:,2]),np.median(bend[:,1]))
        thigh=thigh*R.from_rotvec([roll,0,0])
        calf=calf*R.from_rotvec([roll,0,0])
        foot=aim(calf*local(tag+'Calf',tag+'Foot'),[1,0,0],axis(tag+'Foot'),38)
        toe=foot*local(tag+'Foot',tag+'Toe0')
        c=clav*R.from_rotvec([0,0,np.pi if sign<0 else 0])
        for k,r in [('Clavicle',c),('UpperArm',upper),('Forearm',fore),('Hand',hand),('Thigh',thigh),('Calf',calf),('Foot',foot),('Toe0',toe)]:
            result[tag+k]=r
        for finger in range(5):
            for joint in range(4):
                name=tag+'Finger'+str(finger)+str(joint)
                if key(name) in index:
                    result[name]=hand*local(tag+'Hand',name)
        actual_elbow=shoulder+.303*chest.inv().apply(upper.apply([1,0,0]))
        actual_wrist=actual_elbow+.265*chest.inv().apply(fore.apply([1,0,0]))
        after=clearance(actual_elbow,actual_wrist)
        print('torso check',tag,'before',int((before<.18).sum()),'after',int((after<.18).sum()),flush=True)
        assert np.all(after>=.18)
    for name in result:
        if name.startswith(('L_','R_')):
            j=index[key(name)]
            struct.pack_into('<I3f',header,68+j*32+16,3,1.,0.,0.)
    # Store canonical RAGE coordinates, never a reversed body basis. The
    # native live-facing correction can otherwise undo the header rotation.
    turn=R.from_quat([0,0,1,0])
    for name,r in result.items():
        result[name]=turn*r if name.startswith(('L_','R_')) else turn*r*turn.inv()
    return {key(k):v.as_quat() for k,v in result.items()}
