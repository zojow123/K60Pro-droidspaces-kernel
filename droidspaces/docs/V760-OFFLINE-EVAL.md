# Droidspaces v7.6.0 离线评估（K90 QEMU，2026-12-29）

生产未动：K60 仍为 PIDs-3f 二进制 `35a50cfb…` + 7.1.0 基线补丁，boot `e4a33865…`，server/gpu/relay 正常。

## 构建
- 上游 `ravindu644/Droidspaces-OSS` tag `v7.6.0`（commit `863eed3ccd`），源码副本 `src/`。
- `make output/droidspaces-aarch64 CC=aarch64-alpine-linux-musl-gcc`，编译零警告。
- 二进制 SHA256 `0318521ab0051787876690cd8731d2cb0b30e8ab7df05851fb0f29acbd080d36`，543528 字节，静态 ARM64，已 strip。
- 未应用任何自研补丁，纯上游。

## VM 环境
- QEMU aarch64 `-machine virt` TCG，内核 `../vm2/Image` 6.18.71，initramfs = `../pids3b/init.cpio`（含 systemd + dockerd 29.1.3 + 探针镜像）叠加 `/droidspaces`（7.6.0）与新 `/entry`。
- 探针：`docker run --pids-limit=8` 内执行 `/probe`，`workers=7 errno=11` 表示进程数被 8 限制；`workers≈190` 表示只受外层限制。

## 结果

| 场景 | 宿主布局 | 启动参数 | 结果 |
|---|---|---|---|
| A / A2 | cgroup2 宿主（cpu 绑 v1，模拟 K60） | `--pids-limit=192` | Docker `cgroup=2 driver=systemd pids=true cfs=false`；内层 `--pids-limit=8` 进 HostConfig `pids=8 nano=0`；探针 `workers=7 errno=11 LIMIT_OK`；宿主 scope `/sys/fs/cgroup/droidspaces/v2test/system.slice/docker-<id>.scope` 的 `pids.max=8`、`pids.current=1`、`pids.events=max 0`；外层容器 `pids.max=192`、`cgroup.controllers=pids`、`cgroup.subtree_control=pids` |
| B / B2 | pids 未绑 cgroup2（v1 空闲），cpu 绑 `/dev/cpuctl` | `--force-cgroupv1 --pids-limit=192 --cpus=1` | 上游自动补挂 v1 pids（`/var/lib/Droidspaces/cgroup/pids`）；Docker `cgroup=1 driver=systemd pids=true cfs=true`；内层 `pids=8 nano=500000000`；探针 `LIMIT_OK`；burn 容器 CPU scope `cfs_quota_us=50000/100000`，8 秒内 `nr_periods 47→87`、`nr_throttled 13→53`、`throttled_time` 增约 1.91 s；pids scope `pids.max=8`、`pids.events=max 0` |
| C | 先 `echo +pids > /sys/fs/cgroup/cgroup.subtree_control`（模拟 Android 已把 pids 绑到 v2） | `--force-cgroupv1 --pids-limit=192 --cpus=1` | 无 v1 pids 层级可挂；Docker `cgroup=1 pids=false cfs=true`，报 `PIDs limit discarded`，`HostConfig pids=null`，探针 `workers=9 errno=0`（无上限）；但 7.6.0 仍将外层 `pids.max=192` 写到 cgroup2 容器目录 |

原始日志：`A.log` `A2.log` `B.log` `B2.log` `C.log`（含启动输出与宿主 cgroup 转储）。

## 结论

1. **v2 宿主下上游已原生实现类似 `nested_pids` 的委派**：只要配置了 `pids_limit`，7.6.0 会把 pids 控制器下放到容器 cgroup2 并让容器内 Docker 的 `--pids-limit` 真实生效（场景 A/A2）。自研 `nested_pids` 补丁在升级后可废弃。
2. **全 v1 + Docker CPU/PIDs 原生可用**：7.6.0 自带 `--force-cgroupv1` 和缺失 v1 层级补挂；只要启动时 pids 尚未被 cgroup2 占用，Docker 既拿到独立 `pids.max=8`，也拿到 `50000/100000` CPU 配额并真的被节流（场景 B/B2）。自研 hybrid CPU 原型不需要。
3. **方案 C 的启动期钩子仍然必需**：K60 上 Android 启动后 pids 已属于 cgroup2，此状态下 `--force-cgroupv1` 会失去 Docker 内层 PIDs（场景 C）。与 `OPTION-C-PLAN` 的判断一致；升级 7.6.0 不会省掉这一步，但省掉了自写 v1 CPU 配额代码。
4. **Android 安全旁路仍要自己补**：7.6.0 源码仍执行 `cmd device_config set_sync_disabled_for_tests`、`dumpsys deviceidle disable`、`mount -o remount,suid /data`。
5. 未验证：7.6.0 是否已修复我们 3c 的“立即 stop 信号竞态”；A2 结束 stop 时出现一次 graceful stop 超时转 SIGKILL（VM 含 dockerd 负载，不能据此定性）。升级前需单独回归。
6. 配置层面：7.6.0 没有 `nested_pids` 键，该行会作为未知键被保留但忽略；`pids_limit`、`force_cgroupv1`、`cpu_quota`、`cpu_period` 是原生键。

## 升级建议

值得升级，但按维护窗口做：
- 升级到 7.6.0（或之后版本），需重做 Android-safe 守卫补丁，重新验证 server/gpu 的 NAT、GPU 透传、Docker、8790、relay；升级后需重启一次。
- 若同时要做 Docker CPU 限额：走 7.6.0 原生 `--force-cgroupv1` + 启动期把 pids 绑到 v1 的钩子，配置改为 `force_cgroupv1=1`、删除 `nested_pids`、保留 `pids_limit`，按需设 `cpu_quota/cpu_period`。
- 回滚：保留现有 7.1.0+补丁二进制与原配置备份（`/data/local/Droidspaces-backups/`），回滚同一窗口内完成。

## D：快速停止回归（v7.6.0，2026-12-29）

工具：`../pids3b/toggle.cpio` 小 rootfs（systemd、无 Docker）+ `guestD/entry`；`DS start` 返回后立即 `DS stop`，共 10 轮（前 8 轮立即，后 2 轮 sleep 2 对照）。

| 轮次 | 模式 | 结果 | 耗时 |
|---|---|---|---|
| 1–8 | 立即停止 | 全部 `Graceful stop timed out, sending SIGKILL...`，rc=0 | 16.07–16.31 s |
| 9–10 | 延迟 2 s | 正常 graceful | 0.76–0.86 s |

结论：**上游 v7.6.0 仍未修复 PIDs-3c 发现的立即停止信号竞态**（systemd 尚未置 SigBlk 时收到停止信号→等满 15 s→SIGKILL）。升级时必须把 `systemd-stop.patch`（pidfd 钉住 + 等 SigBlk，最多半预算/150×20 ms）移植到 7.6.0 的 `src/container/stop.c`（现位置：`ds_container_request_halt()` 后 20 ms poll 循环，第 195–214 行）。

日志：`D.log`。
