from pathlib import Path
import zipfile,hashlib,sys
source=Path(sys.argv[1])
assert hashlib.sha256(source.read_bytes()).hexdigest()=="f136b309967cb37b3b211f53b458a9f1582f092223cffb7d103cce17457e4661"
z=zipfile.ZipFile(source)
name="scripts/vi_emotes.luau"
s=z.read(name).decode().replace("\r\n","\n")
def edit(a,b):
 global s
 if s.count(a)!=1: raise ValueError(a)
 s=s.replace(a,b)
edit("local SLOTS = 8","local SLOTS = 9")
edit('add_pages("EMOTES", rdr_emotes)', '''local selected = {}
    local ids = {"", "", "takethel", "fresh", "billybounce", "getgriddy", "jabbaswitchway", "", ""}
    for i, id in ipairs(ids) do
        local entry = {label = "Audio " .. tostring(i), audio_slot = i, id = "preview_" .. tostring(i)}
        for _, clip in ipairs(rdr_emotes) do
            if id == clip.id then entry = clip break end
        end
        table.insert(selected, entry)
    end
    add_pages("LOCKER EMOTES", selected)''')
edit('if settings.extra_pages then\n        for _, list','if false then\n        for _, list')
sig='local function do_play(emote, from_sync: boolean?)'
edit('local function do_stop(everyone: boolean)','do_stop = function(everyone: boolean)')
edit(sig,'local do_stop\n'+sig+'''
    if emote.audio_slot then
        do_stop(true)
        pcall(vise.audio.play, "emotes/" .. tostring(emote.audio_slot) .. ".wav")
        return
    end
    if not pose_usable(emote) then
        toast("VI Emotes pose plugin required")
        return
    end''')
edit('start_scenario(ped, current.hash or DEFAULT_DANCE)\n            toast("Custom animation unavailable: GTA dance fallback")','do_stop(true)\n            toast("Animation unavailable")')
edit('if not start_scenario(ped, emote.hash or DEFAULT_DANCE) then','do')
for id in ['takethel','fresh','billybounce','getgriddy','jabbaswitchway']:
 assert z.read('scripts/vi_emotes/poses/'+id+'.vian')[:4]==b'VIAN'
 assert z.read('scripts/vi_emotes/rdr/'+id+'/loop.wav')[:4]==b'RIFF'
with zipfile.ZipFile("SenchEmotes-3D.zip","w",zipfile.ZIP_DEFLATED) as out:
 out.writestr(name,s)
 out.write("VI-Emotes-LICENSE.txt")
 for i in [1,2,8,9]: out.write(f"scripts/emotes/{i}.wav")
print("OK")