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
    for j in range(33):
        good=np.isfinite(p[:,j,0]) & (p[:,j,3]>.3)
        if good.sum()<3: good=np.isfinite(p[:,j,0])
        if good.sum()<3: raise ValueError(f'No pose in {i}')
        for k in range(3): p[:,j,k]=np.interp(t,t[good],p[good,j,k])
    p=gaussian_filter1d(p[:,:,:3],1.15,axis=0)
    if i in (1,2,8,9):
        # Preserve image-space motion discarded by the pelvis-relative 3D model.
        xy=track['screen']
        for j in range(33):
            ok=np.isfinite(xy[:,j,0])
            for k in range(2):
                xy[:,j,k]=np.interp(t,t[ok],xy[ok,j,k])
        xy=gaussian_filter1d(xy,1.25,axis=0)
        pelvis=xy[:,23:25].mean(1)
        torso=xy[:,11:13].mean(1)-pelvis
        scale=.49/np.percentile(np.linalg.norm(torso,axis=1),85)
        rel=(xy-pelvis[:,None])*scale
        for k,axis in enumerate([0,2]):
            p[:,23:33,axis]=.85*rel[:,23:33,k]+.15*p[:,23:33,axis]
        if i==2:
            # Anchor shoulder, wrist and head positions in the source image during inversions.
            for k,axis in enumerate([0,2]):
                p[:,:23,axis]=.85*rel[:,:23,k]+.15*p[:,:23,axis]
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
    by_hash=retarget(q,header,count,key,raw)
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
    ids=np.linspace(0,len(p)-1,n).round().astype(int)
    matched=0
    for j in range(count):
        h,_,parent=struct.unpack_from('<IIi',header,68+j*32)
        dest=out[:,3+j*4:7+j*4]
        if h in by_hash:
            dest[:]=by_hash[h][ids]
            matched+=1
        elif 0<=parent<j: dest[:]=out[:,3+parent*4:7+parent*4]
        else: dest[:,3]=1
        dots=np.sum(dest[1:]*dest[:-1],axis=1)
        dest[1:]*=np.cumprod(np.where(dots<0,-1,1))[:,None]
    assert matched>=24 and np.isfinite(out).all(),matched
    def read_rot(name):
        j=next(j for j in range(count) if struct.unpack_from('<I',header,68+j*32)[0]==key(name))
        return Rotation.from_quat(out[:,3+j*4:7+j*4])
    neck=['Spine6','Neck0','Neck2','Head']
    worst=max(np.rad2deg((read_rot(a).inv()*read_rot(b)).magnitude()).max() for a,b in zip(neck,neck[1:]))
    tilt=np.rad2deg((read_rot('Spine6').inv()*read_rot('Head')).magnitude()).max()
    print('rig check',i,n,matched,'neck joint',worst,'head vs chest',tilt,flush=True)
    assert worst<8 and tilt<21 and np.allclose(np.linalg.norm(out[:,3:].reshape(-1,4),axis=1),1,atol=.0001)
    return bytes(header)+out.tobytes(),length

s=base.s.replace('LOCKER EMOTES','SenchEmotes').replace('"VI Emotes"', '"SenchEmotes"')
entries=[]
for i in [1,2,8,9]:
    data,length=clip(i)
    name=f'sench{i}'
    Path(name+'.vian').write_bytes(data)
    entries.append(f'    if i == {i} then entry = {{id="{name}", label="Motion {i}", kind="rdr", pose="{name}", loop=true, intro_s=0, loop_s={length:.6f}, loop_wav="emotes/{i}.wav", walk=false, party=false}} end')
s=s.replace('table.insert(selected, entry)', '\n'.join(entries)+'\n        table.insert(selected, entry)')
assert s.count('label="Motion ')==4
with zipfile.ZipFile("SenchEmotes-3D.zip","w",zipfile.ZIP_DEFLATED) as out:
    out.writestr(base.name,s)
    out.write('VI-Emotes-LICENSE.txt')
    for i in [1,2,8,9]:
        out.write(f'scripts/emotes/{i}.wav')
        out.write(f'sench{i}.vian',f'scripts/vi_emotes/poses/sench{i}.vian')
with zipfile.ZipFile("SenchEmotes-3D.zip") as out:
    assert out.testzip() is None
