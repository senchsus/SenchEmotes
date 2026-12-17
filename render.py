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
    by_hash={key(k):v for k,v in q.items()}
    out=np.zeros((n,3+count*4),dtype='<f4')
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
    print(i,n,matched,flush=True)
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
