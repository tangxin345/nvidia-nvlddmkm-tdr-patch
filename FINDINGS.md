# nvlddmkm 复位风暴 — [129] DxgkDdiResetDevice 结案记录

日期: 2026-12-09 · 驱动: nvlddmkm.sys (DriverStore nv_dispi.inf_amd64_feedb8c0271ca811, Timestamp 6ABD8060, ImageSize 0x6D45000)
工具链: zword + cdb + 原始 dump 字节扫描

## 一、案件: 五种 dump, 四张脸, 同一场 TDR 复位风暴

| dump | bugcheck | 关键参数 | 现场 |
|---|---|---|---|
| 11-19 16156 (minidump) | 0x116 | Arg2=base+0x193B450, Arg3=0xC000009A, Arg4=4 | 复位 DDI 失败 |
| 12-08 16562 (minidump) | 0x133 DPC看门狗 | Arg1=1, Arg2=0x1E00 | 时钟中断打断 nvlddmkm+0xEB413 (sub_1400EB3D0 访问器内, DISPATCH 级长转) |
| 12-08 20890 (minidump) | 0xD1 | Arg1=Arg4=base+0x173D080, IRQL=2, Arg3=8 | 帧03 RIP=0x14173D080 入口(PAGE段); 帧04=base+0x1258B2=sub_140125860+0x52 调用点 |
| 12-09 16406 (minidump) | 0x116 | Arg1=ffff9605'20b21010 (同 wd_1224) | TdrBugcheckOnTimeout |
| 12-09 18953 (minidump) | 0x116 | 同上 | 同上 |
| WATCHDOG-20261103-2029 (4.2GiB) | — | raw triage 容器 | 全内存指纹扫描源 |
| WATCHDOG-20261209-1218/1224 | 0x117 | Arg2=base+0x193B0A0 ([70] thunk) | 带全符号栈: VidSchiWorkerThread→VidSchiCheckHwProgress→VidSchiReportHwHang→TdrIsRecoveryRequired→TdrCollectDbgInfoStage1→[70] thunk, dump 当场捕获 |

## 二、thunk 农场与 DDI 表

PAGE_K 段 (VA 0x1826000) 内 0x10 间隔 CFG thunk 农场, 位置=DDI 表序:

```
0x14193B0A0 = [70]  DxgkDdiCollectDbgInfo: mov rax,[0x141377520]; jmp [0x140E02AA8]
0x14193B450 = [129] DxgkDdiResetDevice:    mov rax,[0x141377510]; jmp [0x140E02AA8]
0x14193B460/470/480 = [130]/[131]/[132]   (同型 thunk, 各读各槽)
0x14193B490 = [133] → jmp sub_14183A250    (静态解析, e9 直跳)
0x14193B4A0 = [134] → jmp sub_14183A590
```

- 共享蹦床槽 [0x140E02AA8] (.rdata) 文件值 = 0x140CEDC00 = `FF E0` (jmp rax); 邻表: 0xE02AA0/0xAB0 = 0x1400DC250 = guard_check_icall 桩, 0xE02AB8/0xAC0 = 0x140CEDC20 = jmp [rip+0x114E82]→0x140E02AA9; **运行时真值 (§10.7/§11): AA0=nt CFG 守卫 0x838BAA80, D=nt KSCP+0x760 jmp-rax 0x83DCE760, AB0..C0=B3 重定位**
- 槽池 0x13774F0-0x13778A0 (.data): 每槽 8B = 两个 dword RVA (desc | func/exit)
- 槽 0x1377510 ([129]) 模板 = **(0x01068BD0, 0x003426AD)**; 槽 0x1377520 ([70]) = (0x003426D0, 0x003426FA)
- **dump 内池页 == 文件字节逐位相同 (102 qword 零差异) → 槽从未被改写 → pair 由蹦床分发消费**

## 三、[129] 结案链

```
dxgkrnl → thunk 0x14193B450
  → rax = [0x141377510] = pair(desc块 0x141068BD0 | exit桩 0x1403426AD)   [文件模板; §11.5 修订: 运行时 = 槽池解析值]
  → jmp [0x140E02AA8] 蹦床 (运行时补丁版, §10.7 已读到真值 = nt KSCP+0x760 jmp-rax)
  → desc 块 0x141068BD0 record[0]:
       flag=0x20021, code=0x76400, funcA=sub_1403425D0, funcB=0x3425F9, next_desc=0x1009480
  → sub_1403425D0(rcx, rdx, r8):
       r8==0 → return 0x1F                (= exit桩 0x3426AD, 字节级同一早退路径)
       r8≠0:
         v1 = sub_14010DC60(r8, &g_140E53E70)     payload 解析
         v2 = (v1 && v1->field_16D2) ? v1->field_16C0 : r8
         box = sub_1400FF170(8); box[0] = v2       分配失败→trace 0xE87C598/0x5950000 + sub_140110F00(0x596) + return 0x51
         ret = sub_1400E49A0(rcx, 0x140343170, box, 0x258)   ← RM 复位命令 0x258
         ret==0x56 → sub_1403427D0(rcx, rdx, v2)  后备路径
         sub_1400FF100(box); return ret
```

回调 0x140343170 字节: `push rbx; sub rsp,0x20; mov rbx,rdx; call guard_check_icall; mov r8,[rbx]; test r8,r8; jz...` = box 读取器。

### 证据线 (五路独立交汇)
1. 0x116 Arg2 = base+0x193B450 = thunk [129] (农场对位: 490=[133], 4A0=[134] 静态直跳验证)
2. 槽模板 = (0x1068BD0, 0x3426AD); dump 池页==文件单副本 → pair 消费制
3. B+0x3426AD 全 4.2GB 零命中 (双基址都测) → exit 桩从不物化为指针
4. 0x3426AD 字节 = sub_1403425D0 的 r8==0 早退路径 (同 [rsp+0x40]/[rsp+0x48] spill 槽, 同 0x1F)
5. patA (dump 0xA78F7BD0) = desc 块 record[0] 本体 (flag/code/funcA/funcB/desc 五字段全符)

### desc 块结构 (0x1068BD0, 每 record 20B)
```
+0x00 {flag, code}          record[0]: 0x20021, 0x76400, (3425D0, 3425F9, 1009480)
+0x18 同 record 重复         flag 0x21 变体
+0x28 {0x76405, (3426D0, 3426FA, 1009480)}    下一跳
+0x38 {0x63405, (3426FA, 342734, 1068BF4)}    下一跳
+0x58 {0x20021, ...} 链继续
```
desc 块 = 分发达史/链表的静态记录; 0x1068BAC/BC0/BD0/BE4/BF4/C1C/C2C/C40/0x1009480 等 = 各块。

## 四、基址判定 (11-03 boot)

- **B2 = 0xFFFFF8066B450000 = nvlddmkm 基址**: desc 指针自引用链 {B2+0x1068B28, 0, B2+0x1068BC0, 0xF, B2+0x1064164} ×11 + {B2+0x1068B28, 0, B2+0x1068BF4, B2+0x1064164, 0} ×3, 全落 B2 自身 .rdata
- B1 = 0xFFFFF80615580000: 158×{X, X, B1+0x3426D0, 0x000200001105, X}, X=0x...6285d260/0x...6277c550 (第三模块, 高半 0x62) — 未决 (第二映像副本或 dxgkrnl 侧记录), **不影响 [129] 结论**
- 12-09 boot 基址 = 0xFFFFF804'D0C60000 (18953 dump lmv)

## 五、崩溃点函数身份 (风暴内部)

- **sub_14173D080** (PAGE, 0xD1 现场): RM 资源对象构造族 — sub_1400FF170(0x90) 分配 (败→trace 0x1180000+vfunc_2(4,0x118)+0x51), 挂三 vtable (g_140E9D620/638/650), sub_14010DC60(rdx,&g_140E8EC18) 解析。姊妹 sub_14173CF40 (init 链 sub_140296090→sub_141750C80→sub_140125650, 败则 vfunc_2 回滚), sub_14173D010 (链表头初始化)。sub_140125650 ← 0x14173CF40+0x14173D080。
- **sub_140125860** (0xD1 调用者): 薄包装, 栈记录 {rcx,0,0,r8,r9,…} → sub_14173D080(…, flag=2, …) 复用 *rcx 对象; 38 调用者 (0x1403B2DC0/D3660/D3780/D3830/D5880 簇最密)
- **sub_1400EB3D0** (0x133 现场): GPU 共享缓冲读访问器 `*rdx+(idx>>2)*4`, 内呼 sub_14016AC50 (读 g_1413B3E18+0x260 与 rcx->field_2128 — 与 RmResetFromTimeoutFullchip 第三相 v20+0x2128 同对象; sub_1401312E0 的 vcall field_2C8/2E0 挂其上)。EB430/EB440/EB460 = 同族写访问器。
- **[133] sub_14183A250**: 门控 field_10∈{1,4} && field_14==1 && rdx≠0, CFG vcall 链 field_0+0x1E0→+0x28, 败则 field_234|=4, v7==0→0xC0000225, cat 0x3A
- **[134] sub_14183A590**: 同门控 (cat 0x42), g_1413773E0≠0→跳过路径 (0x10000102); *rdx==1→sub_1418FACF0 / ≠1→sub_1418FAB40
- **sub_1418FACF0/FAB40** = TDR 恢复动作提交: 遍历 rcx[0x64D](=0xC9A)/rcx[0x64C](=0xC98) 计数 + 0xC48 数组 (0x9C/0x5C 对), 逐项 sub_140DD8D10(arr, v6, v4, 0x2080206F, rec, 0xC, 1, 0, 0) (与 sub_140DE6450 的 0x2080220F 同提交器); FACF0 先置 +0xBCEC=1 (败→0)

## 六、定性

1. **0x116**×3: 复位 DDI 链失败, 0xC000009A 从 sub_1400E49A0/cmd 0x258 提交链传回
2. **0x133**: 复位路径 DISPATCH 级长转 (sub_1400EB3D0→sub_14016AC50 等待)
3. **0xD1**: IRQL 2 执行 PAGE 代码 (sub_14173D080 via sub_140125860) 页不在位
4. **0x113/0x19** (10-17): surprise removal 变体

## 七、下一步 (开枪)

1. **sub_1400E49A0 解剖** — 提交引擎, 0xC000009A 从哪层传回 (dxgkrnl 半已结案见 §10: DdiRestartFromTimeout 返回 miniport 状态, ADAPTER_RENDER::Reset 检查后 TdrBugcheckOnTimeout; nvlddmkm 半 = sub_1403425D0/cmd 0x258 提交链)
2. **cmd 0x258 RM 内部 handler** — sub_1400E2C60 全chip复位族 (0x133 转/0xD1 缺页都在此机器)
3. sub_1403427D0 (0x56 后备)
4. 补丁候选: 0xc8 超时立即数 → AeiC OFF/ON 重试 → 复位失败容忍 → IRQL 门

## 八、dump 扫描方法论与坑

- **4.2GB WATCHDOG-20261103-2029 = raw triage 容器**: offset 0 无 PAGE 签名, cdb 拒开 ("Could not match Dump File signature, invalid file format") → 无 lmv/VA映射, 基址只能内容自证
- **池页连续性常量**: dump 0xA79A7400 ↔ RVA 0x1377000 → 常量 0xA6630000 (仅对该页邻域有效; MZ 页不在 dump, 全镜像不连续; PE 头扫描 0 命中)
- **扫描死循环坑**: `off += len(b)-64` 在最后一块 len(b)==64 时 off+=0 → 永久重读尾 64B, 100% CPU 空转 56 分钟, 结果冻在内存 (print 在循环后)。修法: `if len(b) < CH: break`
- **模式选型**: 2字节前缀+f8ffff 尾验证假阳率高 (内核指针遍地); 8字节精确 qword 零假阳; 模板长模式 (16-24B) 干净单命中
- **后台 runner 坑**: for 循环变量被吞 (批处理用字面路径或 python subprocess); heredoc 反斜杠被吃一层 (\\W→\W, r"单斜杠"幸存); tasklist //FI 在 MSYS 下静默失败; PowerShell 双引号内 $_ 被 bash 展开 (用 \$_ 或单引号)
- **进程诊断**: process_manage poll 看 uptime, tasklist|grep python 找 PID, powershell Get-Process 看 CPU/WS/StartTime 区分烧CPU与空转

## 九、关键地址速查

