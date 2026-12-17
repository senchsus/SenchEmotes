"""VIAN v3 in bind-relative mode. Source X is the dancer's left."""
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

def retarget(q,header,count,key):
    def axis(k): return R.from_quat(q[k]).as_matrix()[:,:,0]
    # Source character faces camera (-Y), anatomical right is -X.
    struct.pack_into('<9f',header,32,-1,0,0,0,-1,0,0,0,1)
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
    for tag,sign in [('L_',1),('R_',-1)]:
        arm=[sign,0,0]
        down=[0,0,-1]
        clav=aim(chest,arm,axis(tag+'Clavicle'),12)
        upper=aim(clav,arm,axis(tag+'UpperArm'),155)
        fore=aim(upper,arm,axis(tag+'Forearm'),142)
        thigh=aim(pelvis,down,axis(tag+'Thigh'),124)
        calf=aim(thigh,down,axis(tag+'Calf'),148)
        foot=aim(calf,[0,-1,0],axis(tag+'Foot'),42)
        for k,r in [('Clavicle',clav),('UpperArm',upper),('Forearm',fore),('Hand',fore),('Thigh',thigh),('Calf',calf),('Foot',foot),('Toe0',foot)]:
            result[tag+k]=r
    return {key(k):v.as_quat() for k,v in result.items()}
