# CPU-1：socrates 整容器 CPU 硬限额验收

2026-12-29 · HyperOS OS3.0.304.0.WMKCNXM / Android 16 · Droidspaces v7.1.0。**单机功能验收通过，长期稳定性未验。** 本文是测试记录，不是刷机包。没有发布任何设备分区、Root 模块或个人日志。

## 构建与边界

|版本|角色|内核 Image SHA256|
|---|---|---|
|[Run 3](https://github.com/zojow123/K60Pro-droidspaces-kernel/actions/runs/41277137434)|历史已启动基线，不支持 CPU 硬限额|`b58f7c59e1da6144b19f75dce03654a27e3a2067ef35cde32f1e83bccc2f40e4`|
|[Run 4](https://github.com/zojow123/K60Pro-droidspaces-kernel/actions/runs/52375812841)|CPU-1，提交 `c34253ae23a63ea014629b1b2b83c52c418416f4`，仅 Image 和证据|`a84aaf204bd3db86a9acbdfdc06b721ffc0a89a596c0e2767a47d934ecbc16d5`|

两者 `uname -r` 相同，用 `/sys/kernel/btf/vmlinux` SHA256 区分。Run 4 实机为 `61a39f1159414bc0b48b37ffdf6be00aa1626931460a9c1d31ac688e75603ea3`。新编译的同名产物不自动继承实测结论。Actions 的 artifact 有保留期限。

在原始配置上直接开启 CFS/PIDs 分别造成 29/228、92/228 个抽样 CRC 差异；后者还改变 `module_layout`，故仍关闭。Run 4 对比 Run 3 配置仅启用 `CFS_BANDWIDTH`。[补丁](../experiments/limits/cpu-sidecar.patch)为子组与队列分配带尾部状态的对象，首成员保持原布局；根组和每 CPU 根队列使用独立静态状态，初始化显式传入 CPU 编号。限流链表由 owner 回指队列，状态随原对象回收。不要脱离补丁单独打开开关。

- 两版具名结构/联合共同布局签名 10,618 个无差异（不是完整类型等价证明）；内核导出名集合均 15,459。
- 仓库清单 404 模块，3,063 个匹配导入，0 CRC 冲突，0 未分类缺失，1,502 个外部符号仅作分类。启动前后加载模块名相同（401）。刷前 400 个可按 Build ID 匹配，KernelSU 缺可用 CRC；刷后模块已加载，不承诺应用授权或 SUSFS。
- 启动窗口有 8 条 WARNING：PMIC 5 条、device links、page_alloc、enable_irq 各 1 条。缺旧启动同期日志，不能归因；taint 13828 未变。短测未见新增相关告警。

## 容器验收

独立临时 rootfs，网络关闭，静态 PID 1 派生两个满载进程。仅传 `--cpus`，不手动迁入或修改配额。Droidspaces 在 Android v1 `/dev/cpuctl/droidspaces/<name>` 自动写入 period 100000 µs 及 quota。逐个核对 `cgroup.procs` 和宿主 `/proc/<pid>/cgroup`；中间进程也入组，不能假设只有三个进程。用 `/proc/<pid>/status` 的 PPid 判断父子关系，Android 未必有 `task/<tid>/children`。

|`--cpus`|quota (µs)|实测核数|限流周期|
|---|---:|---:|---:|
|0.25|25000|0.24980|50/50|
|0.5|50000|0.50070|50/50|
|1.5|150000|1.49886|50/50|

每组约 5 秒；累计整组 `/proc/<pid>/schedstat` 第一列执行时间增量除以 `CLOCK_BOOTTIME` 增量，`suspend_stats/success` 增量均为零。退出后组和 PID 文件清理，既有容器 PID 与配置哈希不变。运行时在 Android 启动时会尝试宿主优化及 `/data` 重挂载，勿把临时容器视为完全无宿主副作用。

宿主独立组测试：四进程共享 0.1/0.25/0.5/1/2 核分别得到 0.0971/0.2437/0.4999/1.0026/1.9867 核。1 核首测遇休眠，作废后限时持锁复测。父组 0.5、两子组各 0.4，合计 0.4997。跨核、动态调整与取消通过；192 次短组及 48 次观察到限流的创建销毁后组数回到 25。`ds_group` slab 槽位 105→168 后短期持平，不能排除慢性泄漏。Vulkan 计算 1024/1024 一致；向量服务返回两条 1024 维向量，未验证逐算子设备归属。

**不是 Docker 内层配额支持。** 测试机的 v2 未委派 CPU；本次不是嵌套 Docker 或完整 systemd 负载验收。正式晋级前还需 24–72 小时观察、休眠唤醒下的重复长测、实际工作负载及告警复核。

详见 [查看、修改与开发](DEVELOPMENT.md) 和 [脱敏验收数据](../evidence/cpu1-verification.json)。

## 本地复核

在仓库根目录执行。以下离线检查不访问设备，不写分区：

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scripts/verify_release.py /path/to/run3 --legacy-run3
python3 -B scripts/verify_cpu1.py /path/to/run4 --run4
```

`--run4` 锁定[九项散列](../experiments/limits/run4.sha256)；去掉它则检查 CPU-1 配置、内嵌 IKCONFIG、补丁、来源锁、版本与复算 ABI，不证明来源或设备兼容性。请使用已解压的独立目录。稳定版与 CPU-1 不共用构建树。在干净的受支持 Linux 构建机按 workflow 准备依赖后：

```sh
bash scripts/prepare.sh
export KERNEL_PROFILE=cpu1
bash scripts/build.sh
bash scripts/package.sh  # CPU-1 仅复核，不打 ZIP
```

`main` 默认走稳定配置。`experiment/cpu-1` 为保留的 Run 4 历史分支；本 PR 的 `review/cpu1-validation` 工作流强制 CPU-1。不要把 [Run 2](https://github.com/zojow123/K60Pro-droidspaces-kernel/actions/runs/41241139354) 或失败构建上传的调试文件当成可用发布物。

## 恢复边界

保留自己设备、同 ROM 同槽、已校验的完整启动分区备份和独立机外副本，提前核实 USB 恢复条件。Run 3 的裸 Image 不等同于原 boot 分区。实测机 boot v4、ramdisk 独立、存在历史 AVB 尾标，不要复制旧尾标作为有效签名。若只改了 boot，出现异常时先核实设备和槽位，再恢复对应原 boot；不要盲目切槽或改写 init_boot、vbmeta。不同 ROM、Root 方案须重新验证。
