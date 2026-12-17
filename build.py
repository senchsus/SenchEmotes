from pathlib import Path
import subprocess as sp, sys, re, wave
ff, folder=sys.argv[1:]
out=Path("scripts/emotes")
out.mkdir(parents=True,exist_ok=True)
icons=[]
for i in range(9):
    src=Path(folder)/("Download"+(f" ({i})" if i else "")+".mp4")
    cmd=[ff,"-v","error","-y","-i",str(src)]
    wav=out/f"{i+1}.wav"
    sp.run(cmd+["-vn","-ac","2","-ar","44100","-map_metadata","-1",str(wav)],check=True)
    with wave.open(str(wav)) as w:
        assert w.getnframes()>44100
    rgb=sp.check_output(cmd+["-ss","2","-frames:v","1","-vf","scale=48:52","-pix_fmt","rgb24","-f","rawvideo","-"])
    assert len(rgb)==48*52*3
    mask="".join("0" if b>r+55 and b>g+18 else "1" for r,g,b in zip(*[iter(rgb)]*3))
    runs=[]
    for y in range(52):
        for m in re.finditer("1+",mask[48*y:48*y+48]):
            runs.extend([m.start(),m.end(),y])
    assert runs
    icons.append("{"+",".join(map(str,runs))+"}")
Path("scripts/sench_emotes.luau").write_text("local icons = {\n"+",\n".join(icons)+"\n}\n"+Path("wheel.lua").read_text())