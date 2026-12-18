#include <cassert>
#include <cstdio>
#include <string>
#include <vector>
int _wfopen_s(FILE** out,const wchar_t* path,const wchar_t*) {
    std::wstring w(path);
    *out=fopen(std::string(w.begin(),w.end()).c_str(),"rb");
    return *out?0:1;
}
#include "pose_core.hpp"
using namespace vip;
int main(int argc,char** argv){
    assert(argc==4);
    const bool narrow=std::string(argv[3])=="narrow";
    std::string file=argv[1],err;
    Clip clip;
    if(!clip.load(std::wstring(file.begin(),file.end()).c_str(),err)){
        fprintf(stderr,"%s\n",err.c_str());return 2;
    }
    Skeleton s;
    s.entry_bone.assign(clip.entries.size(),-1);
    auto bone=[&](std::string name,int parent,V3 pos,Q rot=Q{}){
        int b=s.parent.size();
        s.parent.push_back(parent);s.bind_pos.push_back(pos);s.bind_rot.push_back(rot);
        for(size_t e=0;e<clip.entries.size();++e)
            if(clip.entries[e].tag==joaat(("SKEL_"+name).c_str()))s.entry_bone[e]=b;
        return b;
    };
    int root=bone("ROOT",-1,{}),hip=bone("Pelvis",root,{0,0,.92f});
    int spine=bone("Spine_Root",hip,{});
    for(int j=0;j<7;j++)spine=bone("Spine"+std::to_string(j),spine,{0,0,.07f});
    int neck=bone("Neck0",spine,{0,0,.06f});
    int head=bone("Head",bone("Neck2",neck,{0,0,.06f}),{0,0,.1f});
    std::vector<int> limbs;
    for(float side:{-1.f,1.f}){
        std::string t=side<0?"L_":"R_";
        int cl=bone(t+"Clavicle",spine,{side*(narrow?.032f:.04f),0,0},side<0?Q{0,0,1,0}:Q{});
        int arm=bone(t+"UpperArm",cl,{narrow?.14f:.17f,0,0});
        int fore=bone(t+"Forearm",arm,{narrow?.275f:.303f,0,0});
        bone(t+"Hand",fore,{narrow?.24f:.265f,0,0});
        int thigh=bone(t+"Thigh",hip,{side*(narrow?.108f:.095f),0,0},Q{0,.70710678f,0,.70710678f});
        int calf=bone(t+"Calf",thigh,{narrow?.39f:.435f,0,0});
        int foot=bone(t+"Foot",calf,{narrow?.40f:.43f,0,0},Q{0,0,.70710678f,.70710678f});
        bone(t+"Toe0",foot,{.16f,0,0});
        limbs.insert(limbs.end(),{arm,fore,thigh,calf});
    }
    Retarget bind,live;
    assert(bind.prepare(clip,s));assert(live.prepare(clip,s));
    live.configure_grounding(clip,s,live.offset_bones,s.bind_rot,s.bind_pos);
    assert(live.used_live_basis);
    float facing=dot(rotate(bind.basis,{0,1,0}),rotate(live.basis,{0,1,0}));
    std::vector<Q> q;std::vector<V3> p;
    int changed=0;
    for(unsigned k=0;k<clip.frames;k++){
        bind.evaluate(clip,s,k/clip.fps,q,p);
        live.evaluate(clip,s,k/clip.fps,q,p);
        for(auto rot:q){
            assert(std::isfinite(qdot(rot,rot)) && std::abs(qdot(rot,rot)-1.f)<.001f);
        }
        for(int b:limbs){
            float d=dot(rotate(bind.world[b],{1,0,0}),rotate(live.world[b],{1,0,0}));
            assert(std::isfinite(d));
            changed+=d<.999f;
        }
    }
    printf("%s facing dot %.3f changed limb axes %d / %u\n",file.c_str(),facing,changed,clip.frames*8);
    if(std::string(argv[2])=="new")return facing<.999f||changed!=0;
    return 0;
}