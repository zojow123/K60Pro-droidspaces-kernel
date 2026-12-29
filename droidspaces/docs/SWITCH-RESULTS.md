# PIDs-3f 生产切换执行记录（2026-12-29）

## 结果：成功切换并稳定运行

K60 Pro（socrates），boot `e4a33865-15dc-4173-9f44-3230594bd240` 未变；生产 `/data/local/Droidspaces/bin/droidspaces` 已由 stock SHA `9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df` 原子切换为候选 SHA `35a50cfb5fbc36382e1faf86b77d78ecc1b497107bac7abd0d1571b77ff4903e`（545280 字节、0755、root:root、SELinux `u:object_r:droidspacesd_exec:s0`）。

执行步骤按顺序：暂停 `k60-container-guard`；正常停止 `server`（旧 PID 8223，rc0、cgroup/pidfile 清理）；正常停止 `gpu`（旧 PID 11533，rc0、cgroup/pidfile 清理）；SIGTERM 停止旧 daemon（PID 1819）；事务预检返回 ready=true、guard/daemon/containers 均为空；备份至 `/data/local/Droidspaces-backups/20261229-1923`；原子 activate；启动新 daemon（PID 10306，cmdline 为 `/data/local/Droidspaces/bin/droidspaces daemon`，exe 新文件，上下文 `u:r:droidspacesd:s0`，`droidspaces mode` 输出 daemon）；通过 daemon 依次启动 server、gpu；恢复 k60-container-guard。

切换后：server init PID 10384，gpu init PID 11400；等待并跨越 guard 周期后 PID 不变，guard 日志无新自动重启。两种配置 SHA 完全不变（server `7c3cb663…`，gpu `83c04107…`），仍 net_mode=nat、无 nested_pids、无 pids_limit、run_at_boot=1。容器 rootfs/config 未编辑。

服务健康：server docker healthy（uptime-kuma `788420b5cf80`）、server mihomo/ssh 等 active、gpu `llama-embed-proxy`/ssh active、8790 health ok、relay 200。Docker info 现为 `pids=true CFS=false version=29.1.3`，cgroup 外层 pids.max=max（未启用限额）；这是重启后观察，不代表已验证生产限额启用或 Docker CPU。

备份目录保留在 K60 `/data/local/Droidspaces-backups/20261229-1923`（SSH 根路径 `/proc/1/root/data/local/...`），0700/文件0600：旧 binary、server/gpu config、manifest（原始元数据含 SELinux context）、activated 状态；备份原始二进制 SHA 与旧版本一致。临时候选与事务脚本 `/data/local/tmp/.pids3f-*` 已删除。

若需回滚：重新上传 `runtime_tx.py`；在明确维护窗口暂停 guard、正常停止 server+gpu（同一窗口，勿单独停 gpu）、停新 daemon；确认 stopped 后运行 rollback（root `/proc/1/root/data/local/Droidspaces`，backup-dir `/proc/1/root/data/local/Droidspaces-backups/20261229-1923`）；之后用恢复的原版二进制启动 daemon/server/gpu 并验证，恢复 guard。本次未执行回滚。

未启用 nested_pids/pids_limit，未测试 Docker 限额、长期稳定性；PIDs-1 Run6 内核未改动。