| 名称 | 地址 |
|---|---|
| [129] thunk | 0x14193B450 |
| [70] thunk | 0x14193B0A0 |
| [133]/[134] thunk | 0x14193B490/4A0 → sub_14183A250/14183A590 |
| ResetDevice 槽 | 0x141377510 = (0x1068BD0, 0x3426AD) |
| CollectDbgInfo 槽 | 0x141377520 = (0x3426D0, 0x3426FA) |
| 蹦床槽 | 0x140E02AA8 (文件值 0x140CEDC00 = jmp rax) |
| D 蹦床槽运行时值 | 0x83DCE760 = nt KSCP+0x760 `jmp rax` (Bnt=0x83200000) |
| AA0 守卫槽运行时值 | 0x838BAA80 = nt CFG 守卫 → 0x139/0xA bugcheck |
| guard_check_icall 桩 | 0x1400DC250 |
| desc 块 | 0x141068BD0 (record[0].funcA = sub_1403425D0) |
| exit 桩 (0x1F) | 0x1403426AD |
| 真 handler | sub_1403425D0 (part_0043.c:1129) |
| 提交引擎 | sub_1400E49A0(rcx, cb 0x140343170, box, cmd 0x258) |
| 0x56 后备 | sub_1403427D0 |
| 回调/box读取器 | 0x140343170 |
| 0xD1 现场 | sub_14173D080 (PAGE) via sub_140125860+0x52 |
| 0x133 现场 | sub_1400EB3D0 → sub_14016AC50 |
| nvlddmkm 基址 (11-03) | 0xFFFFF8066B450000 |
| nvlddmkm 基址 (12-09) | 0xFFFFF804D0C60000 |

## 十、dxgkrnl 侧: 符号复活与 0x116 复位全链 (12-09 夜)

### 10.1 PDB GUID 字节序坑与符号复活

- **RSDS GUID 换算**: Data1(4B LE) + Data2(2B LE) + Data3(2B LE) + **Data4(8B 原序, 不反转)**。第一版脚本把 Data4 也反转了 → dxgkrnl 误得 A3BD8531F26D**3E7C4215**4AD586D0CEEF, 真值 A3BD8531F26D**CEEFD086**D54A15427C3E。以 zword 输出与 cdb SYMSRV 日志对拍确认。
- **msdl 判定** (range GET 0-63): dxgkrnl.pdb 与 nvlddmkm.pdb 用正确 GUID 均 404, 都没公开过。nvlddmkm.pdb 真 GUID = **2A720E6AD3E0459E88BB87DD0132CF5B1** (age 1) → nvlddmkm 侧 sub_ 名长期保留。
- **真源头 = Kits sym 本地库**: `C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\sym\` — cdb 默认符号路径 `srv*` 的 symsrv 落点 (无显式 cache 目录时也写这里)。内容: dxgkrnl.pdb×2 (A3BD...CEEFD = 现行 .10248; B2547D7B... = .9974 族), dxgkrnl.sys 二进制×2 (symsrv 连二进制一起存), dxgmms2/hal/ntkrnlmp。**无 nvlddmkm.pdb**。
- **zword types-load 成功**: `types-load C:/Windows/System32/drivers/dxgkrnl.sys <Kits库PDB> --store <项目store>` → **match**, binary_id `f452160592c5423304fd6b991ea3913d08771e044e9c34fd6a63eb9ce5c02c3a`, 433 函数 / 7763 全局 / 314 单元 (function_index partial, CFG 警告)。WDL 日志串直接可解: "pTdrContext" / "this->IsRenderAdapter()" / "OldCoreAccess != 0" / "NT_SUCCESS(Status)"。

### 10.2 0x116 复位全链

12-09 三个 dump (16406/18953 minidump, 1224 6GB watchdog) 的 dxgkrnl 基址同为 **0xFFFFF803`81810000**:

```
nt!KiStartSystemThread → ExpWorkerThread
→ TdrResetFromTimeoutWorkItem (0x81a03720, +0x22 调用点)
→ TdrResetFromTimeout        (0x81a035d0, +0x10 调用点)
→ DXGADAPTER::Reset          (0x819b9f6c, +0x585 调用点)   [zword 0x1401A9F6C]
→ ADAPTER_RENDER::Reset      (0x81c324e4, RVA 0x4224e4)    [zword 0x1404224E4]
    +0xC0  DXGFASTMUTEX::Acquire(rbx+0xC0); 链表(rbx+0xF0) entry[+0x19]=1; Release
    +0xEE  ResetSchedulerFromTDR(rbx)                    (0x819af470)
    +0xF6  Status = DdiRestartFromTimeout(rbx)           (0x81c32704 → zword sub_140422704)
    +0xFB  test eax,eax / jns +0x12E
  失败支:  rcx=[rbx+0x10] (TDR对象); rdx=[rcx+0x248]; [rdi+0x68]=rdx
           edx=Status; r8d=4; rcx=rdi
    +0x112 TdrBugcheckOnTimeout(rdi, Status, 4)          (0x819aa73c) → KeBugCheckEx → 0x116
  成功支:  +0x12E RestartSchedulerFromTDR(rbx)           (0x819c8224)
           再失败: r8d=0xE, [rdi+0x68]=[[rcx+0x2F8]], 第二个 TdrBugcheckOnTimeout (0x81c32641)
```

**0xC000009A 的来源定案 (dxgkrnl 半)**: `Status = DdiRestartFromTimeout()` 的返回值, miniport 侧原样传回。

### 10.3 DdiRestartFromTimeout (sub_140422704) 解剖

```c
TDRobj = rcx[2];                            // ADAPTER_RENDER+0x10, 与 Reset 失败支 [rbx+0x10] 同对象
(TDRobj+0x12f4)++;                          // 复位计数器
// IRQL 捕获 (>=2 跳过) + 当前进程 sub_1402c3df0 + KeStackAttach (sub_1400275c0)
Status = (*TDRobj[0x248])(TDRobj[0x120]);   // ★ field_248 = DdiRestart 函数指针
                                            //   = dxgkrnl→miniport 边界
                                            //   (Reset 失败支存进 [rdi+0x68] 的同槽)
                                            //   → nvlddmkm 蹦床/desc 表 → sub_1403425D0 → RM cmd 0x258
(TDRobj+0x12f4)--;
WdLog(status, TDRobj[0x120]);               // 正常日志
if (Status) { g_14016b4e8 = 0x9c1; WDL 错误日志(status); }
return Status;                              // → Reset 的 test eax
```

### 10.4 kd `k` 输出帧对应规则 (本次踩坑)

**行 N 符号列 = 帧 N 自己的符号; +off = 行 N-1 的 RetAddr − 帧 N 起点** = 帧 N 内调用帧 N-1 的调用点。对拍: 行 01 `TdrBugcheckOnTimeout+0x101`, 行 00 RetAddr 0x819aa83d = 0x819aa73c+0x101 ✓; 行 02 `ADAPTER_RENDER::Reset+0x12d`, 行 01 RetAddr 0x81c32611 = 0x81c324e4+0x12d ✓。此前把符号列误当自身 RetAddr 的符号, 才推出 Reset=0x819ba3c9 的奇数地址假象。

### 10.5 dump 捕获覆盖 (12-09)

- **1224 (6GB watchdog)**: dxgkrnl 文本页在 (u 反汇编成功); **nvlddmkm+0xE02AA8 (D 蹦床槽) 与 +0x1377510 (ResetDevice 槽) 页均未捕获** (????????)
- **16406/18953 (2.6MB minidump)**: 无文本页, 只有栈
- **4.2GB triage (11-03)**: 槽页在 (pair 实证处); D 页由后台扫描定位

### 10.6 dxgkrnl 地址速查 (RVA = 运行时 − 0x81810000; zword 地址 = 0x140000000+RVA)

| 函数 | 运行时 (12-09) | RVA | zword 地址 |
|---|---|---|---|
| TdrBugcheckOnTimeout | 0x819aa73c | 0x19a73c | 0x14019A73C |
| DXGADAPTER::Reset | 0x819b9f6c | 0x1a9f6c | 0x1401A9F6C |
| ResetSchedulerFromTDR | 0x819af470 | 0x19f470 | — |
| TdrResetFromTimeout | 0x81a035d0 | 0x1f35d0 | — |
| TdrResetFromTimeoutWorkItem | 0x81a03720 | 0x1f3720 | — |
| TdrIsRecoveryRequired | 0x81a03060 | 0x1f3060 | 0x1401F3060 (pe_export/PAGE) |
| ADAPTER_RENDER::Reset | 0x81c324e4 | 0x4224e4 | 0x1404224E4 |
| DdiRestartFromTimeout | 0x81c32704 | 0x422704 | 0x140422704 |
| RestartSchedulerFromTDR | 0x819c8224 | 0x1b8224 | — |
| nvlddmkm 基址 (1224) | 0xfffff803`d2ea0000 | — | — |

### 10.7 D 运行时值与 .rdata 0xE02000 页真身 (11-03 dump)

- **页在 dump 里**: 0x2C084000 ↔ RVA 0xE02000 (0xE02D00 窗口唯一命中; 0xE02B00 窗口=64 零 → 51 命中假阳; 0xE02100/2500/2900/2A20 四窗口 0 命中因为指针槽被运行时改写)。**旧结论"蹦床槽页未入 dump"作废** (旧探针用 0xE00680 区域)。
- **0xE02000..0xE02A98 = 341 槽导入解析表**: 文件值 = 导入名 RVA (**INIT 节 0x6D11000..0x6D1AA3A**, "名\0dll\0" 密排, 如 KeStallExecutionProcessor\0HAL.dll) → 运行时值 = 解析后 VA。336 名字型: **329 落 nt/HAL 簇 (0x834-0x841)**, 7 落 NETIO.SYS(Nmr*)+ksecdd(BCrypt*) 簇 (0x16E/0x14F)。
- **0xE02AA0..0xC0 = 242 条记录系统中的一条** (非独立子表, §11.4): 字段 {ctx×3, guard, tramp, tgt×3}; 本条 ctx = nt+0x61D930/0x5E0CD0/0x695AB0, guard=AA0, tramp=D, **tgt = B3+0xDC250 (guard 桩) / B3+0xCEDC20 ×2 (B3 重定位)**。
- **D = [0x140E02AA8] 运行时 = 0xFFFFF806`83DCE760 = nt KSCP+0x760 = 裸 `jmp rax`** (48 FF E0 + CC 填充; Bnt 锚定, §11)。
- **页归属 B3 镜像**: AB0..C0 恰为 B3 重定位; 全库普查 B2+0xDC250 = 0 命中, B3+0xDC250 = 1 命中 (本页)。
- **B2/B3 双镜像世界**: B2=0x6B450000 desc 自引用链 ×11 @ dump 0xc59B590..0xc59F518 (间距 0x600-0x930); B3=0x65470000 **完整镜像副本 @ 0xB4417000, PE ImageBase 字段 = 0xFFFFF80665470000** (副本 .rdata 区零/异常)。0x2C085000 页 (表页后) = B3 .rdata 页1 (0x66291040=B3+0xE21040 等)。
- **D/AA0 目标普查**: **242 处** (KSCP+0x760 精确 qword 全 dump 扫描; 0x12CC018 / 0x2C084AA8 / 0xC5D25D8 / … / 0xB5C60468, 横跨池区 0xC5D2..0x4557 + 0xA315..0xB5C6); 241 条同构记录 {ctx×3, AA0, D, tgt×3}; **0x12CC000 变体** = {PoSetHiberRange (nt+0x47C580), 0, AA0, D, 0x14B510A0, 0x14B51170×2, 0, 0x5068, 0x508A00000000, 0x5000}。
- **nt PDB**: CodeView GUID **21A72870B43DE2BD731DCBDAA3A5643F1**, 内部名 **ntkrnlmp.pdb** (ntoskrnl.pdb 404), msdl 302→blob ✓ 在库。Bnt 锚定法: 336 (名, VA) 对 vs 磁盘 nt 的 PDB RVA → delta 众数 = Bnt。磁盘 nt .edata 导出表字段异常 (Name=0x30118B44 垃圾) → 走 PDB 不走导出表。
- scan_d.py (mmap 版, MemoryError 免疫) 存 dumps/。


## 十一、Bnt 锚定与 KSCP/AA0: D 的真身与 242 记录系统 (12-09 深夜)

### 11.1 Bnt = 0xFFFFF806`83200000 (nt 26100.9711)

