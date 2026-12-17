import sys,struct,zipfile,subprocess
import numpy as np
from scipy.spatial.transform import Rotation
import moderngl as gl
from PIL import Image,ImageDraw,ImageFont
i=int(sys.argv[1])
z=zipfile.ZipFile("SenchEmotes-3D.zip")
raw=z.read(f"scripts/vi_emotes/poses/sench{i}.vian")
open("track.wav","wb").write(z.read(f"scripts/vi_emotes/rdr/sench{i}/loop.wav"))
ver,fps,n,b=struct.unpack_from("<IfII",raw,4)
assert raw[:4]==b'VIAN' and ver==3 and fps==60
keys={struct.unpack_from("<I",raw,68+32*j)[0]:j for j in range(b)}
frames=np.frombuffer(raw,dtype='<f4',offset=68+b*32).reshape(n,3+4*b)
def key(name):
    h=0
    for b in ('skel_'+name.lower()).encode():
        h=((h+b)*1025)&0xffffffff
        h ^= h>>6
    h=h*9&0xffffffff
    h ^= h>>11
    return h*32769&0xffffffff


def axis(name,k=0):
    j=keys[key(name)]
    rot=Rotation.from_quat(frames[:,3+4*j:7+4*j])
    mode=struct.unpack_from('<I',raw,68+j*32+16)[0]&3
    if struct.unpack_from('<f',raw,32)[0]>0:
        turn=Rotation.from_quat([0,0,1,0])
        rot=turn.inv()*rot if mode==3 else turn.inv()*rot*turn
    if mode==0 and k==0:
        if name.startswith(('Spine','Neck')): return rot.apply([0,0,1])
        if name.endswith(('Thigh','Calf')): return rot.apply([0,0,-1])
        if name.endswith('Foot'): return rot.apply([0,-1,0])
        if name.startswith('R_'): return rot.apply([-1,0,0])
    return rot.as_matrix()[:,:,k]
white=[.81,.89,.97]; dark=[.12,.19,.29]; blue=[.12,.76,.98]; gold=[1,.47,.18]
parts=[]
def add(p,v,r,c,width=None):
    a=v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)
    x=np.cross(a,np.eye(3)[np.argmin(abs(a),axis=1)])
    x/=np.linalg.norm(x,axis=1,keepdims=True)
    parts.append(np.column_stack([p,x*r,np.cross(a,x)*(width or r),v,np.tile(c,(n,1))]))
def limb(p,q,r,c):
    add((p+q)/2,(q-p)*.59,r,c)
def ball(p,r,c):
    add(p,np.tile([0,0,r],(n,1)),r,c)
root=frames[:,:3].copy()
if struct.unpack_from('<f',raw,32)[0]>0: root[:,:2]*=-1
up=sum(axis('Spine'+str(j)) for j in range(7))/7
up/=np.maximum(np.linalg.norm(up,axis=1,keepdims=True),1e-6)
lateral=axis('L_Clavicle')-axis('R_Clavicle')
lateral/=np.maximum(np.linalg.norm(lateral,axis=1,keepdims=True),1e-6)
shoulder=root+.49*up
neck=axis('Neck0')
head=shoulder+neck*.21
add(root,lateral*.16,.115,dark)
limb(root,shoulder,.118,dark)
add(root+.36*up,axis('Spine6')*.196,.159,white)
limb(shoulder,head,.066,dark)
add(head,neck*.137,.109,white)
face=head-np.cross(neck,lateral)*.067
add(face,lateral*.11,.069,dark)
add(face-np.cross(neck,lateral)*.06,lateral*.073,.012,blue)
for side,sign,tint in [('L_',1,blue),('R_',-1,gold)]:
    for start,chain in [(root+sign*.095*lateral,[('Thigh',.435,.092),('Calf',.43,.072),('Foot',.166,.063)]),
                        (shoulder+.21*axis(side+'Clavicle'),[('UpperArm',.303,.063),('Forearm',.265,.057),('Hand',.14,.049)])]:
        for j,(bone,length,r) in enumerate(chain):
            end=start+length*axis(side+bone)
            ball(start,r*.92,tint if j==0 else dark)
            limb(start,end,r,white if j<2 else tint)
            start=end
