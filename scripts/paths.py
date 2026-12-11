# paths.py — 仓库路径解析 (所有脚本共用)
#
# 目录约定:
#   <repo>/
#   ├── install.ps1            一键入口
#   ├── scripts/
#   │   ├── paths.py           本文件
#   │   ├── patchkit/          补丁核心链 (identify / build / verify / deploy)
#   │   ├── diagnose/          排障工具
#   │   └── signing/           证书与重启取证
#   ├── patch/                 运行时生成 (gitignored)
#   └── backup/                运行时生成 (gitignored)
import os

# scripts/paths.py -> scripts/ -> <repo>
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT    = os.path.dirname(SCRIPTS)
PATCH   = os.path.join(ROOT, 'patch')
BACKUP  = os.path.join(ROOT, 'backup')
TMP     = os.path.join(ROOT, 'tmp')

PATCHED_NAME = 'nvlddmkm.sys.p7patched'
PATCHED      = os.path.join(PATCH, PATCHED_NAME)
ORIGINAL     = os.path.join(BACKUP, 'nvlddmkm.sys.orig')

# 部署暂存目录 (PFRO 要求目标在系统盘)
STAGE_DIR  = r'C:\Windows\Temp'
STAGE      = os.path.join(STAGE_DIR, PATCHED_NAME)

# 驱动在 DriverStore 里的通配模式 (目录名因机器而异)
DRIVER_GLOB = 'nv_dispi.inf_amd64_*'
DRIVER_ROOT = r'C:\Windows\System32\DriverStore\FileRepository'
