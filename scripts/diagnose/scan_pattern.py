# scan_pattern.py — 全镜像扫同款 bug (sub eax,4 / cmp eax,1 / ja) 找所有受影响 DDI
#
# 换驱动版本时用: 新版本的 RVA 全变, 用本脚本重新定位同款 bug 模式。
import os, struct, sys
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_IMM

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_here))
sys.path.insert(0, os.path.join(os.path.dirname(_here), 'patchkit'))
import paths
from identify import find_system_driver

NV = sys.argv[1] if len(sys.argv) > 1 else find_system_driver()
if NV is None:
    print('!!! 找不到 nv_dispi.inf_amd64_* 目录, 先装 NVIDIA 驱动')
    print('    或显式指定: python scan_pattern.py <nvlddmkm.sys 完整路径>')
    sys.exit(1)
print('扫描目标:', NV)
d = open(NV, 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]
nsec = struct.unpack_from('<H', d, pe+6)[0]
sec_sz = struct.unpack_from('<H', d, pe+20)[0]
opt = pe + 24
S = []
for i in range(nsec):
    o = opt + sec_sz + 40*i
    nm = d[o:o+8].rstrip(b'\0').decode(errors='replace')
    vs, va, rs, ro = struct.unpack_from('<IIII', d, o+8)
    S.append((nm, va, vs, ro, rs))
def raw(rva):
    for nm, va, vs, ro, rs in S:
        if va <= rva < va + max(vs, rs):
            return ro + (rva - va), nm
    return None, None

md = Cs(CS_ARCH_X86, CS_MODE_64); md.detail = True

# 字节模式: 83 E8 04 (sub eax,4) ... 83 F8 01 (cmp eax,1) ... 77 xx (ja rel8)
PAT = bytes.fromhex('83E804')
print('=== 全镜像扫 sub eax,4 ===')
hits = []
for nm, va, vs, ro, rs in S:
    if rs == 0 or nm == '.pdata': continue
    i = ro
    while True:
        j = d.find(PAT, i)
        if j < 0 or j >= ro + rs: break
        rva = va + (j - ro)
        # 后续 16 字节内找 cmp eax,1 (83 F8 01) 和 ja (77 xx)
        win = d[j:j+16]
        if bytes.fromhex('83F801') in win:
            k = win.find(bytes.fromhex('83F801'))
            after = win[k+3:k+5]
            if len(after) == 2 and after[0] == 0x77:
                ja_rva = rva + k + 3
                rel = struct.unpack_from('<b', after[1:2])[0]
                tgt = ja_rva + 2 + rel
                hits.append((rva, ja_rva, rel, tgt, nm))
        i = j + 1

print(f'  命中 {len(hits)} 处 sub eax,4 + cmp eax,1 + ja')
print()
for rva, ja_rva, rel, tgt, nm in hits:
    print(f'  sub@0x{rva:07X}  ja@0x{ja_rva:07X} (77 {rel&0xFF:02X}, rel={rel:+d}) -> 0x{tgt:07X}  [{nm}]')

# 已知的三个
KNOWN = {
    0x183B13E: 'P6a [obj+0x2F8] 0x116 第二道门 (已修)',
    0x1836015: 'P6b DDI[401] 0x119 (已修)',
    0x183BA5E: '★ [obj+0x318] 0x113 延迟销毁 (待修)',
}
print('\n=== 对照已知 ===')
for ja_rva in (0x183B13E, 0x1836015, 0x183BA5E):
    tag = KNOWN.get(ja_rva, '???')
    hit = [h for h in hits if h[1] == ja_rva]
    print(f'  0x{ja_rva:07X}: {tag}  {"✓ 扫到了" if hit else "✗ 没扫到"}')

print('\n=== 待修清单 ===')
todo = [h for h in hits if h[1] not in (0x183B13E, 0x1836015)]
for rva, ja_rva, rel, tgt, nm in todo:
    tag = KNOWN.get(ja_rva, '')
    print(f'  ja@0x{ja_rva:07X} -> 0x{tgt:07X}  [{nm}]  {tag}')
print(f'\n  共 {len(todo)} 处待修')