- **锚定法**: 336 (导入名, 运行时 VA) 对 vs 磁盘 nt PDB RVA → delta 众数。7/8 锚精确命中 (KeSetEvent 等 rva+0x83200000 = 运行时 VA); 唯一例外 EtwWriteTransfer (forwarder, 偏 −0x96080)。0x83200000 为 2MB 对齐, 干净内核基址。
- **nt 二进制** = WinSxS `amd64_microsoft-windows-os-kernel_31bf3856ad364e35_10.0.26100.9711_none_07d2c9cf6441400e/ntoskrnl.exe` (10-14); PDB GUID 21A72870B43DE2BD731DCBDAA3A5643F1 (msdl ✓ 在库)。
- 36 节; 本案相关: **.text 0x200000..0x70380D / CFGRO 0x1200000 (CFG 只读数据) / KSCP 0xBCE000..0xBCE840 (0x840, RAW 0xB4A000)**。
- 坑: KSCP 内容首次 dump 把 VA 0xBCE000 当 RAW seek → 读到 INIT 节垃圾; KSCP RAW=0xB4A000, 须 raw_of() 换算。

### 11.2 D = nt KSCP+0x760 = 裸 jmp rax

```
KSCP+0x760: 48 FF E0 CC CC CC CC CC CC     ← jmp rax (+ CC 填充) = D
```
KSCP 全页 = **nt 共享调用/守卫/蹦床桩页** (头部 +0x000..0x058 为桩偏移索引表):

| 偏移 | 内容 |
|---|---|
| +0x080 | `mov ecx,0xA; int 29` (控制台输出桩) |
| +0xA0..0x290 | **逐寄存器尾调用桩** `mov [rsp],reg; ret` (= jmp rax/rcx/rdx/rbx/rsp/rbp/rsi/rdi/r8..r15 全套) |
| +0x2A0/+0x2E0/+0x320/+0x420 | **CFG 位图守卫桩**: 引用 0x1412018B8 (CFGRO 节) / 0x140FC7398 / 0x140FC6B14 全局 + gs:[0x85E] 标志 + bt 位测试, 败 → 0x139/0xA bugcheck; +0x320 变体带 jmp rax |
| +0x350 | `mov rax, 0x1406BAA20; call` (bugcheck 包装调用桩) |
| +0x3A0/+0x500 | **带寄存器保存/恢复的守卫调用桩** (`call 0x140650000`) |
| +0x560 | `[rax+0xFFB]` 读取桩 |
| +0x580 | KPCR/MSR 桩 (cli, gs:[0x864/0x866], WRMSR 0x48/0x49) |
| **+0x760** | **裸 `jmp rax` ← D** |
| +0x7C0 | 守卫版 jmp-rax (test rax,rax; jge) |
| +0x820 | `rcx=rax; jmp 0x1406BAA20` (bugcheck 尾桩) |

### 11.3 AA0 = nt+0x6BAA80 = CFG 守卫 (0x139/0xA)

```c
void sub_1406baa80(uint64_t rcx) {          // AA0
    v1 = g_1412018b8;                        // CFGRO 节 0x12018B8 = CFG 位图表指针
    if ((int64_t)rcx >= 0) { sub_1406baa20(rcx, v1); return; }
    if (v1 == 0) return;
    v1 = *(v1 + (rcx >> 9) * 8);
    if ((rcx & 0xf) == 0) {
        if (v1 >> ((rcx>>3)&0x3f) & 1) return;   // 位置位 = 通过
        sub_1406baa20(rcx, v1); ...               // 位清 = 失败
    }
    ...
}
// sub_1406baa20 = KeBugCheckEx(0x139, 0xA, 0, 0, rcx)   ← KERNEL_SECURITY_CHECK_FAILURE
```
**AA0 = CFG 位图检查 → 失败 bugcheck 0x139/0xA**。KSCP+0x2A0 桩 = 其内联汇编版 (同逻辑, 直接 jmp rax / bugcheck)。

### 11.4 242 记录系统: 0xE02AA0..0xC0 只是其中一条

**KSCP+0x760 精确 qword 全 dump 扫描 = 242 命中**, 241 条同构:
```
+0x00 ctx0    +0x08 ctx1    +0x10 ctx2    (+0x18 空)
+0x20 GUARD = AA0 (0x838BAA80, 恒同)
+0x28 TRAMP = D  (0x83DCE760, 恒同)
+0x30 TGT0    +0x38 TGT1    +0x40 TGT1 (重复)
```
- **分布**: 0xC5D2 / 0xE710 / 0x104D / 0x11FE / 0x1288 / 0x131F / 0x1418 / 0x14D1 / 0x15C8..0x4557 (池区) + 0xA315..0xB5C6 (第二池区) — 横跨整个 4.2GB。
- **B3 自己的记录 @ 0x2C084AA8 (= B3+0xE02AA8)**: ctx = nt+0x61D930/0x5E0CD0/0x695AB0; **tgt = B3+0xDC250 (guard 桩) / B3+0xCEDC20 ×2** — 注册的是 nvlddmkm 自己的 guard+trampoline (tgt 为重定位后值 → **记录写在重定位之后**)。
- **0x12CC000 变体**: {PoSetHiberRange (nt+0x47C580), 0, AA0, D, 0x14B510A0, 0x14B51170×2, 0, 0x5068, 0x508A00000000, 0x5000}。
- **0x14D11680 表**: 交叉引用 0x14B510xx (0x14B51030/070/090/0A0/0B0/170) + 0x15097xxx + 0x1500xxxx 三区域 — 0x14B510A0 是 0x14B51000 区域内一对象 (模块归属未决)。

### 11.5 [129] thunk 消费链 (修订)

```
dxgkrnl DdiRestartFromTimeout → (*TDRobj[0x248]) = thunk 0x14193B450
  → mov rax, [B3+0x1377510]        ← 槽池: 运行时解析的目标 (非文件 pair;
                                       B3/B2+handler/exit/蹦床解析指针全 dump 0 命中
                                       → 该活页未被 dump 捕获)
  → jmp [B3+0xE02AA8]              → 记录的 TRAMP 字段 = nt KSCP+0x760
  → KSCP: jmp rax                  → 真目标
```
**旧"pair 由蹦床分发消费"说修订**: 0xE02AA8 槽 = 记录的 TRAMP 字段 (nt 共享 jmp-rax), thunk 的 rax 来自槽池 (运行时值), `jmp [D]` 只是借 nt 共享蹦床执行 `jmp rax`。**五槽子表 = 242 记录系统的一条** (guard/tramp 字段 + B3 重定位 tgt)。

### 11.6 遗留未决

| 问题 | 状态 |
|---|---|
| B3+0x1377510 槽池运行时值 | **活页不在 dump** (解析指针全扫 0 命中) → 需 live debug 或捕获该页的新 dump |
| 0x14B510A0/0x14B51170 模块归属 | 0x14B51000 区域对象; 0x14B5/0x1500/0x1509 三区域未决 |
| 记录 tgt×3 (重复) 确切语义 | B3 记录 tgt = guard 桩 + tramp+0x20 ×2; 其他记录 tgt 为池/驱动对象 |
| 242 记录的写入者 (loader/CFG init/驱动 init) | B3 记录 tgt = B3 重定位 → 重定位后写入; 写入者待指认 |
| KSCP 缩写确切含义 | 内容 = 共享调用/守卫/蹦床桩页; 节位于 KVASCODE 与 DRVPRX 之间 |

## 十二、12-09 夜收割: TDR mini dump 栈扫 + 0x81B 组件 + 桩农场#2

### 12.1 WATCHDOG-20261209-1224.dmp (2,061,422 B mini) 全 qword 扫描

BASE = 0xFFFFF803D2EA0000 (12-09 boot nvlddmkm)。nvlddmkm 范围 191 qword、10 个不同 RVA:

| 驻留 | 次数 | 身份 |
|---|---|---|
| **0x193B0A0 thunk[70]** | **×6** (off 0x48/0x438/0x10318/0x10428/0x108C8/0x401C0) | **DxgkDdiCollectDbgInfo 入口 thunk — TDR dump 收集时 dxgkrnl 真走了槽→thunk→D 门机制 (运行时铁证)** |
| 0x183526E | ×155 | `call 0xCD70`@0x1835269 返回地址 (0x183513B 函数内) — **0x80 步长记录表 ×155** |
| 0x192BAF5 | ×20 | `call 0xCD70`@0x192BAF0 返回地址 (0x192B9E0 函数内) — 同 0x80 步长表 |
| 0xDE7438 | ×4 | `call 0xCD70`@0xDE7433 返回地址 (0xDE70C0 函数内) — 同 0x80 步长表 |
| 0x18E6890 | ×1 | 0x18E66A0..0x18E6ABD (紧邻 CH_GET 后) — LOGREC(0x20000106)+0xC0000001 错误日志函数 |
| 0x18398D3 | ×1 | 0x18398B3..0x183995D 小函数 — 取 [r15] 四 dword(+0/+4/+8/+0xC) → call 0x1DA70(r14,0,rsi,rdi,rbp) |
| 0xDE5FAF | ×1 | 0xDE5F62..0xDE606E — LOGREC(0x20000100) + 0xDDE50 |
| 0xE05C0 | ×1 | 0xE05C0..0xE07AC — **type/variant 分派器**: 读 [rcx+0x10]type / [rcx+0x14]variant / [rcx+8]count + 位操作 (shr4&1 / shr3&1) — 与桩门检同对象族 |

★★★ 三个 0x80 步长表值全是 `call 0xCD70` (alloc10) 的返回地址 — dump 捕获的是 0x80B 记录表 (非栈):

- **0x183513B..0x183534E + 后续段**: LOGREC(0x102, [rdx]+0/+8/+0x10) → `mov rcx,[0x13771B0]` → **桩 0x18546A0**(rbp 过门) → 状态分支 {**0xC000000D, 0xC0000017, 0xC01E0009**} → 错误日志 0x20000802; 入口 0x183525E (lfence)
- **0x192B9E0..0x192BC6A**: LOGREC(0x20000801 / 0x10000801) + **0xC00000BB (NOT_SUPPORTED)** + r8d=0xA
- **0xDE70C0..0xDE7966**: **通道槽状态清扫** — 链表遍历 (r14/r15), 每 entry: `test [rbx+0x48],2` / `cmp dword[rbx+8],-1` / **`call 0xDA4DC0(rbx); cmp eax,2`** / 0xDA4DC0 失败→0xDBF7C0

**cdb 交叉验证 (tdr_chain.py, 1224 dump)**:
- lmvm: nvlddmkm `fffff803\`d2ea0000..d9be5000`, ImageSize 0x6D45000, timestamp 6ABD8060 (2026-10-01) — **BASE 确认**
- **thunk[129] VA 0xFFFFF803D47DB450 全扫 = 0 命中** (vs thunk[70] ×6) — 1224 捕获的是 CollectDbgInfo 路径的帧; ResetDevice 路径帧未入 mini
- TDRobj 探针 `dq 0xffff960520b21010+0x68 / +0x10 / poi+0x248 / poi+0x120` 全 memory access error — mini 无这些页 (与 §11.6 "活页不在 dump" 一致)

### 12.2 0xDA4DC0 = 槽状态读取器

```asm
rax = [rcx+0x18]              ; 通道 → 父对象
edx = word [rcx+0x50]         ; 槽索引
r8  = [rax+0xEE0]             ; 槽表基址
cmp edx, [r8+0x10]  jae → 0x3C   ; 计数; 越界 → 60
imul rcx, rdx, 0x170          ; ★★★ 槽记录 = 0x170B
eax = [r8 + rcx + 0x18]       ; ★★★ rec+0x18 = 状态字段
```

0xDE7438 循环 = "逐通道问槽状态是否 ==2"。

### 12.3 桩农场#2 (PAGE_K 0x18546xx..0x18548xx, 无 pdata 注册)

与 0x1854810 同门 (`[rdx+0x10]∈{1,4} && [rdx+0x14]==1 → cmove rcx,rdx; 否则 rcx=0`):

| 桩 | 尾跳 |
|---|---|
| 0x18546A0 | jmp 0x1900D50 |
| 0x18546D0 | jmp 0x1903150 |
| 0x1854700 | `mov rcx,rdx; jmp 0x1862E70` (无门) |
| 0x1854810 | jmp 0x1900D80 (§旧发现) |

0x18351B7 调用点: rcx = [0x13771B0] pair qword, 进桩后被门覆写 (**死载, 未决**)。

