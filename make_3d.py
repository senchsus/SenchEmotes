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
original=z.read(name).decode().replace("\r\n","\n")
edit('if settings.extra_pages then','if false then -- one wheel')
edit('add_pages("EMOTES", rdr_emotes)','add_pages("SenchEmotes", rdr_emotes)')
