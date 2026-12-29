# PIDs-4 CPU 嵌套可行性研究（K90 offline VM；未部署未改生产）

## 结论

当前 K60 生产内核/容器布局是 cgroup v2 仅持有 pids，CPU 控制器在 cgroup v1（/dev/cpuctl）。在这一拆分下，Docker 29 原生独立 CPU (`--cpus`) 与 Docker 原生独立 PIDs (`--pids-limit`) 不能在同一容器内同时原生可用：

| 容器 cgroup 布局 | Docker cgroup | cfs | pids | 实测 |
|---|---:|---:|---:|---|
| 纯 v2（当前生产） | 2 | false | true | PIDs 原生可用；CPU --cpus 不可用 |
| hybrid（unified v2 + v1 cpu/cpuacct/等） | 1 | true | false | CPU 原生可用；PIDs 被 Docker 丢弃（pids=null、9 workers errno=0） |

因此本轮 **不把 server/gpu 切换为 hybrid**，避免已交付的 Docker 内层 PIDs 能力回退。生产未重启未改配置。

## K60 只读探测（k60-cpu-baseline.log）

- /proc/cgroups: cpu hierarchy2 enabled，pids enabled but v2；host /dev/cpuctl 挂 cpu，/sys/fs/cgroup 挂 cgroup2，cgroup2.controllers 只有 pids。
- server/gpu 内 /sys/fs/cgroup 仅 cgroup2，controllers=pids，subtree_control=pids，无 cpu.max；因此 Docker info pids=true CFS=false。

## Hybrid 原型（compile-time -DDS_HYBRID_CPU；hybrid-cpu-prototype.patch）

仅在 cfg->cpu_quota>0 且 systemd 时使用 tmpfs /sys/fs/cgroup + cgroup2 /sys/fs/cgroup/unified + 多个 v1 控制器挂载（包括 /dev/cpuctl 对应的 cpu），保留 pids 在 v2；systemd 以 hybrid 模式启动。需预先在 host v1 各控制器创建容器组（v1_setup_hybrid），并跳过 v1 pids，防止 pids 从 v2 被移走。原型二进制 SHA256 fce3107c64b0f6f39395eb158ff2d859f499696d6d382fd80228142822e1b122；无宏默认构建也通过，SHA abf560ad…。

VM 实验命令：`droidspaces --rootfs=/fixture --net=none --nested-pids=on --pids-limit=192 --cpus=1 start`。

### CPU 原生验证（hybrid_burn.log）

Docker info `cgroup=1 driver=systemd pids=false cfs=true`；inner `--cpus=0.5` accepted，HostConfig NanoCpus=500000000。
Host `/dev/cpuctl/droidspaces/hybrid/system.slice/docker-...scope` 存在：cpu.cfs_quota_us=50000, period=100000；CPU burn 期间 nr_throttled 15->64（5s）及 3s 内 DELTA=30；外层 v1 quota=1.0（100000/100000）nr_throttled 0，说明限额是内层 Docker scope 生效。HYBRID_CPU_BURN_PASS。

### PIDs 冲突（hybrid2.log）

Hybrid 下端 Docker `pids=false`，`--pids-limit=8` 输出 warning “kernel does not support PIDs limit capabilities or the cgroup is not mounted. PIDs limit discarded.”，HostConfig pids=null。systemd TasksMax 显示默认 1650；手动 set-property TasksMax=9 后 show 报告9，但 host v2 Docker scope 目录没有 pids.max/pids.current 文件，workers=9 errno=0，未产生内层限制。即使手动在容器根 v2 cgroup 写 +pids，systemd hybrid 未继续委派 systemd.slice scope。

## 可选路线（待用户决定，未执行）

1. 保持当前纯 v2 PIDs，另给 server/gpu 设置外层 CPU quota（CPU-1 内核已支持，需维护重启；不提供 Docker 内独立 --cpus）。
2. 为只偏 CPU 隔离的容器提供可选 hybrid 模式（需再处理内层 PIDs 方案，不能直接替换 server/gpu）。
3. 要同时原生支持二者，需要内核层改变 cgroup 控制器分配或 Docker/systemd 对混合层级的支持；仅 Droidspaces 用户空间无法无回退地完成。

## 方案 C 初步验证：全 v1 cgroup 布局（适用于 CPU + PIDs 同时原生支持）

在另一个 QEMU 测试中，使用不带 HYBRID 宏的普通 Droidspaces，以 `--force-cgroupv1 --cpus=1 --pids-limit=192` 启动，并让 host 提供全 v1 cgroup（CPU + PIDs 等）。结果 `v1burn.log`：

- Docker info：`cgroup=1 driver=systemd pids=true cfs=true`。
- 临时容器 `--pids-limit=8 --cpus=0.5 /probe`：HostConfig `pids=8 nano=500000000`，输出 `workers=7 errno=11 LIMIT_OK`；实际 host v1 PIDs scope `pids.max=8 current=1 events=max 1`。
- 同布局 `--pids-limit=8 --cpus=0.5` 运行 `/burn`：host CPU scope `cpu.cfs_quota_us=50000 period=100000`，4 秒内 `nr_throttled 36 -> 76`（+40），说明内层 Docker CPU 带宽限制实际生效。
- 清理后 `DS stop` 正常退出（rc 0）。

结论：若能在 K60 启动时把 pids 控制器留给 v1（而不是开启 cgroup2 pids），全 v1 布局可能同时提供 Docker 原生 CPU 和 PIDs，**无需新增内核代码**；但需要重启和维护窗口，并迁移现有配置（`force_cgroupv1=1`、移除 `nested_pids`、保留 `pids_limit`）。当前生产仍为 v2，未执行。详见 `OPTION-C-PLAN.md`。
