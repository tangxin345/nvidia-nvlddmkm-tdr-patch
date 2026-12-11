# pfro.py — 诊断 nvlddmkm.sys PFRO 失败原因 (只读 + 可逆探针)
import ctypes, os, sys
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'patchkit'))
import paths
from identify import find_system_driver, verdict

_drv = find_system_driver()
if _drv is None:
    print('!!! 找不到 nv_dispi.inf_amd64_* 目录, 先装 NVIDIA 驱动'); sys.exit(1)
D = os.path.dirname(_drv)
P = _drv
BAK = P + '.bak'
SRC = paths.STAGE

LABEL = {'original': '原版', 'full_patch': '完整补丁版', 'partial': '部分补丁',
         'mismatch': '版本不对', 'unreadable': '读不了'}


def label(p):
    return LABEL.get(verdict(p), '?')

class FBIH(ctypes.Structure):
    _fields_ = [('dwFileAttributes', wintypes.DWORD), ('ftCreationTime', ctypes.c_longlong),
                ('ftLastAccessTime', ctypes.c_longlong), ('ftLastWriteTime', ctypes.c_longlong),
                ('nNumberOfLinks', wintypes.DWORD), ('dwFileIndexHigh', wintypes.DWORD),
                ('dwFileIndexLow', wintypes.DWORD), ('dwVolumeSerialNumber', wintypes.DWORD),
                ('nFileSizeHigh', wintypes.DWORD), ('nFileSizeLow', wintypes.DWORD)]

def fileinfo(p):
    h = ctypes.windll.kernel32.CreateFileW(p, 0, 0x3, None, 3, 0x20000000, None)
    if h == -1:
        return None
    b = FBIH()
    ctypes.windll.kernel32.GetFileInformationByHandle(h, ctypes.byref(b))
    ctypes.windll.kernel32.CloseHandle(h)
    return ((b.dwFileIndexHigh << 32) | b.dwFileIndexLow, b.nNumberOfLinks)

def label_short(p):
    return label(p)

print('=== 1. 文件状态 ===')
for f, tag in ((P, 'live'), (BAK, '.bak'), (SRC, 'Temp P6')):
    if os.path.exists(f):
        fi = fileinfo(f)
        print(f'  {tag:10s} {os.path.getsize(f):>12,}  {label(f)}  '
              f'fileIndex=0x{fi[0]:016X} nLinks={fi[1]}' if fi else f'  {tag}: 打不开')
    else:
        print(f'  {tag:10s} MISSING')

print('\n=== 2. 硬链接判定 ===')
fi_live = fileinfo(P)
fi_bak = fileinfo(BAK) if os.path.exists(BAK) else None
if fi_live and fi_bak:
    print(f'  live fileIndex = 0x{fi_live[0]:016X}')
    print(f'  .bak fileIndex = 0x{fi_bak[0]:016X}')
    print(f'  是同一个文件? {fi_live[0] == fi_bak[0]}')
print(f'  live nLinks = {fi_live[1] if fi_live else "?"}  (1=普通文件, >1=硬链接)')

print('\n=== 3. 探针: 被锁文件能否改名 (改名->改回, 可逆) ===')
PROBE = P + '.probe'
if os.path.exists(PROBE):
    os.remove(PROBE)
r1 = ctypes.windll.kernel32.MoveFileExW(P, PROBE, 0)
e1 = ctypes.GetLastError()
print(f'  rename -> .probe : {"OK" if r1 else f"FAIL err={e1}"}')
if r1:
    r2 = ctypes.windll.kernel32.MoveFileExW(PROBE, P, 0)
    e2 = ctypes.GetLastError()
    print(f'  rename <- .probe : {"OK" if r2 else f"FAIL err={e2}"}')
    if not r2:
        print('  !!! 改回失败, 需手动恢复 .probe -> nvlddmkm.sys')
        raise SystemExit(2)
    print('  >>> 结论: 可改名, 在线替换可行 (PFRO 失败另有原因)')
else:
    print(f'  >>> 结论: 改名也被拒 (err={e1}), 文件被独占锁')

print('\n=== 4. 文件属性/ACL ===')
r = ctypes.windll.kernel32.GetFileAttributesW(P)
print(f'  GetFileAttributes = 0x{r:X}')
import subprocess
# icacls 输出是 GBK (中文系统), 用 text=True 默认 UTF-8 会 UnicodeDecodeError 崩掉
out = subprocess.run(['icacls', P], capture_output=True)
print('  icacls:')
txt = out.stdout.decode('gbk', errors='replace')
for line in txt.splitlines()[:6]:
    print('    ' + line)

print('\n=== 5. 最终状态 ===')
print(f'  nvlddmkm.sys   : {"EXISTS" if os.path.exists(P) else "MISSING"} {label(P) if os.path.exists(P) else ""}')
print(f'  .probe 残留    : {"YES !!!" if os.path.exists(PROBE) else "no"}')
