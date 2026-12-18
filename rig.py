"""Recover local joints from video using the original VI Emotes skeleton."""
import numpy as np
from scipy.spatial.transform import Rotation as R
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
import struct, functools
import rdr_skel as S
import vian_writer as V
from pathlib import Path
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


def unit(x):
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-8)

def direction(r):
    return r.apply([1.,0.,0.])

@functools.lru_cache(maxsize=1)
def calibrate(z):
    samples=[]
    for name in z.namelist():
        if not name.startswith("scripts/vi_emotes/poses/") or not name.endswith(".vian"): continue
        data=z.read(name)
        ver,rate,n,b=struct.unpack_from("<IfII",data,4)
        if ver!=3 or b!=len(V.BONES) or n<3: continue
        if any(struct.unpack_from('<I',data,68+32*j)[0]!=V.joaat(bone) for j,(bone,_,_) in enumerate(V.BONES)): continue
        samples.append(np.frombuffer(data,'<f4',offset=68+b*32).reshape(n,-1)[::3,3:].reshape(-1,b,4))
    a=np.concatenate(samples)
    a=a[np.all(np.isfinite(a),axis=(1,2)) & (np.linalg.norm(a,axis=2).min(1)>.9)]
    w={name[5:]:R.from_quat(a[:,j]) for j,(name,_,_) in enumerate(V.BONES)}
    up=unit(sum(direction(w['Spine'+str(j)]) for j in range(7)))
    side=direction(w['R_Clavicle'])-direction(w['L_Clavicle'])
    forward=unit(np.cross(up,side))
    frame=R.from_matrix(np.stack([np.cross(forward,up),forward,up],axis=2))
    basis={k:(frame.inv()*r).mean() for k,r in w.items()}
    hip=w['Pelvis']*basis['Pelvis'].inv()
    print('native reference',len(samples),'clips',len(a),'poses',flush=True)
    assert len(samples)>=5
    return w,basis,frame,hip

def path(ref,target,upper,lower):
    # Find a continuous path in the space of joint angles. No audio or
    # timing from a reference animation is transferred.
    dist,ix=cKDTree(ref).query(target,k=24)
    qa=upper.as_quat()[ix]
    qb=lower.as_quat()[ix]
    cost=dist[0]**2
    back=[]
    for j in range(1,len(target)):
        step=cost[:,None]+.75*(1-abs(qa[j-1]@qa[j].T))+.55*(1-abs(qb[j-1]@qb[j].T))
        back.append(step.argmin(0))
        cost=dist[j]**2+step.min(0)
    seq=[cost.argmin()]
    for row in reversed(back): seq.append(row[seq[-1]])
    return ix[np.arange(len(ix)),seq[::-1]]

def donor_rotations(raw):
    version,rate,total,count=struct.unpack_from('<IfII',raw,4)
    assert version==3 and count==len(V.BONES)
    a=np.frombuffer(raw,'<f4',offset=68+32*count).reshape(total,3+count*4)
    w={}
    for j,(bone,_,_) in enumerate(V.BONES):
        tag,alt,parent,child,flags=struct.unpack_from('<IIiiI',raw,68+32*j)
        assert tag==V.joaat(bone) and parent==V.entry_parent(bone) and flags&3==3
        w[bone[5:]]=R.from_quat(a[:,3+4*j:7+4*j])
    print("Billy Bounce donor:",total,"frames",rate,"fps",count,"bones")
    return w

def swing_to(r,target):
    # Transport the existing twist to a measured direction, including upside-down poses.
    goal=r.inv().apply(target)
    v=np.cross([1.,0.,0.],goal)
    length=np.linalg.norm(v,axis=1)
    rv=unit(v)*np.arctan2(length,goal[:,0])[:,None]
    rv[(length<1e-8)&(goal[:,0]<0)]=[0.,0.,np.pi]
    return r*R.from_rotvec(rv)

