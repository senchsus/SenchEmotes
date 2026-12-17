# From skicarver522/VI-Emotes v1.2 converter/rdr_to_vian.py
# Copyright (c) 2026 VI Emotes Contributors. MIT, see VI-Emotes-LICENSE.txt
import struct
import rdr_skel as S
FPS=60.0

def joaat(s):
    h = 0
    for ch in s.lower().encode():
        h = (h + ch) & 0xFFFFFFFF; h = (h + (h << 10)) & 0xFFFFFFFF; h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF; h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF

# (RDR2 bone, GTA fallback name or None, preferred child for the bone direction)
BONES = [("SKEL_Pelvis", None, None), ("SKEL_Spine_Root", None, "SKEL_Spine0")]
for i in range(7):
    BONES.append((f"SKEL_Spine{i}", None, f"SKEL_Spine{i + 1}" if i < 6 else "SKEL_Neck0"))
BONES += [("SKEL_Neck0", "SKEL_Neck_1", "SKEL_Neck2"), ("SKEL_Neck2", "SKEL_Neck_2", "SKEL_Head"), ("SKEL_Head", None, None)]
for s in "LR":
    BONES += [(f"SKEL_{s}_Clavicle", None, f"SKEL_{s}_UpperArm"), (f"SKEL_{s}_UpperArm", None, f"SKEL_{s}_Forearm"),
              (f"SKEL_{s}_Forearm", None, f"SKEL_{s}_Hand"), (f"SKEL_{s}_Hand", None, f"SKEL_{s}_Finger20")]
    for a in range(5):
        n = 3 if a == 0 else 4
        for b in range(n):
            BONES.append((f"SKEL_{s}_Finger{a}{b}", None, f"SKEL_{s}_Finger{a}{b + 1}" if b + 1 < n else None))
    BONES += [(f"SKEL_{s}_Thigh", None, f"SKEL_{s}_Calf"), (f"SKEL_{s}_Calf", None, f"SKEL_{s}_Foot"),
              (f"SKEL_{s}_Foot", None, f"SKEL_{s}_Toe0"), (f"SKEL_{s}_Toe0", None, None)]
INDEX = {b[0]: i for i, b in enumerate(BONES)}
PARENTS = S.parents()
OFFSET_BONES = {"SKEL_Pelvis", "SKEL_Spine_Root"}

def entry_parent(name):
    p = PARENTS.get(name)
    while p is not None and p not in INDEX:
        p = PARENTS.get(p)
    return INDEX.get(p, -1) if p else -1

def write_vian(path, frames, loop_start, loop=True):
    with open(path, "wb") as f:
        f.write(b"VIAN" + struct.pack("<IfIIIII", 3, FPS, len(frames), len(BONES), 1 if loop else 0, loop_start, 1))
        f.write(struct.pack("<9f", 1, 0, 0, 0, 1, 0, 0, 0, 1))
        for name, alt, child in BONES:
            flags = 3 | (4 if name in OFFSET_BONES else 0)
            f.write(struct.pack("<IIiiI3f", joaat(name), joaat(alt) if alt else 0, entry_parent(name),
                                INDEX.get(child, -1) if child else -1, flags, 1.0, 0.0, 0.0))
        buf = bytearray()
        for W, off in frames:
            buf += struct.pack("<3f", *off)
            for name, _, _ in BONES:
                buf += struct.pack("<4f", *W.get(name, (0.0, 0.0, 0.0, 1.0)))
        f.write(buf)

