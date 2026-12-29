# K60 Pro PIDs-1：本地开发与验证报告

**结论：已实现整容器任务数限制，并在真正启动的 ARM64 通用虚拟机上验证行为；这不是可刷入 K60 的产品内核。** 此次没有更改 `main`、推送远端、运行远端 CI 或连接用户手机。项目基线为 `dcccbf796bc0936e80a5d34282c10e1c616b9566`，目标 ACK 为 `bce84c40a40be5a627fa563399c00689829c705a`。内核补丁 SHA-256 为 `cf7e19fc8637298454c39bd96da1d9b906945f75be063bc17e8128a0702b7292`。

## 已取得的证据

| 对象 | 实际执行和结果 |
|---|---|
| 源码与基准 | 官方 ACK 压缩包 SHA-256 与真实 CPU-1 Run 4 的下载记录相同；解包后重算整棵 Git tree 与锁定 commit 的 tree 完全一致。SYSVIPC、CPU-1、PIDs-1 三份补丁在相同源树上零模糊匹配。 |
| 设备目标配置 | 原始 CPU-1 Run 4 的九项产物散列核对通过。Android Clang r563880c，pahole 实际版本 1.25；ARM64 构建后的 `.config` 相比 Run 4 **仅** `CGROUP_PIDS: n→y` 和 `CGROUP_PIDS_K60_KABI: 未定义→y`。`UTS_RELEASE` 仍为 `5.15.194-android13-8-00019-gf4321180a397-ab15212794`；CFI、Full LTO、BTF、MODVERSIONS 和签名等保持。 |
| 目标代码编译 | 10/10 个设备目标对象编译成功，包括 cgroup 核心/v1/PIDs、fork、调度、BPF cgroup、rstat、memcontrol、module。启用 Full LTO 后该阶段是 **LLVM IR bitcode**，不是完整链接的手机 Image。 |
| 局部 ABI | 重读真实 `.o.symversions`，并用 `llvm-nm` 校核导出：**207/207** 个唯一 CRC 与 Run 4 一致，其中 **59** 个在 vendor 导入清单中。参见[逐对象及逐符号数据](target-object-crc-evidence.json)。 |
| A/B 负对照 | 同源、同实际编译器与 pahole，直接开启原生 PIDs 不用独立槽时，`kernel/module.o` 只有 **9/16** 个 CRC 相同，`module_layout` 由 `0x0222dd63` 变成 `0x5d2efd73`；用本补丁是 **16/16**，`module_layout` 恢复 `0x0222dd63`。[实际编译对照](native-vs-sidecar-object-evidence.json)。 |
| 关键布局 | 以原始 Run 4 `Image` 中的真实 BTF（SHA-256 与仓库记录的实机 `/sys/kernel/btf/vmlinux` 一致）生成断言，用候选确切配置和 ARM64 编译器检查。14 个结构对应 **563 条尺寸/可寻址字段偏移**；另有 **13 条**公开 ID、四个数组宽度和私有编号/计数断言。**576/576** 编译通过。21 个匿名或位域成员不做单独 `offsetof`；这不等于全内核 BTF 等价。[机器可读结果](target-layout-assertions.json)。 |
| 主机回归 | 29 项构建、基线、ABI 验证器单测与 4 项运行时证据解析测试均通过。严格 C11 编译和普通 fork/线程协议通过。ASan+UBSan 跑过取自实际补丁的访问器/哈希代码，含 64 个分组深度、32 个集合、256 次链表节点操作；此项使用替代布局，不是内核运行。 |
| 实际虚拟机内核 | 以同一个补丁和同款 Android Clang 完整编译并链接**通用 ARM64** 配置，成功在 QEMU 10.0.13 TCG 双核、无网络、无硬盘/主机挂载的客体启动。分别挂载 v1/v2，反复验证父上限 3/叶上限 2、fork/线程拒绝 `EAGAIN`、事件计数、叶准确回滚、授权迁移超限、两兄弟争最后一个名额各 8 轮、释放归零及销毁。v2 的 `clone3(CLONE_INTO_CGROUP)` 独立验证 cap=0 拒绝、cap=1 计入指定目标与祖先、下一次拒绝、退出后容量复用。原始和扩展共三轮、六次独立启动，正常关机，启动日志未见所检查的 WARNING/BUG/panic 标记。 |
| CPU 与 PIDs 并用 | 另启动两个隔离 ARM64 客体，在相同父/子任务范围同时开启两项限制。父/叶应用 50%/25% 配额（period=100000 µs），PIDs 上限均为 1。两个模式都拒绝额外 fork、事件 0→1，约 1.2 秒有界工作中 CPU `nr_throttled` v1 为 0→15、v2 为 0→14；退出计数归零。证明并用生效，不是手机耗电或精确核数基准。 |
| Droidspaces 源码路径 | 额外两个独立 v1/v2 客体实际运行官方 v7.1.0 ARM64 CLI：`--json check` 两者都返回 `pids_limit=1`；极简普通客体未备齐容器全部依赖，不能用这两次当成 `start` 验证。原版上游 `cgroup.c` 等未修改代码链接的驱动程序在同一真实内核把限额 24→16 写入并读回；1 个 worker + 15 个子任务后，下一个 fork 返回 `EAGAIN`（errno 11），`pids.events` 上升，退出后回到 0。另在已卸载测试层级时复现上游清除限额的正常降级分支。因此还须对实际容器读回和施压，不可把“CLI 没报错”视作已限制。 |
| 官方 Droidspaces 整容器 | 在两个另外的 ARM64 普通 Linux 虚拟机启动中，使用官方原版 v7.1.0 ARM64 CLI（二进制 SHA-256：`9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df`）完成 `start → info → run → stop`。两个模式的 `requirements_met=1`；分别以正常 v2、显式 v1 将容器启动为 `--net=none --pids-limit=16`。独立于 CLI 的观察者确认：容器 init 真正加入相应 v1/v2 组、PID 和网络命名空间隔离、Seccomp=2、pids.max=16。空闲有 2 个任务，容器内工作进程成功创建 12 个子任务后下次 fork 得到 errno=11；独立采样在 16 稳定封顶，拒绝事件 0→1，收尾恢复为 2，正常 stop 后 init 与组都消失。通用 VM 没有 Android 用户空间；在此 tmpfs 环境，原版自身采用其默认的 MS_MOVE + chroot 路径，未用特权/宽松模式。首次通用测试配置缺少 FILE_LOCKING 时 CLI 如实拒绝启动；补上设备原已有的正常选项后通过，未删掉保护。[v1 摘录](guest/ordinary-v1.txt) · [v2 摘录](guest/ordinary-v2.txt) · [复现脚本与原始记录](../../tests/pids/vm-droidspaces/ordinary/README.md)。 |

