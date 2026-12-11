# build.py — nvlddmkm 补丁 (P2 + P3a + P3b + P4a + P4b + P6a + P6b + P7)
#
# 治三个 bugcheck:
#   0x116 VIDEO_TDR_FAILURE              — 检查点 A (P4a/P4b) + 检查点 B (P6a)
#   0x119 VIDEO_SCHEDULER_INTERNAL_ERROR — P6b
#   0x113 UNEXPECTED_DEFERRED_DESTRUCTION — P7
#
# P6/P7 原理: sub eax,4 后 type=1 -> 0xFFFFFFFD (ja 成立, 走真实现);
#             type=4 -> 0, type=5 -> 1 (ja 不成立, 落失败分支). 改 jmp 后 type=4/5 也走真实现.
#             type=1 行为完全不变 (原本就跳真实现) — 无损.
#
# 用法:
#   python build.py                 # dry-run 校验
#   python build.py --apply         # 落盘到 patch/
#   python build.py --src=<路径>    # 显式指定原版源
import struct, sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from identify import find_original_source

APPLY = "--apply" in sys.argv

# 源文件: --src= 显式指定; 否则自动找系统里未打补丁的原版
NV_SRC = None
for a in sys.argv[1:]:
    if a.startswith("--src="):
        NV_SRC = a[6:]

if NV_SRC is None:
    NV_SRC, _tried = find_original_source()
    if NV_SRC is None:
        print("!!! 找不到未打补丁的原版驱动, 无法生成补丁\n")
        print("扫过的候选:")
        for p, v in _tried:
            print(f"    {v:12s} {p}")
        if not _tried:
            print("    (DriverStore 里没有 nv_dispi.inf_amd64_* 目录)")
        print("\n解决: 装 NVIDIA 32.0.16.1742 版驱动后重试, 或显式指定源:")
        print("      python apply_patches_p7.py --src=<原版 nvlddmkm.sys 完整路径>")
        sys.exit(1)
    print(f"自动定位原版源: {NV_SRC}")

print(f"源文件: {NV_SRC}")

def load(P):
    d = bytearray(open(P, "rb").read())
    pe = struct.unpack_from("<I", d, 0x3c)[0]
    nsec = struct.unpack_from("<H", d, pe+6)[0]
    sec_sz = struct.unpack_from("<H", d, pe+20)[0]
    opt = pe + 24
    SECS = []
    for i in range(nsec):
        o = opt + sec_sz + 40*i
        name = d[o:o+8].rstrip(b"\0").decode(errors="replace")
        vs, va, rs, ro = struct.unpack_from("<IIII", d, o+8)
        SECS.append((name, va, vs, ro, rs))
    return d, SECS

def raw_of(SECS, rva):
    for name, va, vs, ro, rs in SECS:
        if va <= rva < va + max(vs, rs):
            return ro + (rva - va)
    raise ValueError(f"no section for 0x{rva:X}")

def rel32(src_next, tgt): return struct.pack("<i", tgt - src_next)
def rel8(src_next, tgt):
    r = tgt - src_next
    assert -128 <= r <= 127, f"rel8 overflow {r}"
    return struct.pack("<b", r)

PATCHES = []
CAVE1  = 0xCEDDC7
CAVE2  = 0xCEDE43
CAVE2B = 0xCEDE60

# ---------- P2: 0xD1 门 ----------
cave1 = (b"\xff\x15" + rel32(CAVE1+6, 0xE02A80)
         + b"\x3c\x02"
         + b"\x72" + rel8(CAVE1+0x0A, CAVE1+0x0E)
         + b"\x33\xc0"
         + b"\xeb" + rel8(CAVE1+0x0E, CAVE1+0x13)
         + b"\xe8" + rel32(CAVE1+0x13, 0x173D080)
         + b"\xe9" + rel32(CAVE1+0x18, 0x1258B2))
assert len(cave1) == 24, len(cave1)
PATCHES += [
    (0x1258AD, "e8 ce 77 61 01", "e9 " + rel32(0x1258B2, CAVE1).hex(), "P2a 125860 call->jmp cave1"),
    (CAVE1, None, cave1.hex(), "P2b cave1 IRQL 门 (24B)"),
]

# ---------- P3a: 0x133 stall cap ----------
cave2 = (b"\x83\xfb\x1e"
         + b"\x7e" + rel8(CAVE2+5, CAVE2+10)
         + b"\xbb\x1e\x00\x00\x00"
         + b"\x69\xcb\xe8\x03\x00\x00"
         + b"\xe9" + rel32(CAVE2+21, 0xEB166))
assert len(cave2) == 21, len(cave2)
PATCHES += [
    (0xEB160, "69 cb e8 03 00 00", "e9 " + rel32(0xEB165, CAVE2).hex() + "90", "P3a EB0E0 imul->jmp cave2 + nop"),
    (CAVE2, None, cave2.hex(), "P3b cave2 stall<=30ms (21B)"),
]