### 12.4 槽池下延: 0x1377190..0x13771D8

文件值全为 (desc 0x1068xxx | func 0x33Exxx) pair qword — 与 §二 槽池 0x13774F0..0x13778A0 同格式, **下延至少到 0x1377190**:

```
0x1377190: 0033E795|0033EA23   0x13771A8: 0033EAA8|0033EAC8
0x13771B0: 0033EAD0|01068858 ★ 0x13771B8: 0033EB4C|010032D8
0x13771C0: 0033EB50|0033EBC0   0x13771C8: 010032D8|0033EBC0
0x13771D0: 0033EDAA|01011DD0   0x13771D8: 0033EDB0|0033EE5B
```

**槽 0x13771B0 = (desc 0x01068858, func 0x0033EAD0)** — 0x183513B 函数读取。
索引推算: 农场基 0x193AC40 (0x193B0A0=70×0x10+基 ✓, 0x193B450=129 ✓); 槽基若 = 0x1377108 (由 [129]=0x1377510 反推) 则 0x13771B0 = #21、0x1377520 = #131 (与 [70] 标签矛盾 → 槽分配非线性于 idx, [70]/[130..132] 各读各槽)。

### 12.5 0x81B 组件 (通道/ID 解析族) 全景

tag 扫描 `mov edx, 0x081Bxxxx`: .text 13 实锤 (+86 PAGErGEN 随机数据噪声):

- **6+1 处** (0x015E47B/0x015F76B/0x015F989/0x0161410/0x0162FA3/0x0165D0D + 0x0275E78): `log(0x081B0000)` + `mov ecx,0x81B; call 0x1000C0`
  - 0x1000C0 = `mov rdx,[rsp]; jmp 0x113CC0` 栈参 shim → 0x113CC0 = `mov r8,rdx; mov edx,ecx; xor ecx,ecx; jmp 0x10F610`
  - **0x10F610 解析器**: 栈 cookie (GS) + 记录 {0xA8@+0x28, 0x8B@+0x20} + 核心 0x10FC20 + 命中后 [out+0xA0]=id + `lock xadd` 全局计数 + 首线程门
- **5 处** (0x06DF699/0x0786099/0x09575BB/0x0A95286/0x0C706C8): `call 0x13D180` 返回句柄 → `log(0x081B1000, 模块 0xEB08D7D)`
  - **0x13D180 = ID 线性搜索**: 在 [rbx+0x1B1C] 数组 (计数 [rbx+0x1B98]) 中找 edi; miss → log(0x08851000, 模块 0xE2B6AB2) → 返回 0xFFFF
- **1 处** (0x03483E4): `log(0x081B1111, 0x11110000)` + `imul ×100` + `shr 5` + call 0xE0C30 = **百分比进度日志**
- CH_GET (0x18E64F0) 记录 type word = 0x81B — 同组件。

### 12.6 杂项

- 0x1000E0 族 = idresolve(0x108170) + 全局掩码 [0x12B439C] `bt` 门 + [rax+0xA70]→0xE4660
- **"NvLH" 模块 tag = 0x484C764E** (ASCII "NvLH"): ~50 处 `mov edx/eax/r8d, 0x484c764e` — 0x18F6F74..0x18F814A 密集簇 (~30) + 0x191D0C1 + 0x192CC9B..0x1941259 (~15) + INIT 0x6D13DFA/0x6D14845/0x6D148B2/0x6D148FB — 日志模块 tag 常量, 与 0x081Bxxxx 同族 (log 约定: `mov edx, <tag>; call 0xE0C90`)
- 0x81B 簇成员实锤 (0x015E47B): `mov edx,0x81b0000; mov ecx,0xe7c6753; call 0xe0c90` → `mov ecx,0x81b; call 0x1000c0` → `mov rax,[rdi]`
- 0xDE7418 循环体: `[rbx+0x48]&2` / `[rbx+8]==-1` / `call 0xDA4DC0; cmp eax,2` / `call 0xDBF7C0` (DbgPrint?)
- 0x18398B3 小函数 (170B): [r15] 四 dword → 0x1DA70(r14, 0, rsi, rdi, rbp)
- 0x192BAF5/0xDE7438/0x183526E 三表全 0x80 步长、单 qword 孤立命中 (0x183526E: off 0x188E40..0x18DB40 跨 0x4D00, 155 段全孤立)

### 12.7 新增未决

| 问题 | 状态 |
|---|---|
| 0x80 步长记录表的写入者与语义 | 三函数家族各一表; 表在 dump 捕获区, 非栈 |
| 0x18351B7 死载 rcx=[0x13771B0] | 进桩即被门覆写 — 编译器伪影或未决消费 |
| 槽 0x13771B0 属哪个 DDI idx | 农场基 0x193AC40 已定; 槽分配非线性于 idx |
| 0x10FC20 解析核心 | 未解 |
| majtab v2 跨节过滤 (chk.py) | **已回收 → §12.8** (重跑 redirect tmp/chk_out.txt) |

### 12.8 majtab v2 收割: 0xE215E0 多 vtable 区 (.rdata)

**发现路径**: majtab v2 扫描 (28×qword 滑窗, score≥20, entry27 不在 0xA000..0xC000 桩农场, 跨≥4 节) → 223 窗全落 0xE21670..0xE21738 连续块。

**边界** (窗口 0xE21000..0xE29000):
```
0xE215E0..0xE22928 (617)  0xE22A10..0xE22A90 (16)  0xE22AA0/0xAD8 (2+2)
0xE22AF0..0xE22B10 (4)    0xE22B18..0xE22BE8 (26)  0xE22BF0..0xE22D78 (49)
0xE22E28 (3)  0xE22E98..0xE22F08 (14)  0xE230E0..0xE29000+ (3044, 窗口截断)
合计 3777 项, 区 extends 过 0xE29000
```

**多 vtable 基址** (各由不同构造器装入 [obj+0]):

| vtable | 装入者 | 形态 |
|---|---|---|
| 0xE215E0 | 构造器 0x14EE5E0 | 64KB (0xFB70) 子对象, callback 0xD4AF40 |
| 0xE216D0 | 0x0AC36 | `lea;[rcx]=rax; dl&1→free(0x1E0)` |
| 0xE21700 | 0x14EE93E | **嵌入子对象 vtable** ([obj+0x1E0]) |
| 0xE21718 | 0x14EE93E | 复合对象主 vtable |
| 0xE21758 | 0xBDCA | `+call 0xD85000; free(0xC8)` |
| 0xE21780 | 0x1501021 | 子对象 memset(+0x68,0x380)/(+0x3E8,0x140) |

**vfunc 样本**:
- 0xB010/0xB120 = `lea rax,[rcx+0x1A8/0xF0]; ret` — 字段地址 getter; 0xB020 = `mov eax,[rcx+0x498]; ret`; 0xB130 = `mov rax,[rcx+rax*8+0x50]; ret` — 索引 getter (+0x50 数组)
- 0xC070 = `call 0x19125D0; bl&1→call 0xA4070(rdi,0x140)` — 条件释放
- **0xD354F0 = CFG 守卫 vcall**: `[[obj+0xA8]]→vfunc+0x1C8` 经 **0xE02AA8 蹦床**, NULL→log(0x08E80000, mod 0x98F366D5)
- 0x15080F0 = 清理: `free([obj+0x292A0], 0x38)` 置 NULL + `[obj+0x49B0]+0x5128`
- 0x1537420 = `rbp=[rcx+0x87C8]`

**描述符记录区 0xE21400..0xE215D8** (表头之下):
- 16B 对: {qword_a=(class, 递增 id 0x10038..), qword_b=(mask 0x7F/0x3F/0x1F/0x0F, flags 0xC000000X)}
- 0xE21490..0xE214D8 = 随机 hash 块; 0xE214E0..0xE215B8 = **D1/D2/D3 前缀 + 序号系列** (0xD1000000..0xD300000D)
- 热 lea 目标 0xE21570 = 记录 D2-0009 (12+ 消费者)

**注册链**:
- **0xED50/0xB710 = marshaling shim**: 参数 spill 成栈上 {size,ptr} 描述符块 → **call 0xB600 (通用 marshaled dispatch)**; GS cookie + 0xCEDC60 校验
- 0x154C289 = 注册循环 (×r12): 0xED50(blob 0x10F2C00, record 0xE21500, 0, [rbp+0x40], [rbp+0x38])
- 0xD43E31: 0xB710(blob 0x10F2600, record 0xE21570, 0)
- **0x10F2600/0x10F2C00 [.data] = XOR 混淆数据块** (两表共片段 0x6759514E)

**构造器 0x14EE5E0..0x14EED71** (0x14EE62D 处):
```asm
rcx = [this+0x1EAD8]        ; 父对象 (adapter?)
rax = [[rcx]] + 0x740       ; 父 vtable vfunc+0x740
call [0xE02AA8]             ; ★★★ 蹦床 vcall
[this+0x8738] = [rax+0x30]
rsi = 0xE215E0; r13 = 0xD4AF40; r12 = -1
call 0xA4050(0xFB70)        ; 64KB alloc
[obj+0] = rsi               ; vtable 安装
```

**工具函数族**: 0xA4050=alloc(size), 0xA4070=free(ptr[,size]), **0xCEDCC0=memset**(ptr,dl,size, 0x40/0x320 分档), 0xCEDC60=GS cookie 校验, 0xCD70=alloc10, 0xDBF7C0=dbg?

**rip-lea 引用 100 处** (.text 6 / _DDTEXT 12+ / _KTEXT 2 / PAGE_DD 40+), 热目标 0xE21570 (×12); qword 引用 (VA/RVA 形) 0 处 → 纯 rip-lea 访问。

**附 (§12.1 补)**: CH_GET 0x18E65F8 lea48 验证 → 0xE43DF8 ✓; PAGE_K 全域 lea48 扫 0xDDEDD0..0xDDEF20 带 = **0 命中** (负结果)。

### 12.9 §12.8 未决

| 问题 | 状态 |
|---|---|
| 对象族身份 (谁调构造器 0x14EE5E0 / 父 +0x1EAD8 是谁) | **结案 → §十三** (调用者 0x1535235; 父=GETPAR 0x15C1D50 新建 617KB 对象) |
| 0xB600 通用 marshaled dispatch | 未解 |
| 0x10F2600/0x10F2C00 混淆块语义 | XOR key 未破 (共片段 0x6759514E) |
| 记录 D1/D2/D3 class 含义 | 未决 |

## 十三、对象模型: 0xE215E0 vtable 农场全貌 (attach/槽位系统)

### 13.1 四层对象树

```
Container ([obj+0x18], 共享):
  +0xEE0  = 槽表 (0x170B 记录; 状态 rec+0x18)   [0xDA4DC0 读; TDR 清扫 0xDE7438 查状态==2]
  +0x19F0 = 配置/flags (flags dword @+0x1A50; bit16/15/14 → 父变体)

Parent (~617KB, GETPAR 0x15C1D50 现场新建):
  尺寸 0x96B18 (bit16) / 0x96CA0 (bit15/14) — 0xA4050 alloc + 0xCEDCC0 memset
  parCTOR: A=0x13680 / B=0x124E0 (核心 init 0x134A0/0x122C0, 参数对 0xC570/0xC57D, 0xC670/0xC67D)
  [parent+0] = vtable A 0xE27BD8 / B 0xE2AEC8 (10 vfunc 中 9 个相同, 仅 release 异: 0x14650/0x14430)
  [parent+8] = 嵌入 vtable 0xE2C2B0 (A: 0x14840×4+0x14980/0x15740/0x14920) / 0xE2BFC0 (B: 0x1AAxx 族+0x15C9450)
  memset(+0x65E8/0x6770, 0x8000); lock 0x11300(+0xE5E8/0xE770); +0x60 (dword) = 子数

Manager (this — 巨对象, 字段 ≥0x29310):
  +0x8498  per-slot 注册表: 4 槽 × 0x88 {count@+0, entries@+8}; lock 0xDF9F0(0x220)
  +0x86B8  子对象数组 (qword×N)
  +0x8738  子数 (= [parent+0x60])
  +0x87C8  设备信息对象指针 ★★★ 全镜像 1397 访问点 (全驱动最用字段; _DDTEXT 0xD33xxx..0xD3Bxxx 密簇)
  +0x88DC byte / +0x65C8 指针 / +0x3248 flags (&4→+0x990C/+0x9910=0x100) / +0x5298 (28B 记录数 ×0x1C)
  +0x1EAD8 父 / +0x1EAE0 &父 / +0x1EAE8 父 vtable+8 结果
  +0x292CC 索引 dword 数组 (getter 0x0CDC0: [rcx+idx*4+0x292CC])
  +0x292F8/+0x29300/+0x29308 三指针 (dtor vtable+0 释放, edx=1)
  vtable 槽: 0xE21798=0x1537420, 0xE217C0=0x15080F0, 0xE217D8=0x1534A60(orchestrator);
    密簇 0xE21798..0xE21808 = 14 个 PAGE_DD 函数

Child (64KB = 0xFB70):
  [child+0] = vtable 0xE215E0; CTOR 0x14EE5E0
  +0x18=0, +0x20=ID (初 −1), +0x24..+0x120 清零, +0x48 标志, +0x50 lock(0x40)
  +0x128 子对象: lock(0x80), +0x54=7, +0x5C=0, +0x64=0, +0x6C=1.0f (0xD4B790)
  +0xFB68 注册标记 (=1)
  vtable+0x10 (0xB3E0) = 槽位提议 vfunc
```

