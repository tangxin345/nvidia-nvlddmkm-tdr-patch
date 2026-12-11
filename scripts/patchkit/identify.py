# identify.py — 驱动身份判定
#
# 判定三层 (从粗到细):
#   1. 版本资源 (PE 元数据, 任何机器可读): FileVersion / ProductName
#   2. 补丁点字节特征: 读关键 RVA 的字节, 判断原版/补丁版/第三方改过
#   3. 文件大小 (辅助): 原版 113,971,432 / 补丁版 113,952,656
#
# 补丁点字节特征不受签名影响 — 打补丁后内嵌签名被替换, 但这些字节不变。
#
# 用法:
#   python identify.py                 # 自动定位系统里的 nvlddmkm.sys
#   python identify.py <文件路径> [...]  # 判定指定文件
import struct, sys, os, glob

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

MARKERS = [
    (0x183B13E, '7773', 'eb73', 'P6a  0x116 检查点 B'),
    (0x1836015, '777f', 'eb7f', 'P6b  0x119'),
    (0x183BA5E, '7773', 'eb73', 'P7   0x113'),
    (0x18390C9, '8bc6', '33c0', 'P4a  0x116 检查点 A'),
    (0x18391D9, '8bc3', '33c0', 'P4b  0x116 检查点 A'),
]

SIZE_ORIG    = 113971432
SIZE_PATCHED = 113952656


def load(p):
    d = open(p, 'rb').read()
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    nsec = struct.unpack_from('<H', d, pe+6)[0]
    ss = struct.unpack_from('<H', d, pe+20)[0]
    opt = pe + 24
    S = []
    for i in range(nsec):
        o = opt + ss + 40*i
        nm = d[o:o+8].rstrip(b'\0').decode(errors='replace')
        vs, va, rs, ro = struct.unpack_from('<IIII', d, o+8)
        S.append((nm, va, vs, ro, rs))
    return d, S


def raw(S, rva):
    for nm, va, vs, ro, rs in S:
        if va <= rva < va + max(vs, rs):
            return ro + (rva - va)
    return None


def verdict(path):
    """静默判定, 不打印。返回 'original' / 'full_patch' / 'partial' / 'mismatch' / 'unreadable'"""
    try:
        d, S = load(path)
    except OSError:
        return 'unreadable'
    orig = patched = unknown = 0
    for rva, o, n, _name in MARKERS:
        r = raw(S, rva)
        if r is None:
            unknown += 1
            continue
        b = d[r:r+2].hex()
        if b == o:
            orig += 1
        elif b == n:
            patched += 1
        else:
            unknown += 1
    if unknown:
        return 'mismatch'
    if orig == len(MARKERS):
        return 'original'
    if patched == len(MARKERS):
        return 'full_patch'
    return 'partial'


def identify(path):
    d, S = load(path)
    print(f'=== {path} ===')
    print(f'  文件大小: {len(d):,} B', end='')
    if len(d) == SIZE_ORIG:
        print('  (原版大小)')
    elif len(d) == SIZE_PATCHED:
        print('  (补丁版大小, 内嵌签名已被替换)')
    else:
        print(f'  [!] 非预期大小 (原版 {SIZE_ORIG:,} / 补丁 {SIZE_PATCHED:,})')

    print('\n  补丁点字节特征:')
    orig = patched = unknown = 0
    for rva, o, n, name in MARKERS:
        r = raw(S, rva)
        if r is None:
            print(f'    {name:24s} RVA 0x{rva:07X}  [X] 映射不上 (不是这版驱动)')
            unknown += 1
            continue
        b = d[r:r+2].hex()
        if b == o:
            tag = '原版'; orig += 1
        elif b == n:
            tag = '已打补丁'; patched += 1
        else:
            tag = f'[!] 未知字节 {b}'; unknown += 1
        print(f'    {name:24s} RVA 0x{rva:07X} = {b}  {tag}')

    print(f'\n  统计: 原版 {orig} / 已打 {patched} / 未知 {unknown}')
    total = len(MARKERS)
    if unknown > 0:
        v, msg = 'mismatch', '驱动版本不对 (RVA 映射不上) 或被第三方改过 — 补丁不适用'
    elif orig == total:
        v, msg = 'original', '原版 (未打补丁) — 可以安装'
    elif patched == total:
        v, msg = 'full_patch', '完整补丁版 (P4+P6a+P6b+P7) — 无需重装'
    else:
        v, msg = 'partial', f'部分补丁 ({patched}/{total}) — 需要从原版重新生成'
    print(f'  >>> 判定: {msg}')
    return v, msg


def find_system_driver():
    root = r'C:\Windows\System32\DriverStore\FileRepository'
    for d in sorted(glob.glob(os.path.join(root, 'nv_dispi.inf_amd64_*'))):
        f = os.path.join(d, 'nvlddmkm.sys')
        if os.path.isdir(d) and os.path.exists(f):
            return f
    return None


def find_original_source():
    """自动找一个未打补丁的原版驱动作补丁源。

    扫描 DriverStore 里的 nvlddmkm.sys 及其历史备份, 再扫项目 backup/。
    DriverStore 目录名因机器而异, 所以用通配符。

    返回 (path, tried): 找到则 path 是原版路径; 找不到 path=None。
    tried 是 [(路径, 判定), ...] 供报错时打印。
    """
    tried = []
    cands = []
    for d in sorted(glob.glob(os.path.join(paths.DRIVER_ROOT, paths.DRIVER_GLOB))):
        if not os.path.isdir(d):
            continue
        for suffix in ('.orig', '.bak-p4', '', '.bak', '.bak-p6', '.broken'):
            cands.append(os.path.join(d, 'nvlddmkm.sys' + suffix))
    cands.append(paths.ORIGINAL)

    for c in cands:
        if not os.path.exists(c):
            continue
        v = verdict(c)
        tried.append((c, v))
        if v == 'original':
            return c, tried
    return None, tried


if __name__ == '__main__':
    targets = sys.argv[1:]
    if not targets:
        p = find_system_driver()
        if p is None:
            print('找不到 nv_dispi.inf_amd64_* 目录')
            sys.exit(1)
        targets = [p]

    results = []
    for p in targets:
        if not os.path.exists(p):
            print(f'  {p}: 不存在\n')
            continue
        v, msg = identify(p)
        results.append((p, v))
        print()

    if len(results) == 1:
        v = results[0][1]
        print('=== 建议 ===')
        if v == 'original':
            print('  驱动是原版 → 继续安装 (python install.ps1 或手动跑 build.py)')
        elif v == 'full_patch':
            print('  驱动已是完整补丁版 → 无需重装')
        elif v == 'partial':
            print('  驱动是部分补丁 → 需要从原版重新生成')
            print('  build.py 会自动找原版源')
        else:
            print('  驱动版本不对 → 本补丁不适用, 不要装')