def native_chain(x,y,prior,hinges,arm):
    # The donor defines the hinge plane and the roll at each bend angle.
    # Fit the missing degrees of freedom to this video's two segment vectors.
    angles=np.arccos(np.clip((x*y).sum(1),-1,1))
    angles=gaussian_filter1d(np.minimum(angles,np.deg2rad(148 if arm else 145)),1.0)
    donor_dir=direction(hinges)
    donor_bend=np.arccos(np.clip(donor_dir[:,0],-1,1))
    order=np.argsort(donor_bend)
    ix=order[np.abs(donor_bend[order][None,:]-angles[:,None]).argmin(1)]
    # Average nearby donor samples to avoid snapping between phases.
    source=smooth(hinges[ix],12)
    d=direction(source)
    plane=unit(np.column_stack([np.zeros(len(x)),d[:,1:]]))
    hinge_dir=np.column_stack([np.cos(angles),np.zeros((len(x),2))])+np.sin(angles)[:,None]*plane
    second=swing_to(source,unit(hinge_dir))
    anchored=swing_to(prior,x)
    needed=anchored.inv().apply(y)
    phase=np.arctan2(plane[:,1]*needed[:,2]-plane[:,2]*needed[:,1],
                     plane[:,1]*needed[:,1]+plane[:,2]*needed[:,2])
    # Resolve the bend plane as a circular signal, including when a dancer
    # rolls through +/- pi. Keep the donor roll for nearly straight joints.
    weight=np.clip((np.sin(angles)-.035)/.26,0,1)
    target=weight*np.exp(1j*phase)+(1-weight)
    target=gaussian_filter1d(target.real,1.1)+1j*gaussian_filter1d(target.imag,1.1)
    twist=np.zeros_like(x)
    twist[:,0]=np.angle(target)
    fitted=anchored*R.from_rotvec(twist)
    # Smooth on SO(3), then remove only swing error. This leaves the donor's
    # local hinge rotation intact without clamping turns in camera space.
    first=swing_to(smooth(fitted,26),x)
    return first,second,ix

def retarget(q,z):
    donor=donor_rotations(z.read("scripts/vi_emotes/poses/billybounce.vian"))
    w,neutral,frame,hip=calibrate(z)
    turn=R.from_quat([0,0,1,0])
    def axis(k): return direction(R.from_quat(q[k]))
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

    body={name:turn*r*turn.inv() for name,r in result.items()}
    result={name:r*neutral[name] for name,r in body.items()}
    for tag,sign in [('L_',-1),('R_',1)]:
        for is_arm in (True,False):
            a,b,c=('UpperArm','Forearm','Hand') if is_arm else ('Thigh','Calf','Foot')
            a,b,c=[tag+k for k in (a,b,c)]
            reference=frame if is_arm else hip
            base=body['Spine6' if is_arm else 'Pelvis']
            ra=reference.inv()*w[a]
            rb=w[a].inv()*w[b]
            rc=w[b].inv()*w[c]
            x=base.inv().apply(turn.apply(axis(a)))
            y=base.inv().apply(turn.apply(axis(b)))
            tip=base.inv().apply(turn.apply(axis(c)))
            if is_arm:
                # Keep the elbow outside the ribcage, and folded wrists in front.
                x[:,0]=sign*np.maximum(sign*x[:,0],-.035)
                x=unit(x)
                for _ in range(8):
                    e=np.array([.205*sign,0,0])+.303*x
                    t=np.clip(-(e[:,:2]*y[:,:2]).sum(1)/np.maximum((y[:,:2]**2).sum(1),1e-6),0,.365)
                    p=e+y*t[:,None]
                    hit=(np.linalg.norm(p[:,:2],axis=1)<.20)&(p[:,2]<.04)&(p[:,2]>-.55)
                    y[hit,1]+=.22
                    y[hit,0]+=.09*sign
                    y=unit(y)
            else:
                x[:,0]=sign*np.maximum(sign*x[:,0],-.16)
                x=unit(x)
            ref=np.column_stack((direction(ra),direction(ra*rb),.3*direction(ra*rb*rc)))
            target=np.column_stack((x,y,.3*tip))
            ix=path(ref,target,ra,rb)
            # Swing the entire limb toward the tracked target, keeping native
            # roll and local hinge axes from the matched RAGE poses.
            native_bend=donor[a].inv()*donor[b]
            first,second,phase=native_chain(x,y,smooth(ra[ix],16),native_bend,is_arm)
            native_end=donor[b].inv()*donor[c]
            end=smooth(native_end[phase],9)
            # Wrist/ankle swing is bounded relative to the original clip.
            end=aim(end,[1,0,0],(first*second).inv().apply(tip),24 if is_arm else 32)
            result[a]=base*first
            result[b]=result[a]*second
            result[c]=result[b]*end
            if is_arm:
                k=tag+'Clavicle'
                result[k]=base*smooth((reference.inv()*w[k])[ix],6)
                for name in w:
                    if name.startswith(tag+'Finger'):
                        result[name]=result[c]*(donor[c].inv()*donor[name]).mean()
            else:
                k=tag+'Toe0'
                result[k]=result[c]*(donor[c].inv()*donor[k]).mean()
            err=np.rad2deg(np.arccos(np.clip((direction(first)*x).sum(1),-1,1)))
            print(a,'median angle error',round(np.median(err),2),'p95',round(np.percentile(err,95),2),flush=True)
            distal=np.rad2deg(np.arccos(np.clip((direction(first*second)*y).sum(1),-1,1)))
            print(b,'distal angle p50/p95',np.percentile(distal,[50,95]),flush=True)
            assert np.isfinite(distal).all() and np.max(err)<.05 and np.median(distal)<35
    clearance(result,body['Spine6'],body['Pelvis'])
    return result,neutral

