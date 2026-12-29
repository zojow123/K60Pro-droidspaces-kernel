# 方案 C 准备：全 v1 cgroup 布局（Docker 同时原生支持 CPU + PIDs）

## 目标与基线

目标：`server`/`gpu` 内 Docker 同时支持 native `--cpus` 和 native `--pids-limit`，外层继续可限额。当前生产是 v2 PIDs（Docker cgroup v2） + v1 CPU host（Docker CFS=false）；不能直接支持 Docker --cpus。

C 的可行候选路线是**让容器整体走 v1 cgroup（CPU + PIDs + systemd legacy v1）**。VM `v1burn.log` 已验证：

- Docker `cgroup=1 driver=systemd pids=true cfs=true`。
- 同一容器：`--pids-limit=8 --cpus=0.5 /probe` → `pids=8 nano=500000000`，`workers=7 errno=11 LIMIT_OK`，v1 pids scope `pids.max=8 events=max 1`。
- `--pids-limit=8 --cpus=0.5 /burn` → v1 CPU scope quota 50000/period 100000，4s 内 `nr_throttled 36→76`（+40）；清理后 `DS stop` 正常。
- K60 Run6 kernel.config 有 `CONFIG_CGROUP_PIDS=y` 和 `CONFIG_CFS_BANDWIDTH=y`；`kernel/cgroup/pids.c` 同时注册 legacy/default cftypes，所以理论上 K60 内核可把 pids 交给 v1。

这比此前的 hybrid（Docker cgroup v1 CPU + v2 PIDs）更完整：hybrid 的 Docker 会丢弃 --pids-limit，全 v1 在 VM 中两者均实际生效。

## 关键前置约束（必须在 K60 重启前完成）

1. 控制器绑定顺序：必须在启动 daemon/任何 Droidspaces 容器前，将 pids 挂为 v1（例如 root-owned 固定路径 `/data/local/Droidspaces/cgroup/pids` 或模块启动脚本指定路径），且不得先让 cgroup2 的 `cgroup.subtree_control` 启用 pids。当前生产 cgroup2 已经绑定 pids，不能在线切换；需要整机重启。
2. 启动脚本：KernelSU/Magisk 模块 `post-fs-data.sh`/`service.sh`、`k60-container-guard` 与 Droidspaces daemon 的先后顺序需审计；确保 v1 pids 挂载先于任何 `start`。
3. 配置迁移：当前 server/gpu config 含 `nested_pids=1`，与 v1 冲突；迁移时改为 `force_cgroupv1=1`、删除 `nested_pids`、保留 `pids_limit`（可选加 `cpu_quota`/`cpu_period` 做外层 CPU 限额）。需新增/测试配置事务操作并备份当前配置。
4. 全局影响：pids 控制器一旦绑定 v1，cgroup2 全局不再有 pids；所有容器都必须走 v1 模式，任何仍期待 v2 nested PIDs 的脚本/工具都要迁移。`k60-container-guard` 通过 pidfile/CLI 检查，不依赖 cgroup 路径；需在 VM/脚本层面确认。
5. 没有内核/ boot 镜像改动计划；仍保留原版/候选二进制备份与配置回滚。

## 迁移/验证阶段（尚未执行，均需另行明确批准）

### P0 离线预研
- 用 Run6 实际 Image 在 QEMU 或等价的 initramfs 启动确认 K60 内核 v1 pids 挂载/限制；确认 v1 pids 挂载失败时容器拒绝启动而不是静默失去限制。
- 审计模块与 Droidspaces 启动链的 cgroup2/pids 写入点（当前候选 `ds_cgroup_host_bootstrap` 在非 force_v1 时会启用 v2 pids；必须保证首容器为 force_v1 且 v1 pids 已挂载）。
- 修订/新增启动钩子脚本并做 QEMU 冷启动回归：两容器同时启动、restart、stop、guard 自动恢复；Docker CPU burn + PIDs EAGAIN；btrfs/overlay/数据绑定的现有配置不丢失。

### P1 K60 维护窗口（需再次明确指令）
1. 暂停 guard，备份当前 binary、当前 v1-runtime 配置和回滚 metadata（已有 `20261229-1923` 与 config 备份保留）。
2. 停止 server/gpu（同窗口，绝不单独停 gpu），停 daemon，确认 cgroup/pid 退出。
3. 安装只针对 Droidspaces 的 v1 pids 启动钩子/配置：`force_cgroupv1=1`、移除 `nested_pids`、保留 `pids_limit`（若启用 CPU 再写 CPU 阈值）；不刷写 boot/kernel。
4. 整机重启（这是唯一让 pids 控制器从 v2 转 v1 的方式）。重启后确认 SSH/Android 可用、`/sys/fs/cgroup` 不再占用 pids、v1 pids 与 v1 CPU 挂载有效、daemon/server/gpu 正常。
5. 验证：Docker info `cgroup=1 pids=true cfs=true`、临时 `--pids-limit=8 --cpus=0.5` 探针实际限制与清理、Docker uptime-kuma healthy、8790 health、relay 200、两配置哈希和备份一致。

### 回滚
- 若重启后容器/服务异常，保留 Android/SSH 可用时应先停新容器与 daemon，恢复备份配置（`force_cgroupv1=0`、恢复 `nested_pids=1` 等）并移除 v1 pids 启动钩子，再整机重启让 pids 回到 cgroup2；这正是当前生产已证明稳定的 v2 路径。
- 由于该迁移涉及重启和全局控制器绑定，需用户确认维护窗口，并建议确保有可用的设备访问/恢复手段后再执行。

## 当前状态

仅完成 QEMU 全 v1 原型验证与方案文档；K60 生产仍是 v2 PIDs，未改启动脚本、未停服务、未重启、未刷内核。后续需要先做 P0 离线验证与启动钩子实现，再申请 K60 维护窗口。