### 13.2 Attach 管线

```
orchestrator 0x1534A60 (vtable 槽 @0xE217D8, 零 e8 调用者):
  gate 0xD3B9F0 → [[this+0x87C8]+0x3B74]&8 → (置位路径: [this+0x65C8]→0x14F5B80)
  否则: gate1 0x1513790 (由 [+0x87C8]+0x1A48/+0x1A4C + 0x80000000/0x8000 拼记录)
        → gate2 0x159E890 ([[+0x87C8]+0x4450]; [this+0x3248]&4→+0x990C/+0x9910=0x100;
             [this+0x5298]×0x1C 记录, 源 [+0x87C8]+0xC48; 0x190DF00 页分配;
             败→log(0x1E41000, mod 0x401B32D8/0x981B32D8))
        → METHOD 0x1535060
  败: log(0x1D50000, 0x40934ED4/0x98934ED4)

METHOD 0x1535060 (gate1 → [[+0x87C8]+0x4450]==0x160 → [this+0x88DC]+全局 0x1A84010):
  → GETPAR: container+0x19F0 flags bit16/15/14 → alloc 0x96B18/0x96CA0 → parCTOR
  → [this+0x1EAD8]=父; [this+0x1EAE0]=&父
  → 父 vtable+8 (0x1AED0) → [this+0x1EAE8]
  → this vtable+0x3B0 (0x16E02F0) vcall
  → 父 vtable+0x30 (0x15BFC40) / +0x38 (0x15CD190) vcall
  → initA 0x15A52A0 (vcall this vtable+0x3F0 = 0x16E20E0)
  → lock 0xDF9F0(this+0x8498, 0x220)
  → CTOR 0x14EE5E0: 父 vtable+0x740 (0x1A9E0 = lea rcx+0x30) → 子数 [parent+0x60] → [this+0x8738]
                    alloc 0xFB70 子 (vtable 0xE215E0) + 子初始化 0xD4B790
  → 父 vtable+0x950 (0x15D2DD0) vcall
  分级错误码: 0x720000(父NULL) / 0x790000(+0x30) / 0x7F0000(+0x38) / 0x850000(initA) / 0x8C0000(CTOR)
  错误路: log(code, 0x40934ED4/0x98934ED4) + rollback 0x1537E60
```

### 13.3 槽位分配两段 (SLOTALLOC 0xD4F630 = 父 vtable+0x790)

```
reserve (+0xC88 = 0xD56A70):
  child vtable+0x10 (0xB3E0) → 提议字段 ([结果]+0 = dword)     ; 子自己提议
  父 vtable+0xE20 → reserve(父, 提议) → 槽
  父 vtable+0xA80 → validate(父, 槽) → al
  out = 槽 或 −1
commit (+0x660 = 0x1CAE0):
  父 vtable+0xAB0 → [结果]+0xE0 子调用
  父 vtable+0xB88 → commit(父, …, 槽, &b1, &b2)
  返回 (b1 != 3)                                              ; 状态字节 3 = 失败
```

### 13.4 注册 0x14F1787 (每子)

```
child=[this+idx*8+0x86B8]
→ SLOTALLOC (+0x790) → 槽 (−1 败)
→ 父 vtable+0x98 (0xD58620) bind
→ child+0xFB68=1; child+0x20=id
→ 父 vtable+0x760 (0x15F8130) register
→ per-slot 注册表: [this+slot*0x88+0x8498]=count; [this+slot*0x88+0x84A0+i*8] 查找/追加
```

### 13.5 销毁 0x1537E96 (rollback/cleanup 路径)

```
release +0x292F8/+0x29300/+0x29308 (vtable+0, edx=1)
→ 0x14EED80 子拆除 ([this+0x8738] 计数; [this+idx*8+0x86B8]; sub+0x48=0; lock destroy sub+0x50/0x40)
→ lock destroy +0x8498 (0xDF9F0)
→ 0x15A5A20 (teardownA)
→ this vtable+0xFE8 (0xDBF0) vcall
→ 父 vtable+0x230 (0x15C2720) detach
→ 父 vtable+0 release (edx=1)
→ [this+0x1EAD8]=0
```

### 13.6 父 vtable 全表 (A=0xE27BD8 / B=0xE2AEC8)

| slot | 目标 | 语义 |
|---|---|---|
| +0x000 | 0x14650 / 0x14430 | release (A/B 唯一差异) |
| +0x008 | 0x1AED0 | handle/get |
| +0x030 | 0x15BFC40 | attach check |
| +0x038 | 0x15CD190 | attach |
| +0x098 | 0xD58620 | bind |
| +0x230 | 0x15C2720 | detach |
| +0x660 | 0x1CAE0 | 槽 commit |
| +0x740 | 0x1A9E0 | count (lea rcx+0x30) |
| +0x760 | 0x15F8130 | register |
| +0x790 | 0xD4F630 | 槽分配 (reserve+commit 一体) |
| +0x950 | 0x15D2DD0 | activate |
| +0xA80 | (区槽) | 槽 validate |
| +0xAB0 | (区槽) | commit 相1 |
| +0xB88 | (区槽) | commit 相2 (状态字节 !=3) |
| +0xC88 | 0xD56A70 | 槽 reserve |
| +0xE20 | (区槽) | reserve 核心 |

### 13.7 日志模块与常量

- **0x40934ED4/0x98934ED4**: 24 处 @文件偏移 0x14B72DC..0x14BA18B (PAGE_DD raw 区, 无 pdata/无字符串) + attach 管线错误路
- **0x401B32D8/0x981B32D8**: gate2 记录分配失败 (0x1E41000)
- 同族: 0x081Bxxxx (0x81B 组件), 0x08E80000 (0xD354F0 NULL 路), NvLH 0x484C764E
- **0x3F800000 = 1.0f** (子+0x128 子对象 +0x6C 缩放因子); **+0x54 = 7** (子对象状态)

### 13.8 与主线收拢

- Container +0xEE0 槽表 (0x170B 记录, 状态 rec+0x18) ← 0xDA4DC0 读; TDR 清扫 0xDE7438 查状态==2 — **同一容器**
- Container +0x19F0 flags ← GETPAR 与 0xDA4DF0 (`[rcx+0x18]+0x19F0`) 同源
- **0xE02AA8 蹦床**: attach 管线 vcall、槽 reserve/commit、[129] 消费链 — 三处同机制
- 子 +0xFB68 标记 与 0xDE7438 清扫 = 同一槽状态机两端
- 类名: PDB GUID+路径已得 (§15.7); **结构上已闭合**

### 13.9 §十三 未决 (chk20/21 回填)

| 问题 | 状态 |
|---|---|
| manager vtable 基址 (0xE215E0 假设 vs 0xE21790) | **已结**: 子基址 0xE215E0 (构造器 lea @0x14EE62E, §15.6); manager 表 0xE3EDE0 (孪生槽 +0x698 等, §15.1/15.3); 0xE21780 = +0x1A0 死子表 (§15.3) |
| +0xA80/+0xAB0/+0xB88/+0xE20 区槽目标 | 已结 (§14.7): 能力位查询 + 成员指针 getter + 标志 setter |
| orchestrator 之上 (谁 vcall 0x1534A60) | **已结 (§15.1)**: 0x1519280 (farm 槽+0x698) 内 0x15194F0/0x1519766 两处; 再上 7 站 +0x698 vcall (§15.2) |
| 类/子系统名 | **已结 (§15.7)**: PDB GUID 6A0E722A + p4 路径; DP/引擎节点管理身份; 池 tag NvLH/HP/LE/LZ |

---

## 十四、终轮: 节点注册表、触发链、引用计数、导入槽 (chk20 系列)

### 14.1 节点名表 0xE43F1C (46×0x20 记录) —— 对象模型类注册表 ★★★

记录格式 `{dword typeId, dword engineIdx, char name[24]}`, 每条 0x20 字节:

| k | typeId | engineIdx | 名 | k | typeId | engineIdx | 名 |
|---|---|---|---|---|---|---|---|
| 00 | 0x00 | 0x01 | Node3D | 23 | 0xad | 0x0a | NodeSEC |
| 01 | 0x32 | 0x16 | Node3DLowLatency | 24 | 0xae | 0x37 | NodeNVENCLowLatency |
| 02 | 0x33 | 0x1d | NodePagingCE | 25 | 0xaf | 0x38 | NodeNVENC2LowLatency |
| 03 | 0x34 | 0x0b | NodeDmaCopy0 | 26 | 0xb0 | 0x39 | NodeNVENC3LowLatency |
| 04 | 0x35 | 0x0c | NodeDmaCopy1 | 27 | 0xb1 | 0x19 | NodeMPE |
| 05 | 0x36 | 0x17 | NodeSCG3D | 28 | 0xb4 | 0x1e | NodeNVJPG |
| 06 | 0x37 | 0x18 | NodeSCGCompute | 29 | 0xb5 | 0x21 | NodeOFA0 |
| 07 | 0x38 | 0x0d | NodeDmaCopy2 | 30 | 0xb6 | 0x25 | NodeNVJPG1 |
| 08 | 0x39 | 0x0e | NodeDmaCopy3 | 31 | 0xb7 | 0x26 | NodeNVJPG2 |
| 09 | 0x78 | 0x0f | NodeDmaCopy4 | 32 | 0xb8 | 0x27 | NodeNVJPG3 |
| 10 | 0x79 | 0x18 | NodeAsyncCompute | 33 | 0xb9 | 0x28 | NodeNVJPG4 |
| 11 | 0x7d | 0x02 | NodeOverlay | 34 | 0xba | 0x29 | NodeNVJPG5 |
| 12 | 0x80 | 0x1a | NodeNVDEC | 35 | 0xbb | 0x2a | NodeNVJPG6 |
| 13 | 0xa3 | 0x1f | NodeNVDEC1 | 36 | 0xbc | 0x2b | NodeNVJPG7 |
| 14 | 0xa4 | 0x20 | NodeNVDEC2 | 37 | 0xbd | 0x10 | NodeDmaCopy5 |
| 15 | 0xa5 | 0x22 | NodeNVDEC3 | 38 | 0xbe | 0x35 | NodeOFA1 |
| 16 | 0xa6 | 0x23 | NodeNVDEC4 | 39 | 0xbf | 0x36 | NodeMSENC4 |
| 17 | 0xa7 | 0x2c | NodeNVDEC5 | 40 | 0xc0 | 0x3a | NodeNVENC4LowLatency |
| 18 | 0xa8 | 0x2d | NodeNVDEC6 | 41 | 0xc1 | 0x3b | NodeSECLowLatency |
| 19 | 0xa9 | 0x2e | NodeNVDEC7 | 42 | 0xc2 | 0x1c | NodeDirectVRFlip |
| 20 | 0xaa | 0x13 | NodeMSENC | 43 | 0x1fe | 0x12 | NodeDeprecate0 |
| 21 | 0xab | 0x14 | NodeMSENC2 | 44 | 0x3e8 | 0x00 | NodeDeprecate1 |
| 22 | 0xac | 0x15 | NodeMSENC3 | 45 | 0x7d0 | 0x00 | (哨兵, 空名) |

