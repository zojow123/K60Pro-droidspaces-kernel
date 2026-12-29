# 在其他设备上继续开发

仓库是权威入口：`config/`、`patches/`、`experiments/limits/`、`scripts/`、`tests/`、`docs/` 和脱敏证据均已提交。**不需要从某台手机拷 `kernel/`、`out/` 或工具链**，它们体积大且不入库。

## 1. 环境与获取

- 仅查看文档、修改 Python 校验器/测试：任何有 Python 3.11+ 的设备即可；Windows、Linux、macOS 均可运行离线单测。
- 完整内核构建：优先使用 Linux x86_64（WSL2 Ubuntu 24.04、Ubuntu 云主机或 GitHub Ubuntu runner）。Windows 请使用 WSL，不要把 Linux 内核构建命令直接跑在 PowerShell。
- 资源建议：4 核 CPU、16 GB 内存及足够 swap、至少几十 GB 可用磁盘；Full LTO 链接吃内存，GitHub workflow 在下载源码后按可用磁盘额外创建最多 24 GiB swap。运行器剩余磁盘不足 26 GiB 时会拒绝继续。普通 ARM 手机和内存偏小的服务器不适合完整构建。

```sh
 git clone https://github.com/zojow123/K60Pro-droidspaces-kernel.git
 cd K60Pro-droidspaces-kernel
 git switch review/cpu1-validation    # 验收收尾仍在 PR #1；main 是 Run 3 基线
export PYTHONDONTWRITEBYTECODE=1
python3 -B -m unittest discover -s tests -v
```

## 2. 离线检查

- **已收敛到 PR 的产物**：从 Actions 下载 Run 4 artifact 并解压，运行 `python3 -B scripts/verify_cpu1.py <解压目录> --run4`。它检查九项散列、补丁、来源锁、UTS_RELEASE、配置、Image 内嵌 IKCONFIG 及 ABI 独立复算，不写磁盘分区。
- **其他 CPU-1 构建**：`python3 -B scripts/verify_cpu1.py <目录>` 去掉 `--run4` 可检查同一格式，但无法证明它已真机验证。不要把旧实验产物当作新版本发布。
- **Run 3 稳定包兼容检查**：`python3 -B scripts/verify_release.py <目录> --legacy-run3`；普通稳定包按 `verify_release.py --help` 使用。
- **BTF 对比**：`python3 -B tools/btf_layout.py old_btf new_btf --type task_group --type cfs_rq --output report.json`。输入可为 `/sys/kernel/btf/vmlinux` 或带内嵌 BTF 的内核文件。只比较具名结构/联合的限定签名，不证明完整类型、指针目标枚举分支、功能或安全性。
- **验收数据集**：`evidence/cpu1-verification.json` 记录 Run 4 的镜像、配置、BTF、模块、CPU 和 Droidspaces 实测；单测检查数据内部一致性和固定散列，不访问设备。

## 3. 准备上游源码和编译器

Ubuntu 24.04 新环境的系统依赖示例（有 sudo 的云主机/WSL）：

```sh
sudo apt-get update
sudo apt-get install -y --no-install-recommends bc bison flex libssl-dev libelf-dev \
  dwarves cpio build-essential patch zip unzip curl git python3 lz4 zstd kmod ca-certificates
```

在干净仓库根目录执行：

```sh
bash scripts/prepare.sh
```

它按 `config/sources.lock.json` 下载 ACK `android13-5.15.194_r00` 源码和 AOSP Clang r563880c，结合 `config/archive-checksums.json` 校验两个压缩包的 SHA256，再验证 Clang 树 ID、选择 SYSVIPC kABI padding 槽并应用对应补丁。归档哈希来自实际成功 Run 4 下载；若上游镜象内容变化或下载损坏会立即失败。`kernel/` 已有 Makefile 或工具链已存在时会复用本地树；怀疑本地污染时换新 clone 重建，不要随便覆盖正在使用的源码树。

