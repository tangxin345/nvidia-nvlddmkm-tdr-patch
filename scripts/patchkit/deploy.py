# deploy.py — 部署补丁版, 腾 .bak 名字 + 埋 PFRO
#
# 用法:
#   python deploy.py                    # 自动定位 DriverStore 目录
#   python deploy.py --drvdir=<目录>    # 手动指定 (目录名因机器而异)
#
# 前置: build.py --apply 已生成 patch/, 且已拷到 C:\Windows\Temp\
import ctypes, glob, os, shutil, sys, winreg

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from identify import find_original_source, find_system_driver, verdict

KEY = r'SYSTEM\CurrentControlSet\Control\Session Manager'
TP  = r'\??' + paths.STAGE_DIR
SRC = paths.STAGE

LABEL = {'original': '原版', 'full_patch': '完整补丁版', 'partial': '部分补丁',
         'mismatch': '版本不对', 'unreadable': '读不了'}


def label(p):
    return LABEL.get(verdict(p), verdict(p))


def find_drvdir():
    for a in sys.argv[1:]:
        if a.startswith('--drvdir='):
            return a[9:].rstrip('\\')
    p = find_system_driver()
    return os.path.dirname(p) if p else None


D = find_drvdir()
if D is None:
    print('!!! 找不到 nv_dispi.inf_amd64_* 目录, 用 --drvdir=<完整路径> 手动指定')
    sys.exit(1)
print(f'驱动目录: {D}')

P   = os.path.join(D, 'nvlddmkm.sys')
BAK = P + '.bak'
BAK_P6 = P + '.bak-p6'
NVD = r'\??' + D

print('=== 0. 前置安全检查 ===')

# Temp 暂存必须是完整补丁版
if not os.path.exists(SRC):
    print(f'!!! Temp 暂存不存在: {SRC}')
    print('    先跑: Copy-Item patch\\nvlddmkm.sys.p7patched C:\\Windows\\Temp\\ -Force')
    sys.exit(1)
if verdict(SRC) != 'full_patch':
    print(f'!!! Temp 暂存不是完整补丁版 (判定: {label(SRC)}), 中止'); sys.exit(1)
print(f'  Temp 暂存完好 (判定: {label(SRC)})')

# 找原版源: 优先 DriverStore 里的历史备份, 其次项目 backup/
orig_src, _tried = find_original_source()
if orig_src is None:
    print('!!! 找不到未打补丁的原版驱动, 无法建立回滚备份\n')
    print('扫过的候选:')
    for p_, v in _tried:
        print(f'    {v:12s} {p_}')
    print('\n解决: 装 NVIDIA 32.0.16.1742 原版驱动后重跑')
    sys.exit(1)
print(f'  找到原版源: {orig_src}')

# 项目 backup/ 建一份 (回滚命根子, 仓库发布版不带二进制)
os.makedirs(paths.BACKUP, exist_ok=True)
proj = paths.ORIGINAL
if os.path.exists(proj) and verdict(proj) == 'original':
    print(f'  项目 backup 原版已在 (判定: {label(proj)})')
else:
    shutil.copy2(orig_src, proj)
    if verdict(proj) != 'original':
        print(f'!!! 拷到项目 backup 后判定失败 ({label(proj)}), 中止'); sys.exit(1)
    print(f'  项目 backup 原版已建: {proj}')

# DriverStore 里也留一份 .orig (PE 恢复时不用找仓库)
drv_orig = P + '.orig'
if os.path.exists(drv_orig) and verdict(drv_orig) == 'original':
    print(f'  DriverStore .orig 已在 (判定: {label(drv_orig)})')
else:
    shutil.copy2(orig_src, drv_orig)
    print(f'  DriverStore .orig 已建: {drv_orig}')

# live 驱动当前状态
if verdict(P) == 'mismatch':
    print(f'!!! live 驱动版本不对 (判定: {label(P)}), 补丁不适用, 中止'); sys.exit(1)
print(f'  live 驱动当前: {label(P)}')

print('\n=== 1. 腾 .bak 名字 (PFRO 不带 REPLACE_EXISTING, 目标已存在会静默失败) ===')
if os.path.exists(BAK):
    print(f'  当前 .bak = {label(BAK)}')
    # 找一个没被占用的名字
    for suffix in ('.bak-p6', '.bak-p5', '.bak-p4', '.bak-old', '.bak-old2', '.bak-old3'):
        cand = P + suffix
        if not os.path.exists(cand):
            r = ctypes.windll.kernel32.MoveFileExW(BAK, cand, 1)
            if not r:
                print(f'!!! 改名失败 err={ctypes.GetLastError()}'); sys.exit(1)
            print(f'  .bak -> {os.path.basename(cand)} OK')
            break
    else:
        print('!!! .bak-p6/p5/p4/old/old2/old3 全被占用, 手动清理后重跑'); sys.exit(1)
print(f'  .bak 现在存在? {os.path.exists(BAK)}  (应为 False)')

print('\n=== 2. 埋 PFRO ===')
mine = [
    NVD + r'\nvlddmkm.sys',
    NVD + r'\nvlddmkm.sys.bak',
    TP  + r'\nvlddmkm.sys.p7patched',
    NVD + r'\nvlddmkm.sys',
]
k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ)
try:
    v, _ = winreg.QueryValueEx(k, 'PendingFileRenameOperations')
    existing = list(v)
except FileNotFoundError:
    existing = []
print(f'  现有 {len(existing)} 条')
drv = [x for x in existing if ('nvlddmkm' in x.lower()) or ('dxgkrnl' in x.lower())]
if drv:
    print('!! PFRO 已有驱动条目, abort:')
    for x in drv: print('   ', x)
    k.Close(); sys.exit(1)

new = existing + mine
winreg.SetValueEx(k, 'PendingFileRenameOperations', 0, winreg.REG_MULTI_SZ, new)
k.Close()

k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ)
v, _ = winreg.QueryValueEx(k, 'PendingFileRenameOperations')
k.Close()
print(f'  回读 {len(v)} 条 (期望 {len(new)})')
for i, x in enumerate(v):
    print(f'    [{i}] {x}')
if len(v) != len(new) or len(v) % 2 != 0:
    print('!!! 条目异常'); sys.exit(1)

print('\n=== 3. 完成 ===')
print(f'  live nvlddmkm.sys   = {label(P)}  (重启后换完整补丁版)')
print(f'  DriverStore .orig   = {label(drv_orig)}  (回滚用)')
print(f'  项目 backup 原版    = {label(proj)}  (回滚用)')
print(f'  Temp 暂存           = {label(SRC)}')
print('  === 重启生效 ===')