**单独说明：** 仓库历史数据的 401 表示此前 CPU-1 在真机加载的模块数，404 是备有比对记录的模块数；此次重算的是**历史工件**中的 3,063 个匹配导入，零 CRC 冲突。历史文档的 15,459 是 `vmlinux` 导出；把 `mm/zsmalloc` 的 10 个也计入，全量 `Module.symvers` 有 **15,469** 个。10,618 是历史 Run 3/4 的共同具名布局签名；本工具对**单一 Run 4** 识别 10,623 个具名 struct/union、10,644 个变体。以上都没有写成当前候选通过全量比对。[原始基准复核](reference.json)。

## 未完成及发布门槛

1. 尚无完整 **K60 设备配置**的 `Image` + modules + 全量 `Module.symvers`。仓库完整流程预留 18 GiB 输出及至少 8 GiB swap，本云机开始时持久盘只余约 5.6 GiB；没有降级加固、伪造 CRC、删除用户资料或用通用 VM 镜像替代。
2. 因无上述设备完整产物，**未**对候选打出“全部 404 vendor 模块比对、所有 15,469 导出或全量 BTF 通过”的结果。真实 Run 4 的旧 Image 即便附上新补丁与一致的文件清单，新门槛也会按原始内嵌配置拒绝（`BLOCK required: CGROUP_PIDS`）。新离线门槛要求复算 vendor、完整符号/CRC/命名空间、所有既有具名 BTF 直接布局及公开控制器枚举；缺一项就阻断。
3. **K60 Pro 真机启动、Android SELinux/挂载与委派、闭源厂商模块真实加载、CPU 使用限制与 PIDs 并用、休眠、长期压力和回归均未测试。** 先在容量充足的 Linux runner 完成完整设备配置与 ABI 检查，再安排单独授权的真机测试。请勿把源码包或 QEMU 镜像当成可刷 boot。

完整复现步骤在 [`docs/PIDS-1.md`](../../docs/PIDS-1.md)；有界功能探针在 [`tests/pids/`](../../tests/pids/README.md)，客体配置与日志摘录在本目录的 `guest/`。
