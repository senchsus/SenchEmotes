import io, struct, wave
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation
from pathlib import Path
import zipfile
import make_3d as base

def key(name):
    h=0
    for b in ('skel_'+name.lower()).encode():
        h=((h+b)*1025)&0xffffffff
        h ^= h>>6
    h=h*9&0xffffffff
    h ^= h>>11
    return h*32769&0xffffffff

def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-7)

def basis(x,up):
    a=unit(x)
    b=unit(np.cross(up,a))
    return Rotation.from_matrix(np.stack([a,b,np.cross(a,b)],axis=-1)).as_quat()

def clip(i):
    track=np.load(f'{i}.npz')
    p=track['points']
    fps=float(track['fps'])
    t=np.arange(len(p))
    from scipy.interpolate import PchipInterpolator
    from scipy.ndimage import median_filter
    xy=track['screen'].copy()
    confidence=np.nan_to_num(p[:,:,3],nan=0.)
    # Reject isolated spikes, preserving sustained fast motion. Use the same
    # trusted times in image and world space, including during inversions.
    parents={13:11,14:12,15:13,16:14,19:15,20:16,25:23,26:24,27:25,28:26,29:27,30:28,31:27,32:28}
    score=confidence.copy()
    for j,parent in parents.items():
        score[:,j]=np.minimum(score[:,j],confidence[:,parent])
    repaired=0
    for j in range(33):
        values=np.column_stack([p[:,j,:3],xy[:,j,:2]])
        valid=np.isfinite(values).all(1)
        if valid.sum()<3: raise ValueError(f'No pose in {i} joint {j}')
        seed=np.column_stack([np.interp(t,t[valid],col[valid]) for col in values.T])
        deviation=np.linalg.norm(seed[:,:3]-median_filter(seed[:,:3],size=(5,1),mode='nearest'),axis=1)
        good=valid & (score[:,j]>(.55 if j in parents else .32)) & (deviation<.085)
        if good.sum()<3: good=valid & (score[:,j]>.25)
        if good.sum()<3: good=valid
        indices=t[good]
        estimate=PchipInterpolator(indices,values[good],axis=0)(t.clip(indices[0],indices[-1]))
        repaired+=int((~good).sum())
        p[:,j,:3]=estimate[:,:3]
        xy[:,j,:2]=estimate[:,3:]
    print('joint samples reconstructed',i,repaired,'of',len(t)*33,flush=True)
    p=gaussian_filter1d(p[:,:,:3],1.15,axis=0)
    if i in (1,2,8,9):
        screen_weight=.85*gaussian_filter1d(np.clip((score-.3)/.45,0.,1.),1.5,axis=0)
        xy=gaussian_filter1d(xy,1.25,axis=0)
        pelvis=xy[:,23:25].mean(1)
        torso=xy[:,11:13].mean(1)-pelvis
        scale=.49/np.percentile(np.linalg.norm(torso,axis=1),85)
        rel=(xy-pelvis[:,None])*scale
        for k,axis in enumerate([0,2]):
            p[:,23:33,axis]=p[:,23:33,axis]+screen_weight[:,23:33]*(rel[:,23:33,k]-p[:,23:33,axis])
        if i==2:
            # Anchor shoulder, wrist and head positions in the source image during inversions.
            for k,axis in enumerate([0,2]):
                p[:,:23,axis]=p[:,:23,axis]+screen_weight[:,:23]*(rel[:,:23,k]-p[:,:23,axis])
    hip=(p[:,23]+p[:,24])/2
    chest=(p[:,11]+p[:,12])/2
    up=chest-hip
    side=p[:,11]-p[:,12]
    forward=np.cross(up,side)
    q={}
    q['Pelvis']=basis(p[:,23]-p[:,24],up)
    q['Spine_Root']=basis(up,forward)
    for n in range(7): q['Spine'+str(n)]=q['Spine_Root']
    q['Neck0']=q['Neck2']=basis((p[:,7]+p[:,8])/2-chest,forward)
    q['Head']=basis(p[:,7]-p[:,8],up)
    for d,tag in enumerate(['L_','R_']):
        for bone,a,b in [('UpperArm',11,13),('Forearm',13,15),('Hand',15,19),('Thigh',23,25),('Calf',25,27),('Foot',29,31)]:
            q[tag+bone]=basis(p[:,b+d]-p[:,a+d],forward if bone!='Foot' else up)
        q[tag+'Clavicle']=basis(p[:,11+d]-chest,up)
        q[tag+'Toe0']=q[tag+'Foot']
    raw=base.z.read('scripts/vi_emotes/poses/billybounce.vian')
    count=struct.unpack_from('<I',raw,16)[0]
    header=bytearray(raw[:68+32*count])
    assert 20<count<150
    with wave.open(f'scripts/emotes/{i}.wav') as w: length=w.getnframes()/w.getframerate()
    n=len(p)
    assert abs(n/fps-length)<.15
    struct.pack_into('<fIIII',header,8,fps,n,count,1,0)
    from rig import retarget
    rotations,neutral=retarget(q,base.z)
    out=np.zeros((n,3+count*4),dtype='<f4')
    if i in (1,2,8,9):
        # Match the support foot in screen space, including simultaneous takeoff.
        soles=xy[:,[27,28,29,30,31,32],1].min(1)*scale
        lift=np.maximum(0,soles-np.percentile(soles,20))
        feet=[]
        def direction(bone):
            return Rotation.from_quat(q[bone]).as_matrix()[:,:,0]
        for tag,sign in [('L_',1),('R_',-1)]:
            ankle=sign*.095*direction('Pelvis')+.435*direction(tag+'Thigh')+.43*direction(tag+'Calf')
            toe=ankle+.166*direction(tag+'Foot')
            feet.append(np.minimum(ankle[:,2],toe[:,2]))
        contacts=list(feet)
        if i==2:
            shoulder=.49*direction('Spine_Root')
            head=shoulder+.21*direction('Neck0')
            contacts.extend([head[:,2]-.115,shoulder[:,2]-.07,np.full(n,-.08)])
            for tag in ('L_','R_'):
                elbow=shoulder+.21*direction(tag+'Clavicle')+.303*direction(tag+'UpperArm')
                wrist=elbow+.265*direction(tag+'Forearm')
                hand=wrist+.14*direction(tag+'Hand')
                contacts.extend([elbow[:,2],wrist[:,2],hand[:,2]])
            # Only simultaneous clearance of all possible supports counts as flight.
            lowest=xy[:,:,1].min(1)*scale
            lift=np.maximum(0,lowest-np.percentile(lowest,20))
            print('non-foot support frames',np.sum(np.argmin(contacts,axis=0)>=2))
        support=np.min(contacts,axis=0)
        z=gaussian_filter1d(lift-support,1)
        if i!=1:
            observed=(pelvis[:,1]-np.median(pelvis[:12,1]))*scale+np.median(z[:12])
            z=gaussian_filter1d(np.maximum(-support-.015,.62*z+.38*observed),1)
        out[:,2]=z-np.median(z[:12])
        out[:,0]=(pelvis[:,0]-np.median(pelvis[:12,0]))*scale
        print('slot',i,'root range',np.ptp(z),'foot lift',lift.max(),'peak frame',lift.argmax(),'leg excursions',np.ptp(feet,axis=1))
        assert np.ptp(z)>.01 and np.min(np.ptp(feet,axis=1))>.01
        if i==2: assert np.sum(np.argmin(contacts,axis=0)>=2)>30
    out[:,:2]*=-1  # camera XY -> RAGE XY
    import rdr_skel as S
    import vian_writer as V
    # Export local rotations through the same FK and VIAN writer as VI Emotes.
    local={}
    for j,(name,_,_) in enumerate(V.BONES):
        parent=V.entry_parent(name)
        rot=rotations[name[5:]]
        if parent>=0:
            rot=rotations[V.BONES[parent][0][5:]].inv()*rot
        a=rot.as_quat()
        a[1:]*=np.cumprod(np.where((a[1:]*a[:-1]).sum(1)<0,-1.,1.))[:,None]
        local[name]=a
    frames=[(S.world({k:v[j] for k,v in local.items()},V.PARENTS),out[j,:3]) for j in range(n)]
    dest=Path(f'sench{i}.vian')
    V.FPS=float(fps)
    V.write_vian(dest,frames,0)
    encoded=dest.read_bytes()
    # Transplant only timing and per-frame payload into the exact Billy Bounce template.
    start=68+32*count
    assert encoded[32:start]==raw[32:start]
    data=bytearray(raw[:start])
    struct.pack_into('<fI',data,8,float(fps),n)
    struct.pack_into('<II',data,20,1,0)
    data.extend(encoded[start:])
    assert data[:8]==raw[:8] and data[16:20]==raw[16:20] and data[28:start]==raw[28:start]
    assert len(data)==start+n*(12+16*count)
    print('Billy Bounce table identical',i,start-68,'bytes',flush=True)
    poses=np.frombuffer(data,'<f4',offset=68+32*count).reshape(n,-1)[:,3:].reshape(n,count,4)
    assert np.isfinite(poses).all() and np.allclose(np.linalg.norm(poses,axis=2),1,atol=.0001)
    for j,(name,_,_) in enumerate(V.BONES):
        dots=np.abs(np.sum(rotations[name[5:]].as_quat()*poses[:,j],axis=1))
        assert dots.min()>.99999,name
    print('VI Emotes FK verified',i,n,count,flush=True)
    return data,length