# ---------- P3b: 0x133 drain 预算 ----------
cave2b = (b"\x8b\x1d" + rel32(CAVE2B+6, 0x13B59F4)
          + b"\x83\xfb\x64"
          + b"\x7e" + rel8(CAVE2B+11, CAVE2B+16)
          + b"\xbb\x64\x00\x00\x00"
          + b"\xe9" + rel32(CAVE2B+21, 0x115FE2))
assert len(cave2b) == 21, len(cave2b)
PATCHES += [
    (0x115FDC, "8b 1d 12 fa 29 01", "e9 " + rel32(0x115FE1, CAVE2B).hex() + "90", "P3c 115E20 预算->jmp cave2b + nop"),
    (CAVE2B, None, cave2b.hex(), "P3d cave2b drain<=100 (21B)"),
]

# ---------- P4: 0x116 检查点 A (DxgkDdiResetDevice) ----------
# 复位成功支 / 失败支的 ret 前把返回值清零 -> dxgkrnl 判复位成功
PATCHES += [
    (0x18390C9, "8b c6", "33 c0", "P4a ResetDevice 成功支 ret 前 mov eax,esi -> xor eax,eax"),
    (0x18391D9, "8b c3", "33 c0", "P4b ResetDevice 失败支 ret 前 mov eax,ebx -> xor eax,eax"),
]

# ---------- P6: 无损修 type=4/5 错误路由 ----------
# 两个 DDI 同构: sub eax,4 / cmp eax,1 / ja 真实现
#   type=1: sub 后 0xFFFFFFFD -> ja 成立 -> 真实现 (不变)
#   type=4: sub 后 0         -> ja 不成立 -> 落失败分支 (bug)
#   type=5: sub 后 1         -> ja 不成立 -> 落失败分支 (bug)
# 改 ja(77) -> jmp(EB): type=4/5 也走真实现, type=1 行为完全不变
PATCHES += [
    (0x183B13E, "77 73", "eb 73", "P6a [obj+0x2F8] DDI: ja->jmp (type=4/5 走真实现, 修 0x116 检查点 B)"),
    (0x1836015, "77 7f", "eb 7f", "P6b DDI[401]: ja->jmp (type=4/5 走真实现, 修 0x119)"),
]

# ---------- P7: 0x113 UNEXPECTED_DEFERRED_DESTRUCTION ----------
# thunk[142] = [obj+0x318] 延迟销毁 DDI, 结构与 0x183B0F0 完全一致 (1156B/241条)
# 0x183BA5E ja -> 0x183BAD3 (真实现: test rbp / cmp [rcx+0xD3E4] / 调子DDI)
PATCHES += [
    (0x183BA5E, "77 73", "eb 73", "P7 [obj+0x318] 延迟销毁 DDI: ja->jmp (修 0x113)"),
]

d, SECS = load(NV_SRC)
print(f"源文件大小: {len(d):,} B")

# 源文件身份校验: 读补丁点字节特征, 确认是未打补丁的原版
MARKERS = [
    (0x183B13E, "7773", "P6a"),
    (0x1836015, "777f", "P6b"),
    (0x183BA5E, "7773", "P7"),
    (0x18390C9, "8bc6", "P4a"),
    (0x18391D9, "8bc3", "P4b"),
]
bad = []
for rva, want, tag in MARKERS:
    r = raw_of(SECS, rva)
    got = bytes(d[r:r+2]).hex()
    if got != want:
        bad.append(f"{tag} 0x{rva:07X}: 期望 {want} 实际 {got}")
if bad:
    print("\n!!! 源文件不是原版 (补丁点字节对不上):")
    for x in bad: print("   ", x)
    print("\n源必须是未打补丁的原版驱动。用 identify_driver.py 确认文件身份。")
    sys.exit(1)
print(f"源文件身份校验 OK ({len(MARKERS)} 个补丁点字节特征匹配原版)")

ok = True
print()
for rva, exp, new, desc in PATCHES:
    r = raw_of(SECS, rva)
    nb = bytes.fromhex(new)
    cur = bytes(d[r:r+len(nb)])
    stat = "CAVE" if exp is None else "SITE"
    if exp is not None:
        good = cur.hex(" ").lower() == exp.lower()
        match = "  expect-OK" if good else f"  EXPECT-GOT {cur.hex(' ')}"
        if not good: ok = False
    else:
        good = all(b == 0xCC for b in cur)
        match = "  all-CC" if good else f"  NOT-CC {cur.hex(' ')}"
        if not good: ok = False
    print(f"0x{rva:07X} raw=0x{r:07X} {stat}: {cur.hex(' '):<24s} -> {new[:40]}{match}   | {desc}")

print(f"\n校验: {'全部通过' if ok else '有失败'}  ({len(PATCHES)} 个补丁点)")

if APPLY:
    if not ok: sys.exit(1)
    for rva, exp, new, desc in PATCHES:
        r = raw_of(SECS, rva)
        nb = bytes.fromhex(new)
        d[r:r+len(nb)] = nb
    out = paths.PATCH
    os.makedirs(out, exist_ok=True)
    p = paths.PATCHED
    open(p, "wb").write(bytes(d))
    print(f"\nwritten {p}\n  {os.path.getsize(p):,}B")
else:
    print("\n(dry-run — 加 --apply 写入 patch/)")
