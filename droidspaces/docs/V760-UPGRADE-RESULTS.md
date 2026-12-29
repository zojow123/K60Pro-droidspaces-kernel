# Droidspaces 7.6.0 升级执行记录（阶段一，2026-12-29）

状态：已完成并整机重启验收。生产现为 Droidspaces v7.6.0（上游 863eed3ccd）+ 自研 Android-safe 与快速停止补丁，纯 v2 + 原生 pids 委派；未启用 Docker CPU 限额（阶段二未做）。

## 候选二进制
- 源码：`src/`（v7.6.0）+ `patches/android.c.patch`（DS_ANDROID_SAFE：屏蔽 device_config/deviceidle 与 /data remount）、`patches/stop.c.patch`（pidfd 钉住 + 等待 SigBlk，最多半预算/150×20 ms）、`patches/Makefile.patch`（`ANDROID_SAFE=1` 时加 `-DDS_ANDROID_SAFE`）。
- 编译：`make output/droidspaces-aarch64 CC=aarch64-alpine-linux-musl-gcc ANDROID_SAFE=1`，零警告。
- SHA256 `b95330f6d6ffb223b470df6290c7b1ab31df1f659cc7dd6ffbbe182c8b737ddd`，543232 字节，静态 ARM64，xattr `u:object_r:droidspacesd_exec:s0`。

## QEMU 验收（pids5-760/ 的 A/D/E 日志）
- 补丁版 v2 宿主：Docker `cgroup=2 pids=true`，内层 `--pids-limit=8` 生效（探针 LIMIT_OK，宿主 scope `pids.max=8`）。
- 快速停止：10/10 轮立即停止全部 graceful（无 15 s 超时强杀），对比上游 v7.6.0 原版 8/8 超时。
- Android-safe：模拟 Android 环境下 stock 二进制调用 `device_config`/`dumpsys` 6 次，安全版 0 次；`/data remount` 在 VM 未触发，靠代码审计确认（`android_remount_data_suid` 开头直接 return）。

## 生产维护窗口
1. 暂停 guard（PID 17298；首次脚本自匹配误杀了自身 ssh shell，无生产影响，改用精确 argv 匹配后成功）。
2. 同窗口顺序停 `server`（init 14642）、`gpu`（init 15393），再停 daemon 10306；确认无 droidspaces/guard 进程、Pids 目录空。
3. 备份到 `/data/local/Droidspaces-backups/`（K60 `/proc/1/root` 路径同）：
   - `upg6-20261229-1250-bin/`（旧二进制 `35a50cfb…` + 两份旧配置 + manifest，含 xattr/boot_id）
   - `upg6-20261229-1250-cfg-server/`（旧 `dd4d2374…`、desired `c8222159…`）
   - `upg6-20261229-1250-cfg-gpu/`（旧 `0461f5a8…`、desired `dbeea579…`）
4. 激活：二进制 `b95330f6…`，配置删除 `nested_pids=1` 行（server 590→576 字节、gpu 543→529），权限/属主/SELinux 元数据保持（binary `droidspacesd_exec`，config 0644 `system_data_file`）。
5. 启动：daemon v7.6.0（窗口内 PID 19116）、server init 19154、gpu init 20261；启动日志无 `Applying Android system optimizations` / `Ensuring /data is mounted with suid`（安全补丁生效），显示 `Welcome to Droidspaces v7.6.0`，`PIDs: 4096/1024`。
6. 验证：Docker `cgroup=2 pids=true cfs=false`，uptime-kuma healthy，其 scope `pids.max=614`；临时 Alpine 探针 `--pids-limit=8`：第 2 个探针复现 `can't fork: Resource temporarily unavailable`（EAGAIN），第 1 个探针宿主 scope `pids.max=8/current=8`；两个探针已删；8790 health ok；relay 200；跨 guard 周期 PID 不变。
7. 整机重启（`setprop sys.powerctl reboot`）：新 boot_id `10f8b0a4-3376-4e4c-add7-2352d657deab`（旧 `e4a33865…`），开机自动拉起：daemon 1829、guard 3663（bd cmdline 恢复为 busybox sh）、server init ~7516、gpu init ~11216；二进制/配置 SHA 与 xattr 保持；cgroup `pids.max=4096/1024`、`cgroup.controllers=pids`、`subtree_control=pids`；Docker `CGROUP=2 PIDS=true`、uptime-kuma healthy、8790 ok、gpu socket active；`service-check`：server:0 gpu:0 relay:0。
8. 清理：K60 临时工具 `/data/local/tmp/.upg6-tools` 已删；探针全删；备份保留。

## 回滚
- 二进制：`runtime_tx.py rollback --root /proc/1/root/data/local/Droidspaces --backup-dir /proc/1/root/data/local/Droidspaces-backups/upg6-20261229-1250-bin`（需 guard 暂停、daemon/容器停止；工具需重新上传）。
- 配置：`config_tx_760.py rollback --root ... --backup-dir .../upg6-20261229-1250-cfg-{server,gpu} --container {server,gpu}`（需 guard 暂停、daemon/容器停止）。
- 回滚后重启一次回到 7.1.0+补丁状态。

## 产物
- 工具：`runtime_tx.py`、`config_tx_760.py`、`test_upgrade_tx.py`（`ALL_UPGRADE_TX_TESTS_PASS`，含漂移拒绝/故障注入自动回滚/坏备份拒绝）。
- 日志：`window-before.log`、`w1-pause.log`、`w1-pause2.log`、`w2-stop.log`、`w3-daemon.log`、`w4-backup.log`、`w5-activate.log`、`w6-daemon.log`、`w7-server.log`、`w8-gpu.log`、`w9-check.log`、`w10-gpu.log`、`w11-8790.log`、`w12-probe.log`、`w12b-probe.log`、`w13-guard.log`、`w14-stable.log`、`w15-reboot.log`、`w16-afterboot.log`、`w17-services.log`、`w18-probe.log`、`w19-final.log`、`w20-cleanup.log`、`tx-test.log`、`preflight.log`。