data=np.stack(parts,axis=1).astype('f4')
assert np.isfinite(data).all()
# Fit both cameras to the entire clip without changing the root trajectory.
radius=np.max(np.linalg.norm(data[:,:,:3],axis=2))+.20
W,H=1280,720
ctx=gl.create_standalone_context(backend='egl')
fb=ctx.simple_framebuffer((W,H));fb.use()
ctx.enable(gl.DEPTH_TEST)
prog=ctx.program(vertex_shader="""#version 330
in vec3 pos,center,u,v,w,color;
uniform mat3 cam;
uniform float scale;
out vec3 N,C;
void main(){
 mat3 m=cam*mat3(u,v,w);
 vec3 p=cam*center+m*pos;
 gl_Position=vec4(p.x*scale,p.z*scale*.88889,p.y*.25,1.);
 N=transpose(inverse(m))*pos;
 C=color;
}""",fragment_shader="""#version 330
in vec3 N,C;
out vec4 frag;
void main(){
 vec3 n=normalize(N);
 float d=max(0.,dot(n,normalize(vec3(-.5,-.65,.8))));
 float rim=pow(1.-abs(n.y),3.);
 frag=vec4(C*(.45+.62*d)+vec3(.18,.37,.52)*rim,1.);
}""")
prog['scale'].value=1/radius
verts=[]
def point(j,k):
    t=j*np.pi/14; a=k*np.pi/10
    return [np.sin(t)*np.cos(a),np.sin(t)*np.sin(a),np.cos(t)]
for j in range(14):
    for k in range(20):
        quad=[point(j,k),point(j+1,k),point(j+1,k+1),point(j,k+1)]
        verts.extend(quad[t] for t in (0,1,2,0,2,3))
inst=ctx.buffer(reserve=data[0].nbytes)
vao=ctx.vertex_array(prog,[(ctx.buffer(np.array(verts,'f4')),'3f','pos'),(inst,'3f 3f 3f 3f 3f /i','center','u','v','w','color')])
cams=[Rotation.from_euler('zx',[a,-6],degrees=True).as_matrix().T.astype('f4').tobytes() for a in (0,65)]
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',20)
out=f'SenchEmotes-{i:02}.mp4'
proc=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1280x720','-r','60','-i','-','-i','track.wav','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',out],stdin=subprocess.PIPE)
for f,frame in enumerate(data):
    fb.clear(.038,.063,.109)
    inst.write(frame.tobytes())
    for k,cam in enumerate(cams):
        ctx.viewport=(640*k,0,640,720)
        prog['cam'].write(cam)
        vao.render(instances=len(parts))
    im=Image.frombytes('RGB',(W,H),fb.read(components=3)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    d=ImageDraw.Draw(im)
    d.line((640,60,640,655),'#273750')
    for x,label in [(28,'АНФАС'),(670,'РАКУРС 65°')]:
        d.text((x,24),label,font=font,fill='#98c3df')
    d.text((28,663),f'SenchEmotes   /   {i:02}',font=font,fill='white')
    d.text((1000,663),f'{f+1:04} / {n:04}     60 FPS',font=font,fill='white')
    d.rectangle((0,714,round(W*(f+1)/n),719),fill='#30c4ff')
    if f==n//2: im.save(out.replace('.mp4','.jpg'))
    proc.stdin.write(im.tobytes())
proc.stdin.close()
assert proc.wait()==0
actual=subprocess.check_output(['ffprobe','-v','error','-select_streams','v','-show_entries','stream=nb_frames','-of','csv=p=0',out])
assert int(actual)==n
print(out,n)