s=base.s
entries=[]
for i in [1,2,8,9]:
    data,length=clip(i)
    entries.append(f'{{id="sench{i}",label="Motion {i}",intro_s=0,loop_s={length:.8f},loops=true,move=false,loop_wav=true}}')
rows=[entries[0],entries[1]]+['native["'+k+'"]' for k in ['takethel','fresh','billybounce','getgriddy','jabbaswitchway']]+entries[2:]
lookup='local native = {}\nfor _, e in ipairs(RDR) do native[e.id] = e end\n'
lookup+='local selected = {'+', '.join(rows)+'}\n'
s=s.replace('for i, e in ipairs(RDR) do',lookup+'for i, e in ipairs(selected) do')
assert s.count('label="Motion ')==4 and 'ipairs(selected)' in s
assert s.split('local function do_play(',1)[1]==base.original.split('local function do_play(',1)[1]
with zipfile.ZipFile("SenchEmotes-3D.zip","w",zipfile.ZIP_DEFLATED) as out:
    out.writestr(base.name,s)
    out.write('VI-Emotes-LICENSE.txt')
    for i in [1,2,8,9]:
        out.write(f'scripts/emotes/{i}.wav',f'scripts/vi_emotes/rdr/sench{i}/loop.wav')
        out.write(f'sench{i}.vian',f'scripts/vi_emotes/poses/sench{i}.vian')
with zipfile.ZipFile("SenchEmotes-3D.zip") as out:
    assert out.testzip() is None
