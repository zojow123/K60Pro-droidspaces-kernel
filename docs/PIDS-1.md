# PIDs-1 · K60 Pro / Droidspaces `--pids-limit`

**状态：基于已实机测试的 CPU-1 开发的新候选。不是刷机包；CPU-1 的手机运行证据不能转移给新候选。** 未推送、未打开 PR、未启动远端 Actions，`main` 没有改动。具体实测结果和仍未通过的门槛见 [本轮验证记录](../evidence/pids1/verification.md)。

## 基线与改动

本地分支基于 [CPU-1 验收 dcccbf7](https://github.com/zojow123/K60Pro-droidspaces-kernel/commit/dcccbf796bc0936e80a5d34282c10e1c616b9566)，其直接父为 Run 4 构建提交 `c34253ae23a63ea014629b1b2b83c52c418416f4`，再往前为稳定 `main` `765019389b97af0930fff077f6b7f7f9e900d34d`。目标 [Android Common Kernel bce84c40](https://github.com/aosp-mirror/kernel_common/tree/bce84c40a40be5a627fa563399c00689829c705a) 的整棵源树指纹和 Run 4 下载记录中的内核源码包 SHA-256 均已复核，工具链仍锁 Android Clang `r563880c`。没有用“同版本号”的另一棵内核替换目标，也未改变签名、CFI、LTO、模块校验或伪造 CRC。

直接在 CPU-1 配置打开 `CGROUP_PIDS` 会让 `struct cgroup` 和 `struct css_set` 中四个定长数组变宽；既有基线报告记录了 228 个抽样 CRC 中 92 个改变，并包含 `module_layout`。PIDs-1 保留所有旧 ID：`cpuset=0,cpu=1,cpuacct=2,io=3,memory=4,freezer=5,net_prio=6`。旧公共枚举 COUNT 仍为 7。只在 `CONFIG_CGROUP_PIDS=y` **且** `CONFIG_CGROUP_PIDS_K60_KABI=y` 时，cgroup 核心用私有第 8 槽（ID 7）访问 PIDs，四个旧数组均保留原宽。旧槽的 `task_css` 等头文件接口不变。关闭新增开关时选择正常上游注册方式；**不要把只有 `CGROUP_PIDS=y` 的通用配置用作本机候选**。如果要退回已知 CPU-1，请使用原验收分支、原工件和原配置，而非把不同的同名文件当作已实测构建。

[七文件内核补丁](../experiments/limits/pids-sidecar.patch) 增加私有状态访问：动态子 cgroup 位于变长祖先 ID 数组尾部，v1 根与 `css_set` 由原对象为首成员的扩展对象承载，静态根与初始集合有专门的状态。内核创建、集合哈希/比较、列表迭代与重新绑定、迁移、RCU 读写、释放和可选调试控制器都使用相应槽位。不新导出内部符号，也不靠 `__GENKSYMS__` 隐藏布局变化。

限额与记账沿用 [ACK 的原生 PIDs controller](https://github.com/aosp-mirror/kernel_common/blob/bce84c40a40be5a627fa563399c00689829c705a/kernel/cgroup/pids.c)，没有用轮询、事后杀进程或 `RLIMIT_NPROC` 模拟。每个线程都是一个 task，fork/clone 接受前沿父链记账；若请求超过某级限制，返回 `EAGAIN` 并回滚。这不是保证永远 `pids.current <= pids.max`：管理员迁入已有任务、或把 `max` 降到现有用量以下，按上游语义允许暂时超限，但不应再成功新建任务。已退出但尚未 release 的任务计数不一定立即消失。

## 从头复现

使用有足够内存/磁盘的独立 Linux 构建机和单独的干净 checkout。仓库现有 runner 预留约 **18 GiB 构建空间 + 至少 8 GiB swap**；不是新增选项要求扩容，原因是原配置为全 LTO + CFI + BTF。新脚本不会删旧 `out`/`dist`，不会申请刷机、安装或启动远端工作流。

```sh
# 检验收到的源码。对基准快照请使用原始 Run 4 的 9 个文件，不用别人重编的同名文件。
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s tests/pids -v
python3 -B scripts/verify_cpu1.py /path/to/run4 --run4
# 准备单独干净内核树、SYSVIPC padding 与锁定工具链
bash scripts/prepare.sh
# 以下二选一。第二种请在重新准备的全新树中执行，而非复用第一次输出。
PIDS1_RUN4=/path/to/run4 JOBS=4 bash experiments/pids1/build.sh --objects
# 或：完整设备配置 build；自动核验源码、编译器、Image 内嵌配置、版本、模块、导出与 BTF
PIDS1_RUN4=/path/to/run4 JOBS=4 bash experiments/pids1/build.sh --full
```

`--objects`/`--full` 都要求源树和完整工具链指纹吻合；工具链路径正确或显示相同版本不代替字节校验。提供 Run 4 参考时，配置差异只允许 PIDs 的两个开关（包括环境生成的工具版本在内，其他漂移均拒绝）。Run 4 使用 `CONFIG_PAHOLE_VERSION=125`，所以精确对照须用实际 v1.25，不可改写版本号。完整构建的输出单独在 `dist-pids1/`，不是 `boot.img`。`scripts/package.sh` 对 PIDs 分支或 PIDs 输出拒绝打刷机 ZIP。若重新取得完整产物，离线复核：

```sh
python3 -B scripts/verify_pids1_abi.py --candidate /path/to/dist-pids1 \
  --run4 /path/to/run4 --report pids1-abi.json
```

门槛独立重算 404 个 vendor 模块的导入比对，要求候选的全导出元数据/CRC 与实际 Run 4 完全一致，要求 Image 内 BTF 所有已有具名 struct/union 的直接布局（尺寸、成员、偏移、位宽、类型签名）无缺失或变化，允许新增内部类型；不以纯粹计数相等代替逐项对照。具名布局和已知模块覆盖不证明闭源模块未通过动态索引读取旧数组，也不证明内核能启动或设备长期稳定。

### 手动 CI（本轮没有运行）

已在仓库**既有** `build-kernel.yml` 中为同名本地实验分支准备独立只读作业，不改默认分支的构建流程。仅在所有者指定的原仓库和 `experiment/pids-1-local` 分支上，以手动触发或明确包含 `[pids1-ci]` 的提交推送来启动 PIDs 作业。普通 push、PR 或 `main` 不会启动该实验作业。它先下载原仓库 Run 4，用九项散列锁定，接着检查实际 pahole、完整编译设备配置并运行离线 ABI 门槛，默认只上传诊断材料，无刷机 ZIP 或发布。仅在所有者明确请求候选 Image 时，通过同时含 `[pids1-ci]` 与 `[pids1-image]` 的实验分支提交触发；核对源码与 Run 5 完全相同，并且全量 ABI gate 通过后才保留标记 EXPERIMENTAL / NOT-STABLE 的裸 Image 及证据（不是 boot.img，未在手机启动验证）。若 GitHub 已清理历史工件，步骤失败是预期行为；可在自有 Linux 构建机用之前校验保存的原版 Run 4 目录，不允许以其他基线替代。

## Droidspaces 使用语义及实机门槛

这里限制的是容器任务总数（线程也计数），不是 PID 编号大小，也不替代内存限制。v1 与 v2 是分开挂载、分开验收的；同一控制器归属某个层级，不表示 K60 上两个接口可以同时委派，也不声称已验证嵌套 Docker。

无需改 v7.1.0 的 CLI 或自己往组里迁进程。原生 `--pids-limit=N`（N ≥16，最多 4194304）已会写控制器所在 v1 或 v2 层级的 `pids.max`。但上游在写入失败时**只告警并放弃限额，容器仍可启动**，因此 `start` 成功或 `check` 显示可用都不够。检查命令按实际容器 init 的 `/proc/<pid>/cgroup` 与 mountinfo 定位承载控制器的容器子树；必须读回目标值，再用有限任务观察 `pids.current`、被拒绝的 fork 和 `pids.events`，退出后计数恢复。详见[可执行验收协议及 v7.1.0 逐行依据](../tests/pids/README.md)。

**已验证普通 Linux 整容器流程：** 在同源 ARM64 虚拟机上分别使用普通 v2 和强制 v1，官方 7.1.0 完成 start、info、run、stop；两次都从实际 init 的成员关系读回 16，fork 在 16 个任务封顶时被拒，退出和停止后正确回收。[两轮完整流程的复现方式](../tests/pids/vm-droidspaces/ordinary/README.md)。

真机验证另需匹配的 K60 Pro、同 ROM 和恢复条件。完成受限的 VM 或主机测试，不等于已验证 Android 宿主的 cgroup 所有权/委派、v1/v2 实际挂载、SELinux、厂商模块加载、CPU-1 配额回归、休眠、反复启停及长期稳定性。本开发包无可刷镜像。