def clearance(w, chest, hip):
    # Approximate body envelopes for two builds, in metres. Rotate chains
    # together so that elbow, knee, wrist and finger local poses survive.
    for side,s in [('L_',-1),('R_',1)]:
        for arm,base in [(True,chest),(False,hip)]:
            keys=('UpperArm','Forearm','Hand') if arm else ('Thigh','Calf','Foot')
            a,b,c=[side+k for k in keys]
            inv=base.inv()
            x,y,z=[direction(inv*w[k]) for k in (a,b,c)]
            if arm:
                clav=direction(inv*w[side+'Clavicle'])
                builds=[(.063,.166,.300,.259),(.051,.133,.272,.263)]
            else:
                builds=[(.094,0,.446,.425),(.061,0,.418,.415)]
            offsets=[]
            for width,length,u,v in builds:
                start=np.array([width*s,0.,0.])+length*clav if arm else np.broadcast_to([width*s,0.,0.],x.shape)
                elbow=u*x
                wrist=elbow+v*y
                offsets.append((start,np.stack([.65*elbow,elbow,elbow+.33*v*y,elbow+.67*v*y,wrist,wrist+(.095 if arm else .10)*z],1)))
            rot=R.identity(len(x))
            history=[]
            for step in range(19):
                torque=np.zeros_like(x)
                errors=[]
                for start,links in offsets:
                    r=np.einsum('nij,nkj->nki',rot.as_matrix(),links)
                    p=start[:,None,:]+r
                    if arm:
                        # Rounded torso with clearance for the limb radius.
                        d=p.copy()
                        d[:,:,2]-=np.clip(d[:,:,2],-.40,-.12)
                        d[:,:,1]-=.025
                        radii=np.array([.207,.182,.145])
                        dist=np.linalg.norm(d/radii,axis=2)
                        normal=d/radii**2
                        normal[:,:,0]+=s*.65
                        push=unit3(normal)*(.18*np.maximum(0,1.025-dist))[:,:,None]
                        errors.append(dist<1)
                    else:
                        # Keep knees and shins on their side, permit crossed feet.
                        gap=np.array([.047,.048,.04,.026,-.012,-.04])-s*p[:,:,0]
                        push=np.zeros_like(p)
                        push[:,:,0]=s*np.maximum(gap,0)
                        errors.append(gap>.003)
                    torque+=np.sum(np.cross(r,push)/np.maximum(.04,(r*r).sum(2,keepdims=True)),1)
                history.append(np.any(np.concatenate(errors,1),1))
                if step==18: break
                delta=gaussian_filter1d(torque,.9,axis=0)*.20
                delta*=np.minimum(1,.075/np.maximum(np.linalg.norm(delta,axis=1,keepdims=True),1e-8))
                rot=bounded(R.from_rotvec(delta)*rot,42)
            print(a,'envelope overlap frames',history[0].sum(),'->',history[-1].sum(),flush=True)
            adjust=base*rot*inv
            for k in w:
                if k in (a,b,c) or k.startswith(side+('Finger' if arm else 'Toe')):
                    w[k]=adjust*w[k]

def unit3(x):
    return x/np.maximum(np.linalg.norm(x,axis=2,keepdims=True),1e-9)