`droidspaces.config` 是相对设备原厂 `.config` 的功能增量。做另一个 ROM/设备：保留新型号证据和锁定版本，不要只把旧 `device-baseline.config` 改个名字就刷机。先重新采集原厂配置、原厂启动分区/模块和实机 ABI 基线，再评估差异。`scripts/extract-vendor-boot-ko.py`、`capture-device.sh`、`parse-capture.py` 是现成入口。

## 4. 选择配置并构建

`main` 默认是稳定的 Run 3 配置。CPU-1 使用隔离 profile：

```sh
export KERNEL_PROFILE=cpu1
bash scripts/build.sh
bash scripts/package.sh
```

本地构建要求干净的源码/输出（按 `.gitignore`，构建目录不入库）。`build.sh` 应用 `experiments/limits/cpu-sidecar.patch`，只额外启用 `CFS_BANDWIDTH`，强制 `CGROUP_PIDS` 关闭，运行完整 Image/modules 构建，并重写 `dist/` 的哈希、配置、补丁及 ABI 报告。CPU-1 `package.sh` 只复核，不打 ZIP。不要运行完 CPU-1 后用同一个 `dist/` 再跑稳定打包。

稳定 profile（默认）使用 `config/droidspaces.config`，保持两个实验选项关闭。仅当产物完整校验通过后 `package.sh` 才可能打 AnyKernel3；不要把裸 Image 当刷机 ZIP，也不要在未授权环境中自动刷写。

关键产物：

| 文件 | 用途 |
|---|---|
| `Image` | 编译好的原始内核，版本串沿用锁定值，不等同于 boot 分区 |
| `Module.symvers` / `abi-report.json` | 导出符号 CRC 与厂商导入符号比对 |
| `kernel.config` / `config.diff` | 实际配置及相对基线差异 |
| `utsrelease.h` / `compiler.txt` / `sources.lock.json` | 版本与可追溯资料 |
| `cpu-sidecar.patch` / `source.patch` | CPU-1 尾部扩展补丁与 SYSVIPC 准备补丁 |
| `SHA256SUMS` | CPU-1 九项散列；稳定版可能另有 ZIP 清单 |

## 5. 云端和分支

已有 workflow 只监听 `main` push 与手动 dispatch。`scripts/profile.sh` 将 `experiment/cpu-1`、`review/cpu1-validation` 固定映射到 CPU-1，其他分支默认稳定配置。**新开发分支不要直接覆盖历史实验分支或 main**；可本地指定 `KERNEL_PROFILE=cpu1`，若要在 Actions 里切换，需要由有 workflow 写权限的维护者显式改造/触发。GitHub Actions 运行成功也可能上传失败日志；先核对 run 结论、提交与 `SHA256SUMS`。

## 6. 真机验收与不会上传的文件

CPU-1 当前结论仅适用于 socrates 的已测构建；Root、SUSFS、WARN 基线、Droidspaces 嵌套和长时间稳定性仍需独立证据。验收摘要见 [CPU-1.md](CPU-1.md)。新设备先核验 ABI、启动槽和备份，再由授权人员决定是否试机，不经仓库脚本自动刷写。

本仓库不包含、也不应提交：`boot/init_boot/vendor_boot/dtbo/vbmeta` 镜像、Root `.ko`、APK、工具链、完整 `out/` 日志、SSH key/OAuth token、跳板机和私有主机信息、带设备序列号的原始日志。.gitignore 也排除了常见格式。cgroup 和临时容器压测脚手架含本机启动 ID/运行路径，只保留在设备侧；其结论、范围与数值已脱敏写入验收报告和机器可读证据，避免把一次性测试命令当成通用自动运维工具。

离线测试：`python3 -B -m unittest discover -s tests -v`；JSON 不要用未校验脚本自动修改。记录新结果应新增版本化证据，保留旧记录和回滚材料。不要将本次 22 分钟启动观察写成长期稳定性通过。