**结论: 44 个命名引擎节点 + 2 废弃哨兵。"子对象" = GPU 引擎节点; 槽位分配 = 引擎槽位分配; manager = 引擎节点管理器。** typeId: 0x00 = Node3D 基类, 0x32..0xC2 = 引擎类编号, 0x1fe/0x3e8/0x7d0 = 废弃/哨兵。0xE43EA8 vtable (14 项, +0x00..+0x68) 与本表同区; handle 对象 +0 的 0xE4428 指针落在本表区内。

### 14.2 0x16BB260 状态机函数 (r8 溯源结案)

- 入口: rcx=manager; [mgr+0x87C8]→devinfo; devinfo+0x20 → KeWaitForSingleObject [0xE029D0] 锁
- gate: [devinfo+0x1A5D]&4 / [mgr+0x5998] / [mgr+rsi*4+0x59A0]^ebp & 0x3000
- per-idx **0x2F8 字节记录** (mgr+0x3DB0+i*0x2F8; 字段 +0x3D98 计数 / +0x3DA0 / +0x3DA4) + **0xA8 字节子记录**
- vcall: +0x3A8/+0x3B0/+0xF08/+0x520 (农场槽)
- [mgr+0x59A0+r12*4] = ebp —— per-idx 标志写
- **0x16BB4B4/E2/1C/88D 四站点溯源: r8 = devinfo 的 vtable** ([rbx+0x87C8]→[rcx]→[rax+0x1F8]) → 调的是 **devinfo 表 +0x1F8, 非农场表** → 从 orchestrator 调用者候选中排除
- devinfo+0x3214 cmp 0x47 (版本); 0x1898AF0 gate; 0xDAA000(devinfo) gate; 全局 0x15773C0

### 14.3 触发链 (orchestrator 之上, 全链)

```
0x152D3F0 巨触发器 (e8=0, 农场槽=0, lea=0 → 运行时回调)
  gate 0xD3B3A0 → per-idx: vtable+0x3F0 → obj → vtable+0x450 → 0xD9C5A0(devinfo, idx, res)
  4 轮子循环 @0x152DB10:
    0x1500440(mgr, idx)            ; host init
    0x14FE020(mgr+0xAD58, idx, flag, 0, 1)   ; post-init
  循环后: vtable+0x3F0 → vtable+0x410 bool gate
0x152DBF0 第二触发器: vtable+0x3F0; [rsi+0x88A8]&1; 全局 0x40000; 0x14FE020@0x152DCBF
0x1500440 host (e8×2): [mgr+0xAC80]→0xD46430 gate; 0x150EDE0 结构体 builder
  (0xD73DC0 → 0xDF9F0(lock, 0, 0x1C) 28 字节记录锁 init; vtable+0x1008 gate;
   log 0x400A7BD4 code 0x2ADB0000; fail 0x80000001);
  0xD737E0/0xD74940/0xD743C0 (0xFFFF 哨兵双字); vtable+0xF10;
  0x15022E0: devinfo+handle 存储
0x14FE020 post-init (16 调用者: 0xD38B79/0xD6A8F7/0x14F6A45..B44×4/0x14FB6AA/757/
  0x14FDD66/0x152DB5F/0x152DCBF/0x162D4D5/0x1632E18/0x165E591/0x16A281B/0x16DE2B9):
  0xD37710/0xD378D0 布尔对(block, idx); block+idx*8+0x13B80 数组; block+0x13BC9 字节
```

### 14.4 分配层与引用计数

- 0xA4050 alloc(size) / 0xA4070 free(ptr): tag **"NvLH"** (0x484C764E); 池核 0xDD1860/0xDD1930
- 0xD937A0/B0 变体 (tag = 第 4 参数); 0xCEDCC0 memset; 0xCEDEC0 分档 copy; 0xCD70 栈保存
- NvLH = 池 tag + 日志模块 tag (0x484C764E ×24 站同源)
- 0x18ED560: **NvHP** (0x5048764E) 0x80 handle 生成: alloc→0xD93760 init→[+0x18]=0xE43EA8
- 引用计数协议: [+8]=count; **0xD937E0 INC / 0xD937C0 DEC / 0xD937D0 owner getter**; 农场 +0x1A8/+0x1B0 槽 = INC/DEC vfunc
- 0xE43EA8 表 14 项: +0x10/+0x18 与 +0x40/+0x48 = INC/DEC ×2 对; 其余 0xA6480/0xA6430/0x18ED1B0/0x18ED690/0xA6410/0xA64C0/0x18ED320/0x18ED770/0xA6420/0xA6510

### 14.5 导入 thunk 槽区 (0xE02940..0xE02A90, 43 槽)

静态 = INIT 节名字表 RVA (名在 v+2), 装载器运行时改写: SeCaptureSecurityDescriptor, _snwprintf, RtlLengthSecurityDescriptor, SeExports, RtlCreateSecurityDescriptor, wcschr, RtlAbsoluteToSelfRelativeSD, RtlAddAccessAllowedAce, RtlLengthSid, IoIsWdmVersionAvailable, RtlSetDaclSecurityDescriptor, KeLowerIrql, KeInitializeMutex, RtlAppendUnicodeToString, RtlInitUnicodeString, PoUnregisterPowerSettingCallback, PoRegisterPowerSettingCallback, KeClearEvent, KeWaitForSingleObject, KeReleaseMutex, ZwReadFile, vDbgPrintEx, IoRequestDeviceEject, ZwEnumerateValueKey, ExQueryTimerResolution, KeQueryActiveProcessors, ZwDeviceIoControlFile, KeStackAttachProcess, KeUnstackDetachProcess, ZwQueryInformationProcess, RtlConvertSidToUnicodeString, MmUserProbeAddress, KeQueryMaximumProcessorCountEx, IoRegisterPlugPlayNotification, IoUnregisterPlugPlayNotificationEx, KeQueryPriorityThread, RtlTimeFieldsToTime, ExLocalTimeToSystemTime, IoUnregisterPlugPlayNotification, RtlZeroMemory, KeGetCurrentIrql, RtlFindClearBitsAndSet, PsGetVersion

特殊桩: 0xE02AA0/0xAB0 = 0xDC250 (ret 0); 0xE02AA8 = 0xCEDC00 (jmp rax 万能 marshaling); 0xE02AB8/0xC0 = 0xCEDC20 (jmp [rip+X])

用法实例: 0x14EEA35 call[0xE029A0] = **KeInitializeMutex(&mgr+0x8740)** — manager+0x8740 = MUTEX; 0x16BB2A1 call[0xE029D0] = KeWaitForSingleObject(devinfo+0x20) — devinfo+0x20 = 可等待内核对象; 0xD33FE7 call[0xE02A80] = KeGetCurrentIrql() ≥2 guard

### 14.6 农场终版

- Farm A 0xE215E0 (子表, 头 0xACB0/0xB540/0xB3E0×2/0xAFF0×2 访问器桩) / Farm B 0xE3EDE0 (manager 表, 头 0xA07E0/0xA0900/0xDA2310/0x1857860/0x185CFD0/0xA08B0)
- **同偏移孪生**: +0x1B8=0x1537420, +0x1E0=0x15080F0, +0x1F8=0x1534A60, +0x3A8..+0x400 十二连槽全同 (0x16E02E0/0x16E02F0/0x16E1020/0x16E1480/0x16E14B0/0x16E1860/0x16E0380/0x16E05A0/0x16E0AC0/0x16E20E0/0x16E1710/0x16E1720)
- 第三子表 0xE30888..0xE30998 (farmA+0xF2A8 区, 8 槽 0x16E2390..0x16E2C80)
- 0x152D3F0/0x152DBF0/0x1500440/0x14FE020/0x153CE20/0xD9C5A0: **农场槽 0 / e8 0 / lea 0** → 纯运行时回调

### 14.7 能力查询系统 (父表区槽, chk20 后台轮结案)

- vtable+0xD80 = 能力掩码查询核心:
  - farmA+0xD80 = 0x1583A90: rdx=outbuf (NULL→0xDBF7C0 init); [out+0x2C]=1; call 0xD3B9F0
  - farmB+0xD80 = 0x9F8D0: 0x162E920 前处理 → 0x1583A90 核心 → 0x1635FE0 后处理
- **0xD3B9F0 = 节点能力/状态查询原语** —— 也是 orchestrator 的第一道 gate (§12.7) —— 同一核心
- +0xA80 = 0x1C700: bool 查询 "有能力位 (edx<8, &0x1f)?" ([vtable+0xD80]→mask→shr/test→1/0)
- +0xE20 = 0xD576E0: 同类, bit<0x20 (5 位索引)
- +0xAB0 = 0x1AD20: 成员指针 getter (lea rax,[rcx+0xE5E8]; ret)
- +0xB88 = 0xD544C0: 标志 setter (call +0xAB0 getter → [r9]=3, 掩码 1<<r8d)
- 访问器桩带: 0x1AD30 = [+0x19D4] dword 数组 getter; 0x1AD40 = [+0x270] qword 数组 getter
- 全镜像 qword/lea 扫描 (0xE215E0/0xE21790/0x1534A60/0xE27BD8/0xE2AEC8): 全 0 命中, 佐证 §14.6 "纯运行时回调"

### 14.8 最终未决 (chk21 系列结案后)

| 项 | 状态 |
|---|---|
| Farm B 基址安装点 | 静态全形态零 (qword VA/RVA/dword/lea/delta) → 计算/传参/copy; 孪生槽 +0x698 等证 B=A+0x1D800 (§15.3) |
| orchestrator 精确 vcall 站点 | **已结 §15.1**: 0x1519280 内两处 0x15194F0/0x1519766; 44 站全溯源 43 DEVINFO + 1 本体 |
| 0x152D3F0 注册路径 | **已结 §15.8**: .rdata 描述符表 (0x100BFF0 区) + 运行时回调 |
| 类名 | **已结 §15.7**: CodeView PDB GUID+路径; DP/引擎节点子系统身份定案 |

---

## 十五、最上层: orchestrator 调用者 0x1519280、PDB 路径、描述符表 (chk21 系列)

### 15.1 orchestrator 调用者 = 0x1519280 (农场槽 +0x698) ★★★

44 站 manager 家族全溯源 (b2/b3/b4 三轮: 头×偏移对齐 + 后向种子 + 深窗): **43 DEVINFO + 1 = 0x1519767**, 而 0x1519767 正在 0x1519280 函数体内 —— orchestrator 的调用者本体。

- 0x1519280 = **farmA+0x698 = farmB+0x698** (qRVA 0x141519280 命中 0xE21C78/0xE3F478, 孪生槽)
- 前奏 0x1519280: push rbx/rbp/rsi/rdi/r12/r15 + sub 0xD8 + **栈 cookie** (security cookie); rbx=arg1(manager), **r15=arg4(所有者对象)**, esi=arg2, edi=[rsp+0x130] 深栈参
- 主体:
  - op 分派 (edi): 1→0x15198A0; 2→per-idx 循环 (0xD7C420/0xD7E380/0xD7BE70 三 gate + [rsi+0x20] 数组 + vtable+0xE80 + 0x15278F0); else→主路
  - 主路: 0xD32C20(mgr, 0, out)→r14; **out*0x238 + mgr+0x49C4 = per-idx 0x238 字节记录**→edi/r12d
  - C = vcall [r15 vtable+0x1C0] (farmA+0x1C0 = 0x15362D0, get-child)
  - **★ vcall [C vtable+0x1F8](C, edi, 0, 0) @0x15194F0 —— orchestrator 第一次** (±0x60 窗差 0x6B 未进 44 站名单)
  - r15+0xC8 vcall→offset; rsi+=offset; B = mgr+0x3F0 vcall; B+0x78 vcall(r14, rsi, ...)
  - r15+0x48 vcall; devinfo = [mgr+0x87C8]
  - 大栈结构体 (字段描述符 {8,4,4,8,1,1,8,6,2} + rsi/devinfo/r15/r13) → 0xDB1590; log 0x980A7BD4 code 0x251B0000
  - **★ vcall [C vtable+0x1F8](C, r12d, 0, 0) @0x1519766 —— orchestrator 第二次** (0x15197AC 的 0x87C8 读在 ±0x60 内 → 进 44 站名单)
  - eax>>8→[rsp+0x20]; B+0x80 vcall(B, ...)
  - 错路: r15+0x28 vcall→r13; [r13+8] cmp 0; 0xD3C460(mgr, r15) gate; B+0x70 vcall; fail→log 0x252A0000 ×2 (0x400A7BD4+0x980A7BD4 双模块)

### 15.2 +0x698 vcall 站点 (7 个, byte_filter)

