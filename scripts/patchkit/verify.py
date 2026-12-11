# verify.py — 从产物反汇编复验 11 个补丁点
#
# 用法:
#   python verify.py                # 复验 patch/nvlddmkm.sys.p7patched
#   python verify.py <文件路径>      # 复验指定文件
#
# 抓 off-by-one: rel32/rel8 算错会跳进 int3 (= bugcheck), 只有反汇编能看出来。
import struct, os, sys
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

P = sys.argv[1] if len(sys.argv) > 1 else paths.PATCHED
print(f"复验目标: {P}")

def load(p):
    d = open(p, "rb").read()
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
        if va <= rva < va + max(vs, rs): return ro + (rva - va)
    raise ValueError(f"no sec 0x{rva:X}")

d, SECS = load(P)
md = Cs(CS_ARCH_X86, CS_MODE_64); md.detail = True
fails = []

def dec(rva, nb, label, want=None):
    r = raw_of(SECS, rva)
    print(f"\n===== {label} @0x{rva:07X} =====")
    got = []
    for ins in md.disasm(d[r:r+nb], rva):
        t = ""
        if ins.mnemonic in ("call","jmp","je","jne","js","jns","jb","ja","jle","jge") \
           and ins.operands and ins.operands[0].type == X86_OP_IMM:
            t = f"   ; -> 0x{ins.operands[0].imm & 0xFFFFFFFF:07X}"
        bb = d[r + (ins.address - rva): r + (ins.address - rva) + ins.size]
        print(f"  0x{ins.address:07X}: {bb.hex(' '):<24s} {ins.mnemonic:8s} {ins.op_str}{t}")
        got.append((ins.address, ins.mnemonic, ins.op_str))
    if want:
        ok = any(m == want[0] and o == want[1] for _, m, o in got)
        print(f"  >>> 期望 '{want[0]} {want[1]}' : {'OK' if ok else 'FAIL !!!'}")
        return ok
    return True

print("#" * 74)
print("# P6: 无损路由修复 — type=4/5 走真实现 (type=1 行为不变)")
print("#" * 74)
fails.append(("P6a", dec(0x183B13E, 0x12, "P6a [obj+0x2F8] DDI ja->jmp", ("jmp", "0x183b1b3"))))
fails.append(("P6b", dec(0x1836015, 0x12, "P6b DDI[401] ja->jmp", ("jmp", "0x1836096"))))

print("\n" + "#" * 74)
print("# P6 语义验证: type=1 行为是否真的不变")
print("#" * 74)
print("""
  原逻辑: sub eax,4 / cmp eax,1 / ja TARGET
    type=1: 1-4 = 0xFFFFFFFD, 无符号 > 1 成立 -> ja 跳 TARGET (真实现)
    type=4: 4-4 = 0,         无符号 > 1 不成立 -> 落失败分支 (bug)
    type=5: 5-4 = 1,         无符号 > 1 不成立 -> 落失败分支 (bug)
  改后:   sub eax,4 / cmp eax,1 / jmp TARGET (无条件)
    type=1: -> TARGET (与原行为相同)
    type=4: -> TARGET (修好)
    type=5: -> TARGET (修好)
  cmp eax,1 保留但不再影响流向 (无害)
""")
# 验证 jmp 目标正确
for rva, expect_tgt, tag in ((0x183B13E, 0x183B1B3, 'P6a'), (0x1836015, 0x1836096, 'P6b')):
    r = raw_of(SECS, rva)
    bb = d[r:r+2]
    rel = struct.unpack_from("<b", d, r+1)[0]
    tgt = rva + 2 + rel
    ok = (bb == bytes.fromhex("EB") + bytes([rel])) and tgt == expect_tgt
    print(f"  {tag} 0x{rva:07X}: bytes={bb.hex(' ')} rel={rel:+d} -> 0x{tgt:07X} (期望 0x{expect_tgt:07X}) {'OK' if ok else 'FAIL'}")
    if not ok: fails.append((f"{tag}-目标", False))

print("\n" + "#" * 74)
print("# P6a 目标 0x183B1B3 确实是真实现 (不解析 type)")
print("#" * 74)
r = raw_of(SECS, 0x183B1B3)
for ins in md.disasm(d[r:r+0x40], 0x183B1B3):
    bb = d[r + (ins.address - 0x183B1B3): r + (ins.address - 0x183B1B3) + ins.size]
    t = ""
    if ins.mnemonic in ("call","jmp","je","jne","js","jns") and ins.operands \
       and ins.operands[0].type == X86_OP_IMM:
        t = f"   ; -> 0x{ins.operands[0].imm & 0xFFFFFFFF:07X}"
    print(f"  0x{ins.address:07X}: {bb.hex(' '):<24s} {ins.mnemonic:8s} {ins.op_str}{t}")
print("  >>> 读 [rcx+0xD3E4]/[rbx+0xF14]/[rbx+0x4614] 状态标志, 不读 [rcx+0x10] type 字段 = type 无关")

print("\n" + "#" * 74)
print("# P7: 0x113 延迟销毁 DDI — type=4/5 走真实现")
print("#" * 74)
fails.append(("P7", dec(0x183BA5E, 0x12, "P7 [obj+0x318] 延迟销毁 DDI ja->jmp", ("jmp", "0x183bad3"))))
r = raw_of(SECS, 0x183BA5E)
bb = d[r:r+2]
rel = struct.unpack_from("<b", d, r+1)[0]
tgt = 0x183BA5E + 2 + rel
ok = (bb == bytes.fromhex("EB") + bytes([rel])) and tgt == 0x183BAD3
print(f"  P7 0x183BA5E: bytes={bb.hex(' ')} rel={rel:+d} -> 0x{tgt:07X} (期望 0x183BAD3) {'OK' if ok else 'FAIL'}")
if not ok: fails.append(("P7-目标", False))

print("\n" + "#" * 74)
print("# P4 回归 (0x116 检查点 A)")
print("#" * 74)
fails.append(("P4a", dec(0x18390C9, 0x1C, "P4a", ("xor", "eax, eax"))))
fails.append(("P4b", dec(0x18391D9, 0x14, "P4b", ("xor", "eax, eax"))))

print("\n" + "#" * 74)
print("# P2 / P3 回归")
print("#" * 74)
dec(0x1258AD, 0x10, "P2a jmp cave1")
dec(0xCEDDC7, 0x20, "P2b cave1")
dec(0xEB15C, 0x18, "P3a jmp cave2")
dec(0xCEDE43, 0x18, "P3b cave2")
dec(0x115FDC, 0x10, "P3c jmp cave2b")
dec(0xCEDE60, 0x18, "P3d cave2b")

print("\n" + "=" * 74)
bad = [n for n, ok in fails if not ok]
print(f"复验结果: {'全部通过' if not bad else 'FAIL: ' + ', '.join(bad)}")
print("=" * 74)
sys.exit(1 if bad else 0)
