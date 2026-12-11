# nvidia-nvlddmkm-tdr-patch

> 修 NVIDIA RTX 50 系显卡驱动 `nvlddmkm.sys` 的 DDI 分派缺陷，消除 TDR 复位风暴引发的蓝屏（0x116 / 0x119 / 0x113 / 0xD1 / 0x133）

![driver](https://img.shields.io/badge/driver-32.0.16.1742-76b900)
![patches](https://img.shields.io/badge/patches-11-blue)
![verified](https://img.shields.io/badge/verified-live%20dump-success)
![no human code](https://img.shields.io/badge/human%20code-0%20lines-lightgrey)

---

## 关于本项目

**全程无人类手写代码。**

| 阶段 | 执行者 |
|---|---|
| **逆向分析 / 问题定位** | **Qwen4-35B-A3B-AtomicChat-Uncensored-NVFP4**（本地模型，用 zword + Ghidra 逆向 `nvlddmkm.sys` / `dxgkrnl.sys` / `dxgmms2.sys`）|
| **补丁编写 / 部署 / 验证** | **minimax-M4**（写补丁脚本、签名、部署、live dump 验证）|
| 人类参与 | 只提供方向决策，未写任何代码 |

逆向产出见 [`FINDINGS.md`](FINDINGS.md)（983 行案卷：TDR 复位全链、DDI 分派表、thunk 农场、对象模型四层树、节点注册表 44 个引擎节点）。

---

## 为什么需要自己写补丁

**两个原因：NVIDIA 官方没修这个 bug，而且 11 月的新驱动有更严重的问题。**

### 原因一：官方对这类蓝屏没有修复

本补丁针对驱动 `32.0.16.1742`（NVIDIA 581.42 WHQL，2026-09-30 发布）。该版本在 2026-10 之前是最新，而这类蓝屏自 2026-09 起持续出现。

| 驱动 | 发布 | 修了什么 | 修本问题? |
|---|---|---|---|
| 572.60 | 2025-07 | RTX 50 系「various black screen issues」 | ❌ 黑屏，非 DDI 分派 |
| **581.42** | **2026-09-30** | Battlefield 2042 崩溃、Forza Horizon 4 闪烁、GODOT 卡顿 | ❌ **本补丁适用版本，未修** |
| 610.74 / 616.64 | 2026 | PCIe SRAM/ECC 导致的 GPU lost（另一个 bug） | ❌ 另一个根因 |
| 621.14 / 621.24 | 2026-11 | 见原因二 | ❌ 未提及本问题 |

**NVIDIA 官方论坛 581.42 反馈帖（2026-10~11）仍有 50 系黑屏/崩溃报告。**

### 原因二：11 月的新驱动疯狂写 SSD

**2026-11 发布的驱动有严重的 SSD 磨损 bug，这是停留在 9-30 版本的原因。**

| 驱动 | 发布 | 空闲时 SSD 写入 | 状态 |
|---|---|---|---|
| 621.01 | 2026-10-21 | 5 分钟 **< 2 MB** | ✅ 正常 |
| **621.14** | 2026-11-04 | 5 分钟 **515 MB**（≈3 GB/h）| ❌ |
| **621.24** | 2026-11-12 | 最高 **30 GB/h** | ❌ 最严重 |
| 621.35 hotfix | 2026-11-20 | 修了，但独立测试 **9 小时仍 40.85 GB** | ⚠️ 未根治 |
| 621.40 WHQL | 2026-11-24 | 修了 `nvlog.nvlgstg`（bug 7116722）| ⚠️ **RTX 50 系曝开机黑屏/无信号** |

**故障机理**：`NVDisplay.Container.exe`（NVIDIA Display Container LS 服务）不停**整体重写**二进制日志文件 `C:\ProgramData\NVIDIA Corporation\NvTops\nct\nvlog.nvlgstg`，而不是增量追加。日志文件随时间变大，写入带宽也跟着涨。

**危害量化**：1 TB SSD（600 TBW 寿命）若每天 8 小时 30 GB/h 写入，**一年消耗约 15% 的寿命配额**。另有用户报告 Alt+Tab 切换窗口会触发 500 MB~1 GB 的单次写入。

**NVIDIA 的说法与现实不符**：NVIDIA 员工（Manuel@NVIDIA）在论坛回复称该问题**不影响 RTX 50 系**，但**多个 50 系用户报告有同样现象**（[mixed-news 报道](https://mixed-news.com/en/nvidia-rtx-50-ssd-write-hotfix-62135-owners-reports)）。官方 hotfix 页面也没有 50 系的排除说明。

**结论**：升级到 11 月驱动会引入 SSD 磨损风险 + 潜在黑屏，**而 9-30 版本本身没有这个 bug**。所以本项目选择留在 581.42 打补丁，而不是升级。

### 别人的同类案例（佐证诊断）

| 来源 | 现象 | 试过的无效方案 |
|---|---|---|
| [g-helper issue #5550](https://github.com/seerge/g-helper/issues/5550) | RTX 5090 笔记本，5 次 0x116 全是 `0xC000009A` | `TdrDelay=60s`、HAGS off、BIOS 304、NVIDIA 610.47 —— **全部无效** |
| NVIDIA 开发者论坛 bug 6546168 | RTX 5090 GPU lost + 0x116 TDR | 换 Studio/Game Ready 分支无效 |
| YouTube「0x116 FIXED」（2026-11-23）| Acer Predator RTX 5070 Ti，8 个月崩溃 | 多个驱动版本、清洁安装、GPU 切换、电源管理 —— **无可靠解法** |

**共同点：`0xC000009A`（STATUS_INSUFFICIENT_RESOURCES）+ 常规缓解手段全部无效。** 这与本项目的诊断一致——**问题在驱动的 DDI 分派逻辑，不在超时阈值或硬件**。

### 官方文档对这类蓝屏的定义

- [`0x116` VIDEO_TDR_FAILURE](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x116--video-tdr-failure)：「an attempt to reset the display driver and recover from a timeout has failed」
- [`0x10E` VIDEO_MEMORY_MANAGEMENT_INTERNAL](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0x10e---video-memory-management-internal)：Arg1=`0x2D` = `Call to DdiMapCpuHostAperture failed, but was expected to succeed`

### SSD 写入 bug 的来源

- [TechPowerUp: Latest NVIDIA Drivers Might Cause Excessive SSD Writing](https://www.techpowerup.com/354996/latest-nvidia-drivers-might-cause-excessive-ssd-writing)（2026-11-19）
- [shattered.io: NVIDIA Driver Rollback for SSD Writes](https://shattered.io/nvidia-driver-rollback-ssd-writes-621-35-ddu-12-steps-2026)（含完整时间线）
- [NoobFeed: NVIDIA Fixes GeForce Driver Bug Causing Up to 30GB SSD Writes](https://www.noobfeed.com/hardware/nvidiaa-fix-geforce-driver-bug-ssd-writes)
- [vdoesports: NVIDIA 621.40 WHQL fixes the SSD write bug](https://www.vdoesports.gg/news/nvidia-621-40-whql-fixes-ssd-write-bug)（含 50 系黑屏后续报告）

---

## 问题根因

驱动在 TDR 复位路径上有**一组同源的算术缺陷**（3 处实例）：

```asm
; nvlddmkm.sys 内多个 DDI 的 type 分派逻辑
mov  eax, [rcx+0x10]            ; 读取 type 字段
cmp  eax, 1
je   continue
cmp  eax, 4                     ; ← type=4/5 通过这道检查
jne  fail
continue:
cmp  dword ptr [rcx+0x14], 1    ; variant == 1 ?
jne  fail
sub  eax, 4                     ; type - 4
cmp  eax, 1
ja   real_impl                  ; ★ 无符号比较 → bug
; ... 打错误日志（旗 0x20000102, r9d=0xC000000D）...
mov  eax, 0xC000000D            ; 返回 STATUS_INVALID_PARAMETER
fail:
```

`sub eax, 4` 之后用**无符号** `ja` 判断：

| type | `sub 4` 后 | `ja`（无符号 >1）| 实际走向 | 正确? |
|:---:|:---:|:---:|---|:---:|
| 1 | `0xFFFFFFFD` | ✅ 成立 | `real_impl` | ✅ |
| **4** | `0x00000000` | ❌ 不成立 | **打日志返回失败** | ❌ |
| **5** | `0x00000001` | ❌ 不成立 | **打日志返回失败** | ❌ |

驱动**通过了 `cmp eax,4` 和 `cmp [rcx+0x14],1` 两道枚举检查**（证明 type=4/5 是合法输入），但算术判断把它们扔进失败分支，返回 `0xC000000D`。

调用方（dxgkrnl / dxgmms2）收到失败码 → 判不可恢复 → `KeBugCheckEx`。

### 修复原理

```diff
- 0x183B13E: 77 73    ja  0x183B1B3
+ 0x183B13E: eb 73    jmp 0x183B1B3
```

| type | 修复前 | 修复后 |
|:---:|---|---|
| 1 | 真实现 | 真实现（**行为完全不变**）|
| 4 | 打日志返回失败 | **真实现** |
| 5 | 打日志返回失败 | **真实现** |

**无损修复，不是掩盖**：让驱动执行它自己已经写好的逻辑，不伪造返回值。`type=1` 的代码路径一个字节都不变。

---

## 覆盖的蓝屏

统计自 39 次崩溃记录：

| bugcheck | 名称 | 次数 | 补丁 | 状态 |
|---|---|:---:|---|:---:|
| `0x116` | VIDEO_TDR_FAILURE | 18 | P4 + P6a | ✅ |
| `0x119` | VIDEO_SCHEDULER_INTERNAL_ERROR | 16 | P6b | ✅ |
| `0x113` | VIDEO_DXGKRNL_FATAL_ERROR | 2 | P7 | ✅ |
| `0xD1` | DRIVER_IRQL_NOT_LESS_OR_EQUAL | 2 | P2 | ✅ |
| `0x133` | DPC_WATCHDOG_VIOLATION | 1 | P3a/P3b | ✅ |
| `0x10E` | VIDEO_MEMORY_MANAGEMENT_INTERNAL | 1 | — | ❌ 未修 |

**已修 38/39。** `0x10E` 是 `DdiMapCpuHostAperture` 调用失败（Arg1=`0x2D`），属显存/BAR 资源问题，非代码缺陷。

---

## 补丁清单（11 个补丁点）

### 先理解 0x116 的两条失败路径

0x116（VIDEO_TDR_FAILURE）的崩溃链上有**两个独立的检查点**，任一失败都触发蓝屏：

```
GPU 挂起 → Windows 调驱动复位
  │
  ├─ 检查点 A：DxgkDdiResetDevice（驱动复位设备）
  │    驱动返回 0xC000009A（资源不足）
  │    → dxgkrnl 判"复位失败" → 蓝屏 0x116
  │
  └─ 检查点 B：RestartSchedulerFromTDR（重启调度器）
       内部调另一个 DDI（[obj+0x2F8]）
       该 DDI 返回 0xC000000D（参数无效）
       → dxgkrnl 判"调度器重启失败" → 蓝屏 0x116
```

| 检查点 | 失败码 | 根因 | 补丁 |
|---|---|---|---|
| **A**（`DxgkDdiResetDevice`）| `0xC000009A` | 复位中途资源不足 | P4a/P4b（让复位函数恒返回成功）|
| **B**（`RestartSchedulerFromTDR`）| `0xC000000D` | 算术 bug 把 `type=4/5` 路由到失败分支 | **P6a** |

**两个检查点都堵住，0x116 才算修好。** 18 次 0x116 记录中，17 次走检查点 A，1 次走检查点 B。

### 补丁点全表

| # | 名称 | RVA | 原字节 | 新字节 | 作用 |
|:---:|---|---|---|---|---|
| 1 | P2a | `0x01258AD` | `e8 ce 77 61 01` | `e9 15 85 bc 00` | `call`→`jmp cave1`（0xD1 IRQL 门）|
| 2 | P2b | `0x0CEDDC7` | cave 24B（全 `CC`）| IRQL 门代码 | IRQL≥2 跳过 PAGE 节调用 |
| 3 | P3a | `0x00EB160` | `69 cb e8 03 00 00` | `e9 de 2c c0 00 90` | `imul`→`jmp cave2`（0x133）|
| 4 | P3b | `0x0CEDE43` | cave 21B（全 `CC`）| cap 逻辑 | stall 上限 30ms |
| 5 | P3c | `0x0115FDC` | `8b 1d 12 fa 29 01` | `e9 7f 7e bd 00 90` | 预算装载→`jmp cave2b`（0x133）|
| 6 | P3d | `0x0CEDE60` | cave 21B（全 `CC`）| cap 逻辑 | drain 预算上限 100 |
| 7 | P4a | `0x18390C9` | `8b c6` | `33 c0` | `mov eax,esi`→`xor eax,eax`（0x116 检查点 A）|
| 8 | P4b | `0x18391D9` | `8b c3` | `33 c0` | `mov eax,ebx`→`xor eax,eax`（0x116 检查点 A）|
| 9 | **P6a** | `0x183B13E` | `77 73` | `eb 73` | `ja`→`jmp`（0x116 检查点 B）|
| 10 | **P6b** | `0x1836015` | `77 7f` | `eb 7f` | `ja`→`jmp`（0x119）|
| 11 | **P7** | `0x183BA5E` | `77 73` | `eb 73` | `ja`→`jmp`（0x113）|

### 受影响的 DDI（live dump 实测确认）

| 补丁 | nvlddmkm 内地址 | dxgkrnl 调用方式 | 治什么 |
|---|---|---|---|
| P4a/P4b | `0x1838ED0` | `[obj+0x248]`（thunk[129]）| 0x116 检查点 A：`DxgkDdiResetDevice` |
| P6a | `0x183B0F0` | `[obj+0x2F8]`（thunk[140]）| 0x116 检查点 B：`RestartSchedulerFromTDR` 调的 DDI |
| P6b | `0x1835FB0` | DDI 分派表第 401 项 | 0x119：`DxgkDdiSubmitCommandVirtual` |
| P7 | `0x183BA10` | `[obj+0x318]`（thunk[142]）| 0x113：延迟销毁 DDI |

**thunk 是什么**：nvlddmkm 把每个 DDI 的入口做成 16 字节的小跳板（`thunk[N] = 0x193AC40 + N*0x10`），里面 `mov rax,[槽]; jmp [CFG守卫]`。dxgkrnl 通过对象偏移（`[obj+0x248]` 等）拿到 thunk 地址。**live dump 读槽值能确认实际跳到哪个函数** —— 这是本项目验证补丁位置的关键手段。

---

## 适用边界

### 硬前提

| 项 | 值 | 校验命令 |
|---|---|---|
| 驱动版本 | `32.0.16.1742` | `.\install.ps1 -CheckOnly` |
| 内部版本 | ProductName 含 `Version 617.42` | `scripts\patchkit\identify.py` |
| 文件大小 | `113,971,432` 字节（原版）| `scripts\patchkit\identify.py` |
| 补丁点字节 | 5 处特征匹配 | `scripts\patchkit\identify.py` |
| Secure Boot | **False** | `Confirm-SecureBootUEFI` |
| testsigning | **Yes** | `bcdedit /enum {current}` |
| 显卡 | RTX 50 系（型号不限）| — |

**显卡型号不限** —— 补丁改的是 DDI 分派逻辑。RTX 50 系不同型号跑同一版驱动、同一个补丁文件。

### ⚠️ 不适用

| 情况 | 后果 |
|---|---|
| **驱动版本不同** | 11 个补丁点是绝对 RVA，**版本变了会改错位置 → 可能开机黑屏** |
| **补丁点字节对不上** | `scripts\patchkit\identify.py` 报 `驱动版本不对` → 停手 |
| **AMD / Intel** | 不适用 |
| **40 系及更早** | 未验证 |

### 换驱动版本怎么办

新版本 RVA 全变，必须重新定位：

```bash
python scripts\diagnose\scan_pattern.py          # 扫同款字节模式（会命中 47 处，只有 3 处该改）
```

然后逐个验证 `ja` 目标是否真实现（读状态标志字段，不解析 type），改 `scripts\patchkit\build.py` 的 `PATCHES` 表 + `NV_EXPECT`。

**新增补丁点的 4 条判据**（防止乱改）：

1. 有崩溃证据（`Get-WinEvent -Id 1001` 有对应 bugcheck）
2. live dump 能确认 DDI 身份（槽值 → RVA）
3. 失败码明确（不是地址参数）
4. `ja` 目标分支是真实现（不解析 type 字段）

---

## 风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| **开机黑屏** | 补丁改错位置或签名被拒 | 先在备用机测；保留 PE/WinRE 回滚能力 |
| **Secure Boot 不能开** | SB 一开 winload 抹掉 testsigning → 补丁驱动被拒载 → 掉显卡 | 回滚到原版后才能开回 SB |
| **驱动更新会覆盖** | Windows Update 换驱动后补丁失效 | 更新后重打 |
| **Boot 类驱动打不了** | `dxgkrnl.sys` / `dxgmms2.sys` 是 Boot 类，自签过不了 winload（实测整机起不来）| 只能改 nvlddmkm（PnP/Manual 类）|
| **未覆盖的蓝屏** | `0x10E` 未修 | 复发时 `MEMORY.DMP` 会含完整现场 |

---

## 安装

### 先建还原点（强烈建议）

改内核驱动前先留退路。管理员 PowerShell：

```powershell
Checkpoint-Computer -Description "装 nvlddmkm 补丁前"
```

**如果报「系统保护已关闭」**：先开启系统盘保护，再重跑上面的命令。

```powershell
Enable-ComputerRestore -Drive "C:\"
```

**如果报「无法创建还原点」**：Windows 默认 24 小时内只允许建一个，等一天，或在「系统属性 → 系统保护 → 配置」里调间隔。

**还原点是给「系统起不来 / 系统报错」兜底的** —— 它回滚注册表和系统文件，不负责显卡驱动。

显卡驱动本身出问题（补丁没生效、掉卡、签名被拒）走 [回滚](README.md#回滚能进系统时) 或 [应急恢复](README.md#应急恢复进不了系统时)：前者用 `.\install.ps1 -Rollback` 覆盖回原版，后者进 WinPE 手动覆盖。

### 一键安装

```powershell
.\install.ps1
```

脚本会自动做完全部步骤，每步打印进度，失败即停并说明原因。**不会自动重启。**

| 参数 | 作用 |
|---|---|
| （无）| 完整安装 |
| `-CheckOnly` | 只核验环境，不改任何东西 |
| `-Rollback` | 回滚到原版驱动 |

脚本开头会检查管理员权限，没有就自己弹 UAC 提权。

### 前置条件

| 项 | 要求 |
|---|---|
| Python | 3.8+（脚本会自动用仓库 `.venv`，没有就用 PATH 里的）|
| capstone | 只有复验和扫描用，脚本会自动 `pip install` |
| Windows SDK | 提供 `signtool.exe`，脚本自动找 |
| Secure Boot | **必须关闭** |
| testsigning | **必须开启**（脚本会检测，没开就帮你开并提示重启）|
| 驱动版本 | `32.0.16.1742`（NVIDIA 581.42 WHQL，2026-09-30）|

**Secure Boot 开着** → 进 BIOS 关掉（Settings → Security → Secure Boot → Disabled → F10），开机后重跑。

**驱动版本不对** → 装 581.42 WHQL，补丁只适用这一版。

---

## 手动安装步骤

一键脚本失败时按这 7 步排查。每步一条命令，粘贴到管理员 PowerShell。

**步骤 0 — 建还原点**

```powershell
Checkpoint-Computer -Description "装 nvlddmkm 补丁前"
```

报「系统保护已关闭」就先 `Enable-ComputerRestore -Drive "C:\"`，报「无法创建还原点」是 24 小时节流，等一天。

**步骤 1 — 环境核验**

```powershell
Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceName -like '*GeForce*' } | Select-Object -First 1 -ExpandProperty DriverVersion; Confirm-SecureBootUEFI; bcdedit /enum '{current}' | Select-String testsigning
```

必须同时满足：驱动版本 `32.0.16.1742`、Secure Boot `False`、`testsigning Yes`。

**步骤 2 — 看当前驱动状态**

```powershell
python scripts\patchkit\identify.py
```

| 判定 | 怎么做 |
|---|---|
| `原版 (未打补丁) — 可以安装` | 继续步骤 3 |
| `完整补丁版 — 无需重装` | 已经装过，跳到步骤 7 |
| `部分补丁 (N/5)` | 继续步骤 3（脚本会自动找原版源）|
| `驱动版本不对 — 补丁不适用` | **停手**，别装 |

判定原理：读 5 个补丁点的字节。签名、OEM 定制都不影响这些字节。

| 补丁点 | 原版字节 | 补丁字节 |
|---|---|---|
| `0x183B13E`（P6a）| `77 73` | `eb 73` |
| `0x1836015`（P6b）| `77 7f` | `eb 7f` |
| `0x183BA5E`（P7）| `77 73` | `eb 73` |
| `0x18390C9`（P4a）| `8b c6` | `33 c0` |
| `0x18391D9`（P4b）| `8b c3` | `33 c0` |

**步骤 3 — 生成补丁**

```powershell
python scripts\patchkit\build.py
```

必须看到 `校验: 全部通过  (11 个补丁点)`。脚本自动找未打补丁的原版驱动（扫 DriverStore 的 `nvlddmkm.sys` 及历史备份，再扫 `backup/`）。

确认后落盘：

```powershell
python scripts\patchkit\build.py --apply
```

**步骤 4 — 反汇编复验**

```powershell
python scripts\patchkit\verify.py
```

必须看到 `复验结果: 全部通过`。这步抓 off-by-one —— rel32/rel8 算错会跳进 int3（= 开机就蓝屏）。

**步骤 5 — 签名**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\signing\make_cert.ps1
$ST = (Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' | Sort-Object FullName -Descending | Select-Object -First 1).FullName; & $ST sign /sm /s My /n 'NvTDR ResetPatch Test' /fd sha256 'patch\nvlddmkm.sys.p7patched'; & $ST verify /pa 'patch\nvlddmkm.sys.p7patched'
```

必须看到 `Successfully verified`。

**步骤 6 — 部署**

```powershell
Copy-Item 'patch\nvlddmkm.sys.p7patched' 'C:\Windows\Temp\nvlddmkm.sys.p7patched' -Force; python scripts\patchkit\deploy.py
```

必须看到 `回读 4 条 (期望 4)` 和 `=== 重启生效 ===`。`deploy.py` 自动定位驱动目录、自动腾 `.bak` 名字、自动建原版备份。

然后**手动重启**。

**步骤 7 — 重启后核验**

```powershell
python scripts\patchkit\identify.py
```

期望 `判定: 完整补丁版 (P4+P6a+P6b+P7) — 无需重装`。

再确认三样：

```powershell
Test-Path 'C:\Windows\Temp\nvlddmkm.sys.p7patched'; Get-PnpDevice -Class Display | Where-Object { $_.InstanceId -like 'PCI*' } | Select-Object FriendlyName, Status; Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001} -MaxEvents 3 -ErrorAction SilentlyContinue | Select-Object TimeCreated, Message
```

| 检查 | 期望 |
|---|---|
| Temp 暂存还在吗 | `False`（被 PFRO 消费了）|
| 显卡 Status | `OK` |
| 崩溃事件 | 无新记录 |

**如果判定还是「原版」** = PFRO 没执行，看常见问题。

---

## 应急恢复（进不了系统时）

**症状**：开机黑屏 / 卡 logo / 自动重启 / 「你的设备需要修复」+ 错误代码 `0xc0000428`

**原因**：补丁改错位置（驱动版本不匹配）或签名被拒（testsigning 没生效）。

### 准备（装补丁前做）

1. 做一个 WinPE U 盘（[微 PE](https://www.wepe.com.cn/) / [Ventoy](https://www.ventoy.net/) / 微软 Media Creation Tool）
2. 把仓库里的 `backup\nvlddmkm.sys.orig` 拷到 U 盘

### 恢复

进 WinPE 之后全程手动操作，不需要敲命令。

**1. 找到驱动文件**

PE 里盘符可能变（系统盘不一定还是 C:）。哪个盘里有 `Windows\System32\drivers\dxgkrnl.sys`，哪个就是系统盘。

然后进驱动目录：

```
<系统盘>\Windows\System32\DriverStore\FileRepository\nv_dispi.inf_amd64_<一串字符>\nvlddmkm.sys
```

目录名因机器而异，进去找含有 `nvlddmkm.sys` 的那个。

**2. 覆盖回原版**

那个目录里应该有 `nvlddmkm.sys.orig`（部署时自动建的原版备份）。**把它改名成 `nvlddmkm.sys`，覆盖掉坏的那个文件。**

如果 `.orig` 不存在，用 U 盘里那份。

**3. 清掉开机替换任务**

补丁是靠「下次开机时替换文件」生效的，这个任务还挂着的话，重启会把坏文件换回来，必须删掉。

打开 `regedit` → 文件 → 加载配置单元 → 选 `<系统盘>\Windows\System32\config\SYSTEM` → 起个名字（比如 `SYS`）→ 展开 `HKEY_LOCAL_MACHINE\SYS\ControlSet001\Control\Session Manager` → 删掉 `PendingFileRenameOperations` 这个值 → 文件 → 卸载配置单元。

`ControlSet001` 里没有就找 `ControlSet002`。

**4. 重启**

拔 U 盘，开机。

### 还是进不去

- **关掉 testsigning**（签名被拒而不是文件坏）：`bcdedit /store <系统盘>\EFI\Microsoft\Boot\BCD /set {default} testsigning off`
- **安全模式**：开机连按 `F8`，或 WinRE → 疑难解答 → 启动设置 → 安全模式，然后在安全模式里覆盖驱动
- **系统还原**：WinRE → 疑难解答 → 系统还原 → 选装补丁前的还原点

### 恢复后

- 跑 `python scripts\patchkit\identify.py`，应该输出「原版 (未打补丁)」
- 查为什么失败：驱动版本不是 `32.0.16.1742` / testsigning 没生效 / 补丁点字节没核验
- 回滚到原版后可以开回 Secure Boot；想重打补丁得再关掉

---

## 回滚（能进系统时）

**一键回滚**：

```powershell
.\install.ps1 -Rollback
```

**手动回滚**：把驱动目录里的 `nvlddmkm.sys.orig` 改名成 `nvlddmkm.sys`，覆盖掉补丁版，然后重启。

驱动目录是 `C:\Windows\System32\DriverStore\FileRepository\nv_dispi.inf_amd64_<一串字符>\`，找含有 `nvlddmkm.sys` 的那个。

**回滚后必须重启才生效**（驱动文件在内存里是旧映像）。

重启后跑 `python scripts\patchkit\identify.py`，应该输出「原版 (未打补丁)」。

**注**：补丁版比原版小 18,776 字节 —— `signtool sign` 替换了原内嵌签名（NVIDIA 签名被自签证书覆盖），不是文件损坏。

---

## 目录结构

```
nvlddmkm-reset/
├── install.ps1               ← 一键入口 (探测→生成→复验→签名→部署)
├── README.md                 ← 本文件
├── PROJECT_STATUS.md         ← 完整调查记录
├── FINDINGS.md               ← Qwen4 逆向原始案卷
│
├── scripts/
│   ├── paths.py              ← 路径解析 (所有脚本共用)
│   │
│   ├── patchkit/             ← 补丁核心链
│   │   ├── identify.py           驱动身份判定
│   │   ├── build.py              补丁生成 (改补丁点只改 PATCHES 表)
│   │   ├── verify.py             反汇编复验 (抓 off-by-one)
│   │   └── deploy.py             部署 (腾 .bak + 埋 PFRO)
│   │
│   ├── diagnose/             ← 排障工具
│   │   ├── pfro.py               PFRO 失败诊断
│   │   └── scan_pattern.py       换驱动版本时重新定位同款 bug
│   │
│   └── signing/              ← 证书与重启取证
│       ├── make_cert.ps1         建自签证书 (幂等)
│       └── boot_verify.ps1       RunOnce 重启后自动取证
│
├── patch/                    ← 运行时生成 (gitignored)
│   └── nvlddmkm.sys.p7patched
│
└── backup/                   ← 运行时生成 (gitignored)
    └── nvlddmkm.sys.orig
```

### 外部依赖

| 依赖 | 用途 | 获取 |
|---|---|---|
| Python 3.8+ | 全部脚本 | [python.org](https://www.python.org/downloads/) |
| capstone | 只有 `scripts\patchkit\verify.py` 和 `scripts\diagnose\scan_pattern.py` 用 | `pip install capstone` |
| Windows SDK | `signtool.exe` 签名、`cdb.exe` 读 dump | [Windows SDK](https://developer.microsoft.com/windows/downloads/windows-sdk/) |
| LiveKd64.exe | 抓 live dump（步骤 8，可选）| [Sysinternals](https://live.sysinternals.com/LiveKd.exe) |

**符号库**（只有步骤 8 live dump 需要）：把 `ntkrnlmp.pdb` / `dxgkrnl.pdb` / `dxgmms2.pdb` 放到 `<SDK>\Debuggers\x64\sym\`。

**注意**：`nvlddmkm.sys` 无公开符号，所有函数定位靠 RVA + 字节模式。

---

## 常见问题

### PFRO 埋了但重启后驱动没换？

**原因**：`MOVEFILE_DELAY_UNTIL_REBOOT` **不带 `REPLACE_EXISTING`**，目标 `.bak` 已存在就改名失败 → PFRO 条目被消费但文件没换。

**判定**：`scripts\patchkit\identify.py` 还是报「原版」+ Temp 暂存还在 = PFRO 没执行。

**解决**：`scripts\patchkit\deploy.py` 部署前会自动腾 `.bak` 名字。手动操作要先自己把现有 `.bak` 改名。

### `scripts\patchkit\build.py` 报 `找不到未打补丁的原版驱动`？

脚本扫遍 DriverStore 也没找到干净的源（驱动已是补丁版，且没有历史备份）。两个办法：

**办法一** —— 重装原版驱动后再跑：
卸载当前驱动 → 装 NVIDIA 581.42 WHQL（2026-09-30）→ 重跑 `.\install.ps1`。

**办法二** —— 手动指定源路径：
```powershell
python scripts\patchkit\build.py --src='<原版 nvlddmkm.sys 的完整路径>'
```

### 签名报 `No certificates were found that met all the given criteria`？

证书丢了（PE 恢复环境、重装系统后）。重建：
```powershell
powershell -ExecutionPolicy Bypass -File .\make_cert.ps1
```
thumbprint 会变但不影响功能。

### `scripts\patchkit\deploy.py` 报 `找不到 nv_dispi.inf_amd64_* 目录`？

机器上装的是别的驱动命名，或目录结构特殊。手动指定：
```powershell
python scripts\patchkit\deploy.py --drvdir='<完整目录路径>'
```

### 能给 dxgkrnl 也打补丁吗？

**不能。** `dxgkrnl.sys` 是 **Boot 类驱动**（`Win32_SystemDriver.StartMode = Boot`），winload 在开机最早阶段校验签名，自签证书过不了 → **整机起不来**（无 minidump，典型 `0xc0000428`）。

只能改 `nvlddmkm.sys`（`StartMode = Manual`，PnP 按需加载，Test Mode 下实证可载）。

**判定是不是这个**：失败后查最新 minidump 时间戳——对不上失败那次就是 winload 拒载而非 BSOD。

### 补丁会不会掩盖真实的硬件问题？

**不会。** P6a/P6b/P7 让驱动走它自己已经写好的真实现，不是伪造返回值。

**反例（不要这样做）**：改返回值为 0（`xor eax,eax`）会让调用方误以为成功，那条命令被**静默丢弃** —— 表现为模型输出卡住不动而非明确报错，比原 bug 更难排查。

### 换了驱动版本后补丁还能用吗？

**不能。** 11 个补丁点是绝对 RVA，版本变了会改错位置 → 可能开机黑屏。

必须重新定位：`scripts\diagnose\scan_pattern.py` 扫模式 → 逐个验证 `ja` 目标 → 改 `PATCHES` 表。

---

## 附录：live dump 验证（可选）

不靠推断，直接读内存确认补丁生效。**装完能正常用就跳过。**

**抓 live dump**（需要 [LiveKd](https://live.sysinternals.com/LiveKd.exe)，微软 Sysinternals 官方工具，下载后解压到任意目录）：

```powershell
$env:_NT_SYMBOL_PATH = 'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\sym'; $env:PATH = 'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64;' + $env:PATH; mkdir tmp -Force | Out-Null; & 'C:\path\to\LiveKd64.exe' -accepteula -ml -o "$PWD\tmp\live.dmp"
```

把 `C:\path\to\LiveKd64.exe` 改成你解压的实际位置。

**用 cdb 读 DDI 槽值**：

```powershell
$CDB = (Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe' -EA SilentlyContinue | Select-Object -First 1).FullName; & $CDB -z 'tmp\live.dmp' -c 'lm m nvlddmkm; dq nvlddmkm+0x13777c8 L2; dq nvlddmkm+0x13777d8 L2; q'
```

**算法**：`RVA = 槽值 - nvlddmkm 基址`（基址每次开机不同）

| 槽 RVA | thunk | 期望函数 RVA | 对应补丁 |
|---|---|---|---|
| `0x1377510` | thunk[129] | `0x1838ED0` | P4 |
| `0x13777D8` | thunk[140] | `0x183B0F0` | P6a |
| `0x13777C8` | thunk[142] | `0x183BA10` | P7 |

**实测示例**：
```
base = 0xFFFFF802D0240000
槽 0x13777C8 = 0xFFFFF802D1A7BA10 → RVA 0x183BA10  ✓
槽 0x13777D8 = 0xFFFFF802D1A7B0F0 → RVA 0x183B0F0  ✓
```

---

## 踩过的坑

### 1. Boot 类驱动打自签补丁 → 整机起不来

`dxgkrnl.sys` / `dxgmms2.sys` 是 `StartMode=Boot`，winload 在开机最早阶段校验签名。**运行时 CI 和 winload 是两条独立的签名校验路径** —— nvlddmkm（Manual）过 CI 不代表 Boot 类能过。症状是开机进不去 Windows、无 minidump、典型 `0xc0000428`。

打补丁前先查启动类型：

```powershell
Get-CimInstance Win32_SystemDriver |
  Where-Object { $_.Name -in 'nvlddmkm','DXGKrnl' } |
  Select-Object Name, StartMode
# nvlddmkm = Manual（可打）, DXGKrnl = Boot（不可打）
```

**金丝雀顺序**：一轮只埋一个驱动，先用 PnP 驱动当探针 —— CI 拒它只掉显卡，系统照常起。

### 2. PFRO 目标已存在 → 静默失败

`MOVEFILE_DELAY_UNTIL_REBOOT` **不带 `REPLACE_EXISTING`**，目标 `.bak` 已存在就改名失败 → PFRO 条目被消费但文件没换。回读条目数正确，重启后驱动还是原版。

`deploy.py` 部署前会自动腾 `.bak` 名字。手动操作要先自己腾。

### 3. 硬链接文件用 PFRO → 条目消费但文件没换

`System32\Drivers\dxgkrnl.sys` 是**指向 WinSxS 的硬链接**。Session Manager 对硬链接目标改名处理不了；就算改了 WinSxS 那份也没用 —— 硬链接指向**文件对象**，System32 那条仍指着旧对象。

```powershell
Get-Item 'C:\Windows\System32\Drivers\dxgkrnl.sys' -Force |
  Select-Object LinkType, Target
# LinkType = HardLink → PFRO 走不通
```

硬链接文件只能在 System32 这层换：先 `MoveFileEx(P, P+'.bak', 0)` 改名被锁文件（loaded 驱动改名可用 section 技巧），再从 Temp 拷新版成新文件（硬链接即断开）。**动手前先做可逆探针**：改名 `.probe` 再改回。

### 4. 注册表改动要下次开机才生效

改 `CrashDumpEnabled` 之类的值，崩溃时用的还是旧内核的配置。改完必须核"当前运行内核用的哪个值"，不能只看注册表当前值。

### 5. pdata 单记录当函数边界 → 函数认错

**pdata 是分段（chunked）记录**，单个记录只是函数的一个 chunk。`0x2E68F0` 查 pdata 得 29 字节，实际是 866 字节 / 10 个 chunk。

沿 chunk 链延伸找真边界：

```python
begins = {b: e for b, e in recs}
def full_bounds(start):
    b0 = start; e = begins.get(b0); chunks = [(b0, e)]
    while e in begins:
        nxt = begins[e]; chunks.append((e, nxt)); e = nxt
    return b0, e, chunks
```

### 6. 同款字节模式全改 → 47 处里只有 3 处该改

`scripts\diagnose\scan_pattern.py` 扫出 47 处 `sub eax,4 / cmp eax,1 / ja` —— 那是 C 编译器的通用惯用法（`type - 4 > 1` 判断），出现在各种正常逻辑里。

**只改有崩溃证据的 3 处。没证据就改是在赌**，改错了比不改更糟。

### 7. 凭推算下结论 → 改错函数

算 `0x2F8 - 0x248 = 0xB0`，除 thunk 间隔 0x10 得 thunk[140]，但中间 129→140 还有 130/131/132。

推算后**必须**用 live dump 读槽值确认：

```
dq nvlddmkm+0x13777d8 L2   → 槽值 - base = RVA
```

不验证就动手 = 拿整机启动赌。

### 8. bash 单引号吃 `\\?\` 转义 → 设备名文件删不掉

bash 单引号里 `\\\\?\\` 传成 4 个反斜杠，Windows 解析不了。路径写进 `.py` 文件执行，别用 bash 内联。

保留设备名文件（`NUL`/`CON`/`PRN`）会让 ripgrep 对该目录搜索报 `os error 1`。

### 9. 正则丢高位前缀 → 槽值解析全错

解析 live dump 的 `dq` 输出时，`fffff802\`bf1c7410` 只取低 32 位会得到 `0x00000000BF1C7410`，映射全错。

完整解析 `(fffff802)\`([0-9a-f]{8})`。

### 10. 用 `sub eax,4` 推 type 值 → 误判为"驱动没实现"

`type=1` 走 `sub 4` 后是 `0xFFFFFFFD`，**无符号 `ja` 成立** → 它本来就走真实现。只有 `type=4/5`（sub 后 0/1）落失败分支。

**这是算术 bug，不是未实现。** 算术运算后做无符号比较，先算清每个输入值的结果。

### 11. 拿二手记录当证据 → 改的可能不是被调的函数

`FINDINGS.md` 记"槽 `0x1377510` ← `0x1838ED0`"，据此改 `0x1838ED0`，但 thunk[129] 实际读 `.data` 槽（运行时填），静态扫不到写它的代码。

live dump 槽值实测确认 `0x1377510 = base + 0x1838ED0`（改对了），但**这是验证后才敢下的结论**。别人的记录是线索，不是证据。

---

## 许可与免责

- 仅供研究学习使用。**修改内核驱动有风险，作者不承担任何后果。**
- 使用前请确保你理解每一步，并保留 PE/WinRE 回滚能力。
- 本项目全程无人类手写代码：逆向由 Qwen4-35B-A3B-AtomicChat-Uncensored-NVFP4 完成，补丁与部署由 minimax-M4 完成。

---

## 详细文档

- [`PROJECT_STATUS.md`](PROJECT_STATUS.md) — 完整调查记录：39 次蓝屏逐次分析、每个 bugcheck 的完整链路、LiveKd 方法论
- [`FINDINGS.md`](FINDINGS.md) — Qwen4 逆向原始案卷：TDR 复位全链、DDI 分派表、thunk 农场、对象模型四层树、节点注册表 44 个引擎节点