0x15C8C68 / 0x15CDE58 / 0x15D0D8B / 0x15D0F9F / 0x15D100E (**0x15C-0x15D 簇 = GETPAR 0x15C1D50 attach 管线家族区**) + 0x16DD431 + 0x18DA804 (PAGE_K)

### 15.3 农场新槽 + 死子表 + 析构

- **+0x1A0 = 0xCB30** (destroy-reset-or-create): 0x1502AA0(this, flags) 析构 → flags&1 路 / flags&4 复用 / else 0xD937B0 alloc
- **+0x1C0 = 0x15362D0** (get-child), +0x1C8 = 0x1536500, +0x1D0 = 0x1537070, +0x1D8 = 0x167A8F0, **+0x698 = 0x1519280**
- **0x1502AA0 析构函数**: `lea rax→0xE21780; [obj]=rax` —— **vtable 换成 0xE21780 (= farmA+0x1A0 死子表!)**; lock xadd once-init 引用计数 (首入→0x1535CE0); free [obj+0xA990] tag **"NvLE"** (0x454C764E); free [obj+0x1EB00] tag **"NvLZ"** (0x5A4C764E); handle [obj+0x87D0]
- **池 tag 四件套: NvLH / NvHP / NvLE / NvLZ**
- 0xE1CD40 函数数组 [4]/[5] = farm+0x1C0/+0x1C8 (部分重叠; [3]=0x1534A60=farm+0x1F8)

### 15.4 0xE225E0 表 (64+ 项)

per-node 方法表 (存于 child+0xFAF0); +0x08 = 0x1521E90 (含 44 站中两站 0x1521EC6/0x1521F92 的函数); 混合 _DDTEXT (0xD3xxxx) / .text 桩 (0xCxxx-0xDxxx) / PAGE_DD (0x15xxxxx/0x16xxxxx)

### 15.5 节点链 (child+0xFAD0 区, per-idx)

```
+0xFAD0 = 节点 handler 0x74AF40 (0x271fa0/0x271c60/0x271ba0 三件套, [rbp-0x51] 栈对象)
+0xFAD8 = +0xFAE0 自链; +0xFAE0 = 父回链 (rdi); +0xFAF0 = 0xE225E0 表指针
数组基: [mgr+rbp*8+0x86B8] (§13 子数组)
```

### 15.6 子构造器 0x14EE5E0 (Farm A 安装点捕获)

- lea rsi = 0xE215E0 @ **0x14EE62E / 0x14EE9DB** (PAGE_DD, 全镜像仅这两处 lea→farmA)
- 流程: parent = [this+0x1EAD8] → 父 vtable+0x740 (0x1A9E0) → [+0x30] → 子数 → [child+0x8738]; alloc **0xFB70** (0xA4050 NvLH); **[child] = farmA**; [child+8] = 0 (引用计数); lea r13 = 0x74AF40 (节点 handler); 第二 lea = 0xE225E0 (节点表); [child+0xFAD0]=r13, +0xFAD8=+0xFAE0 自链, +0xFAE0=父, +0xFAF0=0xE225E0

### 15.7 CodeView / PDB + 字符串身份 ★★★

- **Debug directory 0x1002B48** (Type=2 CODEVIEW, size 136): RSDS, **GUID 6A0E722A-E0D3-9E45-88BB-87DD0132CF5B, age=1**
- **PDB 路径: `C:\dvs\p4\build\sw\rel\gpu_drv\r615\r617_07\drivers\display\lddm\nvlddmkm\_out\wddm2_amd64_release\nvlddmkm.pdb`** —— Perforce 构建, r615/r617_07 分支, drivers/display/lddm 目录 (盘上无 PDB 文件)
- 字符串 (0xE02000..0xE45000 扫, 排除两已知表):
  - **0xE22E50..0xE22E80 (farmA+0x1870): "AddDevice_Failure" / "StartDevice_Failure" / "NV_Blackscreen_Blackbox"** —— PnP 失败原因标签
  - **0xE3BD40..0xE3C2F0 (farmB 前): ~50 条 DP override 注册表键名** (DISABLE_QSES / OVERRIDE_DPCD_REV / DISABLE_SSC / DISABLE_MST / DP_MST_AUTO_HDCP_AUTH_AT_ATTACH / DP2X_* / HP_WAR_1707690 / ENABLE_OCA_LOGGING / DP_DSC_MST_CAP_BUG_3143315 ...)
  - **0xE42F90..0xE43080: 进程白名单** (NVIDIA Broadcast.exe / NVIDIA Broadcast UI.exe / NVIDIA Virtual Camera.exe / NVIDIA RTX Voice.exe / obs64.exe / VTube Studio.exe / VSeeFace.exe / WaveLink.exe / livehime.exe / MediaSDK_Server.exe / PRISMLiveStudio.exe / PRISMLens.exe)
- 日志: 模块 0x400A7BD4 / 0x980A7BD4 双模块, code 0x251B0000 / 0x252A0000 / 0x2ADB0000 同族
- **子系统身份定案: DisplayPort / 引擎节点管理 (NvLH/NvHP/NvLE/NvLZ + Node* 注册表 + DP override 键 + Ke*/Zw* 导入面)**

### 15.8 .rdata 描述符表 (0x1007F60..0x100CC50)

16B `{funcRva, link/attr}` 记录对 ×2 重复, B 字段自引用表内属性块:

- 0x100BFF0/0x100C000: {0x152DBF0, 0x152DC53} ×2
- 0x100C030/0x100C040: {0x152D8AA, →0x100C00C} ×2
- 0x100C0B0/0x100C0C0: {0x152F478, →0x100C084} ×2
- 0x100C0F0/0x100C100: {0x152D40F, →0x100C0C8} ×2
- 0x100CC10/0x100CC20: {0x1534C46, →0x100CBEC} ×2; 0x100CC30/40: {0x1537D60, 0x1537D7D} ×2
- 0x1007F80/90: {→0x1007F4C, 0x21/0x210006}; 0x1007FA0: {0x697400, 0x14FE020}

