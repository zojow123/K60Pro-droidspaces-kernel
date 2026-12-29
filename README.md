# K60 Pro · Droidspaces 内核（HyperOS 3.0 / Android 16）

> 为 **Redmi K60 Pro（socrates / 22127RK46C）** 定制的 GKI 内核，开启 [Droidspaces](https://github.com/ravindu644/Droidspaces-OSS) 容器运行所需的内核特性。
>
> **默认稳定构建保留 Run 3 配置。** [CPU-1 / Run 4 验收与复核](docs/CPU-1.md)（2026-12-29）：Droidspaces v7.1.0 原生 `--cpus` 已实测 0.25、0.5、1.5 核。仅限整容器，非 Docker 内层配额。CPU-1 不生成刷机 ZIP，长期观察中。

---

## Run 3 历史实机验证（2026-11-01）

| 项目 | 结果 |
|---|---|
| 内核版本 | `5.15.194-android13-8-00019-gf4321180a397-ab15212794` |
| 与原厂 vermagic | **完全一致**（一字不差）|
| 厂商模块 ABI | **404 个模块，`crc_mismatches: 0`** |
| 刷入后模块加载 | 401 个全部正常，无 `disagrees about version` |
| CFI | 正常工作（`.cfi_jt` 后缀存在，无 type mismatch）|
| `/proc/1/ns` | pid / ipc / user 命名空间全部出现 |
| Droidspaces Check Requirements | **All required features found** |

Check Requirements 明细：**MUST HAVE 10/10 ✅，RECOMMENDED 9/9 ✅**

> Run 3 未开启 CPU 硬限额和 PIDs。相对权重不是硬上限。CPU-1 通过外置状态保持原结构布局，仍关闭 `CGROUP_PIDS`。

---

## 启用的内核特性

```
CONFIG_NAMESPACES=y
CONFIG_PID_NS=y
CONFIG_IPC_NS=y
CONFIG_USER_NS=y
CONFIG_SYSVIPC=y
CONFIG_DEVTMPFS=y
CONFIG_VETH=y
CONFIG_BRIDGE=y
CONFIG_NETFILTER=y
CONFIG_CGROUPS / CGROUP_V2
CONFIG_BLK_DEV_LOOP=y
CONFIG_EXT4_FS=y
```

完整差异见 `config.diff`（相对设备原厂配置）。

---

## 产物与安全边界

稳定构建包含 `Image`、AnyKernel3 ZIP、配置、ABI 报告及校验和；CPU-1 仅提供内核与构建证据。**裸 Image 不是 boot.img。** 即使 Actions 失败也可能上传调试文件；先检查运行结论、提交、校验和、内核版本和 ABI。Run 2 版本串错误，不可用。

设备和 ROM 必须匹配。先备份当前槽的原始启动分区，核验机外恢复副本及 USB 恢复条件。不要套用固定槽位或旧版拼接命令。详见 [版本与恢复边界](docs/CPU-1.md)。

## 构建（可复现）

源码基线：ACK tag `android13-5.15.194_r00`（commit `bce84c40`）

关键点：

1. **vermagic 必须精确复现**：`LOCALVERSION=-android13-8` + `.scmversion` 内容 `-00019-gf4321180a397` + `BUILD_NUMBER=15212794`
2. **`CONFIG_UNUSED_KSYMS_WHITELIST=n`**：原厂配置指向小米构建机的绝对路径（`/mnt/disks/build-disk/.../abi_symbollist.raw`），不改会构建失败
3. **kABI padding**：`task_struct` 尾部 6/7/8 号 reserve 槽全部空闲，用 `scripts/pick_kabi_slot.py` 自动检测
4. **工具链**：clang r563880c（21.0.0），必须支持 Full LTO + CFI
5. **构建环境**：4 核 16 GB（public 仓库免费 runner 约 20 分钟；2 核 7 GB 跑不完）

产物验证会跑 `scripts/check_module_abi.py`，把 404 个厂商模块的 `__versions` 段与构建出的 `Module.symvers` 逐一比对，缺报告、版本不符、覆盖不足或 CRC 冲突都会阻断打包；通过不代表一定能启动。

---
## 在其他设备上开发

完整操作见 [开发与复现](docs/DEVELOPMENT.md)：Ubuntu/WSL2 依赖、固定归档哈希的 `scripts/prepare.sh` 与 `config/archive-checksums.json`、`KERNEL_PROFILE=cpu1`、离线校验、CI 与禁止提交的设备材料。

- 上游源码和 Clang **无需上传**：用 `config/sources.lock.json` 重建；压缩包 SHA256 已在 `config/archive-checksums.json` 锁定。
- 真机数据见 [CPU-1 验收报告](docs/CPU-1.md) 与 [脱敏证据 JSON](evidence/cpu1-verification.json)。
- 本仓库不包含设备分区、Root 模块、密钥、私有连接信息或原始日志。


## 仓库结构

```
config/device-baseline.config          设备原厂内核配置（6962 行）
evidence/vendor-module-versions.json   404 个厂商模块的 ABI 基线
scripts/pick_kabi_slot.py              自动选 kABI padding 槽
scripts/check_module_abi.py            模块 CRC 比对
docs/DEVELOPMENT.md                  其他设备开发/构建流程
docs/CPU-1.md                          CPU-1 实测与限制
evidence/cpu1-verification.json       脱敏验收数据
tools/btf_layout.py                   BTF 结构布局对比
scripts/extract-vendor-boot-ko.py      从 vendor_boot 提取 .ko
.github/workflows/build-kernel.yml            CI 构建流程
```

---

## 免责声明

刷机有风险，变砖、丢数据、失去保修都是可能的。请先备份 boot 分区并确认机型匹配（**仅限 Redmi K60 Pro / socrates / HyperOS 3.0**，其他机型刷了必炸）。

本项目仅供学习和自用，不对任何损失负责。

---

## 相关

- [Droidspaces](https://github.com/ravindu644/Droidspaces-OSS) —— Android 上的容器运行时
- [ACK (Android Common Kernel)](https://android.googlesource.com/kernel/common/)
- 社区同类项目：[shark-wan/K60Prosocrates-Kernel-DroidSpaces](https://github.com/shark-wan/K60Prosocrates-Kernel-DroidSpaces)（LineageOS 23.2 版）

---

*Run 3 基线：2026-11-01 · CPU-1 功能验收：2026-12-29*