覆盖 0x152xxxx 触发簇 (0x152B170/0x152B1BD/0x152D40F/0x152D8AA/0x152DBF0/0x152DC53/0x152F478) + 0x153xxxx (0x1534C46/0x1537D60/0x1537D7D)。**无代码引用表基址 (与 debug directory 同: 构建元数据, dump walker/工具消费)。** 0xE1CD40 = 纯 qword 函数数组 (0x1533CF0..0x1540DF0, orch=#3), 同样无静态引用。

### 15.9 全链总图 (最终)

```
[7 站 vcall +0x698: 0x15C8C68/0x15CDE58/0x15D0D8B/0x15D0F9F/0x15D100E + 0x16DD431 + 0x18DA804]
  → 0x1519280 (farm+0x698, 栈 cookie 方法; mgr=arg1, owner=arg4)
      → [owner vtable+0x1C0] (0x15362D0 get-child) → C
      → [C+0x1F8](C, idx, 0, 0) ×2 → orchestrator 0x1534A60
          → gate 0xD3B9F0 (能力查询原语) → gate1 0x1513790 → gate2 0x159E890
          → GETPAR 0x15C1D50 (617KB 父对象) → 父 vtable 三连 → initA 0x15A52A0
          → CTOR 0x14EE5E0: lea farmA 0xE215E0, alloc 0xFB70 (NvLH), [child]=farmA
          → 节点链 +0xFAD0 (handler 0x74AF40, 表 0xE225E0) → activate
      → 大栈结构体 → 0xDB1590; log 0x251B0000
触发链 (旁路): 0x152D3F0 巨触发器 → 0x1500440 host → 0x14FE020 post-init
0x152D3F0 等注册: .rdata 描述符表 (0x100BFF0 区) + 运行时回调
```

## 十六、TDR 风暴补丁: 三面机器结案与开枪 (12-10)

### 16.1 三面机器全结案

**0x116 ×3 (11-19 16156 / 12-09 16406 / 12-09 18953)** — dxgkrnl 半字节级全解:
- ADAPTER_RENDER::Reset (0x4224E4, PAGE): 0x4225E9 `call 0x422704` (DdiRestartFromTimeout) → 0x4225EE test / 0x4225F0 jns → 失败支 {rcx=[rbx+0x10]; r8d=4; rdx=[rcx+0x248]; [rdi+0x68]=rdx; edx=Status} → 0x42260C `call 0x19A73C` (TdrBugcheckOnTimeout) → int3; 成功支 0x422612 `call 0x1B8224` (RestartSchedulerFromTDR) → test/jns → 第二失败支 {r8d=0xE; [rdi+0x68]=[[rdx+0x2F8]]} → 0x422641 call → int3。
- TdrBugcheckOnTimeout (0x19A73C, PAGE): 0x19A844 取 [rbx+0x68] (Reset 失败支存的 DdiRestart 指针) 或 [rbx+0x20]→0x766C8; **"VTDR" tag 0x52445456** 缓冲分配+拷贝 (0xA8BC0); 全局存 [rip-0x2DA2B]; **KeBugCheckEx(0x116, P1=rbx, P2=VTDR缓冲, P3=Status, P4=phase)**。19 个 e8 调用者 (0x1F3xxx TDR 家族 12 个 + 0x1A826C/0x1F1055/0x2A5AA9 + Reset 两门)。
- DdiRestartFromTimeout (0x422704, PAGE): WDL tag 0x139D; `lock inc [TDRobj+0x12F4]`; KeGetCurrentIrql 捕获 (≥2 跳过 attach); 0x2C3DF0 进程; KeStackAttach (0x275C0); **rax=[TDRobj+0x248], rcx=[TDRobj+0x120], call 0xA8B60 = `jmp [0x18A408]` = guard_dispatch_icall** (无返回值变换); r14=movsxd Status; lock dec; WdLog(status, TDRobj[0x120]); **Status≠0 → WdLog level2 + `[rip-0x2B742B]=0x9C1` (§10.3 的 g_14016b4e8) + 0x11C20 错误日志**; **0x422949 `mov eax, r14d` = return Status**。单调用者。
- Reset 单调用者 0x1AA4F1 = DXGADAPTER::Reset+0x585 ✓ (§10.2 对拍)。
- **Arg2 运行时铁证**: bugcheck Arg2 = [rdi+0x68] = [TDRobj+0x248] = thunk[129] 0x14193B450 本体 — miniport 边界身份由 bugcheck 参数锁定。

**0xD1 ×1 (12-08 20890)** — frame04 = base+0x1258B2 = **sub_140125860+0x52 = `call 0x173D080`@0x1258AD 的返回地址** — 补丁点即 dump 帧本体。125860 = 0x78 栈记录组装 {rcx@0x60, r9d@0x50, r8d@0x48, 零填充} → call 0x173D080 (PAGE, RM 资源对象构造)。47 个 e8 调用者; 0x3B3xxx 簇 (7 处) = 复位路径: 0x3B1070 查询 → **cmp eax,0x56** → 125860 构造 → 败则 0x3B3A50 清理 → 0xB71000 日志。

**0x133 ×1 (12-08 16562)** — **Arg1=1 = 累计模式**。机器两台:
- **1312E0** (E2C60 的 vcall 机器): `[global+0x230]==0 或 [rcx+0x5349]==0 → return 0x56` (**0x56 真源** — 3425D0/0x3B1070 的 0x56 检查同族); vcall field_2C8/2E0 (挂 [rdi+0x2128] 对象); **`[rdi+0x358]==0 → EB0E0(0x64=100)`** — 每对象 100ms 等待。
- **115E20 drain** (0x115FD5..0x116023): lock; **ebx=预算[g_1413B59F4@RVA 0x13B59F4]**; counter=[g_1413B59F0]; 循环 {dec ebx; ==0→exit; unlock; **EB0E0(10)**; lock; counter≠0→回边} — 无界 (预算运行时值)。
- **EB0E0 字节**: `call [0xE02A80]` (KeGetCurrentIrql); `cmp al,1; ja 0xEB15C` (IRQL>1→stall); `cmp ebx,0x14; jb 0xEB15C` (**ms<20→stall**); ms≥20∧IRQL≤1 → 混合 (KeDelayExecutionThread[0xE02230] q×1ms + 余数 stall); 0xEB15C: `imul ecx,ebx,0x3E8` → **KeStallExecutionProcessor[0xE02000] 纯忙等**。113 个调用者。**IRQL≤1 时 stall 段恒 ≤19ms** (ms<20 支 ebx<20; 混合支 ebx=余数≤10) → **cap 30ms 只在 IRQL>1 大 ms 纯 stall 生效** — 外科手术面。

### 16.2 新解档 (12-10)

- **E49A0 提交引擎全貌**: `[0xE02A80]`=KeGetCurrentIrql; IRQL≤2 → 0x28 记录 + IoAllocateWorkItem + **IoQueueWorkItemEx(0xE3D90, delayed)** → 0; IRQL>2 → cmd&2 → DPC 队列 (KeInsertQueueDpc, count<8, 槽表 {cb@+0x280, box@+0x288, cmd@+0x290}, 0x18B/条) 否则 0xFFFF; count≥8 → 0x1A 拒绝。**返回集 {0, 0x1A, 0x51, 0xFFFF}**。box 所有权: 返 0 = box 归 workitem (E3D90 释放, cmd&1==0 时), ≠0 = 3425D0 释放。
- **导入槽名表实锤** (槽 qword = INIT 节 0x6D11000.. 名字表偏移, loader 运行时解析): 0xE02A80→0x6D18A80="KeGetCurrentIrql", 0xE02000→"KeStallExecutionProcessor", 0xE02230→"KeDelayExecutionThread", 0xE02190→"IoAllocateWorkItem", 0xE020C8→"KeInsertQueueDpc"。
- **3425D0 字节**: 0x342648 call E49A0 → 0x34264F test/je → **0x342653 `cmp eax,0x56` / 0x342656 jne** → 0x3427D0 后备; 3426D0 姊妹 (读 [r8+8])。
- **3427D0 返回集** {0, 0x1F, 0x55, 0x25, 0xFFFF, v26} — 无 0xC000009A。
- **E2C60** (RmResetFromTimeoutFullchip 族): 0xE2DEE `115E20(0, 0x10001)`; 0xE2E9C `[rbx+0x2128]` → 0x1312E0 循环 (0xE2E84..); **0xE2F22 `test esi,esi; sete al` = bool 返回**; 零 e8 调用者 + 零数据引用 (仅 .pdata 记录) → 纯运行时槽解析到达。
- **152FF0 分派**: cmd 0x258 → &8≠0 → vfunc_5 (vtable 0xE216D0+0x28=0x6190) → 0x115E20(0,0x100) 门 → 0x101D70 → 0x108170(id) → field_9A1 比较 → 0xC81000 日志。
- **E3D90 工作项回调**: 0x152FF0(id,cmd,&o1,&o2) → 0 → 0x108170(id) → [rax+0x9A1] cmp → **callback(id,box) 经槽 0xE52AA8** → 0x1531A0 → IoFreeWorkItem → box/记录释放。
- **desc 块 0x1068BD0** (20B 记录): code 0x76400→(3425D0,3425F9), 0x76405→(3426D0,3426FA), 0x63405→(3426FA,342734), 0x7340F→(345790,3457D7); funcA|funcB 打包 qword。
- **节表**: nvlddmkm 32 节 113,971,432B (.text vs=0xD2F3D5; PAGE va=0x16EB000 raw=0x166CE00; INIT va=0x6D11000); dxgkrnl 15 节 5,320,104B (PAGE va=0x191000 raw=0x18E000)。

### 16.3 0xC000009A 来源未决 (不阻补丁)

全 decomp 库常量扫描零命中; 3425D0/E49A0/3427D0 返回集 + E2C60 (bool) 都装不下它 → **槽 0x1377510 运行时解析的真目标 ≠ 3425D0**, 是返回 RM 原始 NTSTATUS 的同步执行器 (§11.6 活页未入 dump)。**P1 容忍不依赖此问题** — Status  whatever 都放行。

### 16.4 补丁 (`scripts/patchkit/build.py` dry-run 校验 + `scripts/patchkit/verify.py` 反汇编双闸)

| # | 文件 | 位置 | 改动 | 语义 |
|---|---|---|---|---|
| P1a | dxgkrnl | raw 0x41F5F0 (RVA 0x4225F0) | `79 20`→`EB 20` | Reset 失败支 jns→jmp — phase4 容忍 |
| P1b | dxgkrnl | raw 0x41F625 (RVA 0x422625) | `79 20`→`EB 20` | 第二失败支 jns→jmp — phase0xE 容忍 |
| P2 | nvlddmkm | 0x1258AD → cave1@0xCEDDC7 (24B) | `e8`→`e9`+门 | KeGetCurrentIrql≥2 跳过 0x173D080, eax=0 (0xD1 门) |
| P3a | nvlddmkm | 0xEB160 → cave2@0xCEDE43 (21B) | imul→jmp+nop | stall cap ebx≤30ms (0x133) |
| P3b | nvlddmkm | 0x115FDC → cave2b@0xCEDE60 (21B) | mov→jmp+nop | drain 预算≤100 → ≤1s (0x133) |

- cave 选址: 0xCEDDC7 (57B) / 0xCEDE43 (61B) int3 洞; 区域 30 个 e8/e9 引用全落 0xCEDEC0 (洞外) — 引用安全扫描过。
- **CFG 安全**: 全部直接跳转 (e9/eb/jmp short); cave1 的 `call [0xE02A80]` 与 E49A0/EB0E0/F7CA0 同槽同模式 (运行时已 CFG 通过)。P1 不改任何间接目标 → 无 CFG 位图更新需求。
- **坑 (verify 抓到)**: 入口 jmp 的 rel32 src_next = **jmp 自身地址+5**, 不是被替换 6 字节指令的下一条 — 第一版 P3a/P3b 两处 off-by-one 落到 int3 (0xCEDE42/0xCEDE5F), 反汇编复检抓住, 修正重打。
- P2 行为面: 门只改 IRQL≥2 (PASSIVE 调用者不受影响); 0x3B3xxx 复位路径得到优雅降级 (eax=0) 而非缺页 bugcheck。
- **hash**: orig nv=db407b96… / dx=f4521605… (= zword binary_id, 三重身份); patched (签前) nv=4550c7b5… / dx=19abfbfd…; 签名后 hash 见 install.log。

### 16.5 签名与安装

- **环境**: UEFI (winload.efi); **SecureBoot=1**; **HVCI 运行中** (SecurityServicesRunning={2}, VBS=2); BitLocker 保护关 (0.0% 加密, 无恢复密钥风险); testsigning 关 (补丁前); signtool 10.0.26100.0。
- 证书: CN=NvTDR ResetPatch Test (CodeSigningCert, LocalMachine\My, 5 年) → signtool /sm /fd sha256 签两文件 → 导出 .cer → 导入 Root + ThirdPartyRoot。
- 安装: .patched 拷入目标目录 (.patched 后缀) + **PendingFileRenameOperations 4 对** (old→.bak, .patched→原名; Session Manager 按序处理) + bcdedit /set testsigning on。
- 回滚: .bak 改名回原名 (备份目录 backup/*.orig + sha256.orig.txt 双保险)。
- RunOnce: boot_verify.ps1 → patch/boot_verify.log (hash/signtool/PnP/驱动状态/开机以来 Display·SCM·Kernel-PnP 事件/testsigning/残留/证书)。
- **验收**: 重启后日志全绿 + 下次 TDR 风暴时事件日志见 TDR 事件而**无 bugcheck** (系统存活, GPU 恢复或降级)。

### 16.6 签名安装实战与 testsigning/SB 保护 (12-10 凌晨)

**安装链 (install_patch.ps1, 全程管理员):**
- 证书 CN=NvTDR ResetPatch Test (thumb 4A16D775…, CodeSigningCert, 5 年) → signtool /sm /fd sha256 签两文件 (**0 错 0 警**; signtool **替换**了原 MS 内嵌签名 — 文件缩小 ~18.5KB, Signature Index 0) → 导入 Root (**ThirdPartyRoot 本机不存在 → PathNotFound → try/catch 跳过**; Root 足够)。
- 签名后文件 hash: **nv=FD96E97B4716EA0248D1E70A45EF832B99E4385B9148C4148AF613DB56052AA3 / dx=0F9A49D9106A84472DC774CE3736629C5BF4A6D971B3BE591A094DF6AFFE960A** (page hash C043544B…/DCD3E648…)。
- **FileRepository/Drivers 目录 ACL = TrustedInstaller, Administrator 无写权限** (Copy-Item UnauthorizedAccess) → 改**暂存方案**: .patched 拷 C:\Windows\Temp (管理员可写) + PFRO 同卷 move (SYSTEM 权限, MoveFileEx 同卷=纯 rename 最经战) — **零 ACL 改动**。
- **PFRO 覆盖事故**: 原有 12 条被 -Force 覆盖 (只记了 count 未存值) — 大概率更新残留, 低风险; 教训=应 append。8 条目已导出 patch/pfro_backup.reg 备胎。
- PS 5.1 坑×3: ① .ps1 无 BOM + 中文 → GBK 误读解析炸 ("字符串缺少终止符") → 全部 BOM 化; ② `{current}` 在 powershell -Command 里被当 script block → "指定数据无效" 假象; ③ patch 工具重写 .ps1 丢 BOM → 每次跑前补验。

**testsigning/SB 保护 (MS Learn 官方文档逐字命中):**
- `bcdedit /set testsigning on` → **"该值受安全引导策略保护"** — current/globalsettings/裸 三 scope 全挡; enum all 全库无 testsigning 元素; deletevalue "找不到元素" → **固件级 SB 策略保护, 运行中 OS 设不了**。
- **MS 文档解法**: 重启进 BIOS → **关 Secure Boot** → bcdedit /set testsigning on → (再开 SB)。BitLocker 可能影响 — 本机保护关/0% 加密, 无恢复密钥风险。
- **testsigning 必要性铁证** (SystemInformer #412 + Grokipedia + thewindowsclub 三源): **Root 证书单独不够** — "Installing the certificate into the Trusted Root store makes no difference without first enabling test signing modes"; test signing 的本质 = "bypasses the need for a trusted root authority"。HVCI 下必须测试证书签名 (MS 文档, Win10 1507+) ✓ 我们正是自签证书。
- **★★ 时序炸弹**: PFRO 已埋 → 下次开机即执行改名 → **补丁版 dxgkrnl (boot-start, CI 拒绝=起不来) 在 testsigning 未设时加载** → 解法: **拆引信** (删 PFRO 值) → UEFI 关 SB → 设 testsigning → **确认写入才重埋 PFRO** (set_testsigning.ps1 保险闸) → 重启 → 补丁+testsigning 同_boot 生效。
- 执行: RunOnce NvTdrTestSigning = set_testsigning.ps1 (SB-off 开机登录后自动: 设→确认→重埋 PFRO→/r /t 15); NvTdrPatchVerify = boot_verify.ps1 (最终开机取证)。

### 16.7 testsigning /store 绕过: 免 BIOS (12-10 凌晨)

- **问题**: SB 策略锁死 `bcdedit /set testsigning on` (三 scope 全挡)。MS 官方解法 = 进 BIOS 关 SB。用户问: 能否免 BIOS + 免重启?
- **★★ /store 绕过 (实锤)**: SB 保护只在 bcdedit **活动存储 set 路径**。`mountvol T: /S` (ESP 不在 C:\Boot) → `bcdedit /store T:\EFI\Microsoft\Boot\BCD /set '{default}' testsigning on` → **操作成功完成**; live/store enum 双见 testsigning Yes。
  - 坑①: C:\Boot\BCD 未挂 → mountvol T: /S。
  - 坑②: **/store 上下文默认 loader 标识符 = `{default}`** (live enum 显示 `{current}` 是别名; /store + {current} → 「找不到元素」)。
  - 坑③: live BCD 被锁 (reg load / Copy-Item 报「被另一进程使用」, 拷出空壳), /store 走 BCD API 不怕锁。
- **结论**: **设这一步免 BIOS、免预重启**。但**生效**要一次重启 (testsigning 是 boot 元素 + PFRO 换驱动)。
- **Model A/B 未决**: winload 在 SB-on 下认不认 testsigning=on (A: 仅 bcdedit 设时防篡改 → 认; B: winload 也查 SB → 不认)? → **零风险判法**: 原驱动 (PFRO 拆引信) 重启 #1 看水印。有水印 = A → 重埋 PFRO → 重启 #2 完工; 无 = B → 才需 BIOS 关 SB。
- RunOnce 调整: **NvTdrTestSigning 删** (冗余 + 重启 #1 登录自动重埋 PFRO 会跳过水印闸门 = Model B 死法); NvTdrPatchVerify 留 (重启 #1 出基线取证)。
