# Droidspaces 7.1.0+补丁 -> 7.6.0 升级方案（草案，未执行）

状态：仅方案，K60 生产未变（仍为 7.1.0 基线 + 3c/3e/3f 补丁二进制 `35a50cfb…`）。依据：`../pids5-760/RESULTS.md`（A/A2/B/B2/C/D）与 `../pids4cpu/OPTION-C-PLAN.md`。

## 0. 结论

- 目标版本：上游 `v7.6.0`（commit `863eed3ccd`，2026-12-16）。
- 分两阶段，**阶段二需单独授权**：
  - **阶段一（建议先做）**：升级 7.6.0 + 移植 Android-safe 与快速停止补丁，保持 v2 宿主 + 原生 pids 委派（server 4096 / gpu 1024），配置去掉 `nested_pids`。不启用 Docker CPU 限额。
  - **阶段二（可选）**：切换到全 v1（`force_cgroupv1=1` + 启动期绑 pids 到 v1 钩子），启用 Docker CPU 限额。
- 两个阶段都要整机重启一次（上游 7.6.0 明确要求更新后重启一次；且重启才是生产验收的一部分）。

## 1. 补丁处理清单

| 自研补丁 | 7.6.0 状态 | 处理 |
|---|---|---|
| `nested-pids` | 上游原生委派已覆盖（RESULTS A/A2：Docker 独立 `pids.max=8` 生效） | **废弃**，不移植 |
| `hybrid-cpu-prototype` | 无用（B/B2 证明原生 `--force-cgroupv1` 即可全 v1） | **废弃**，不移植 |
| `android-safe`（3e） | 源码仍有全局副作用（见第 2 节） | **移植**：只需屏蔽 3 处副作用，不要照搬 3e 的预委派隔离分支（生产需要 7.6.0 自己写 cgroup2 委派） |
| `systemd-stop`（3c） | D 测试：立即停止 8/8 超时 15 s 转 SIGKILL，2/2 延迟 2 s 正常 | **移植**到 7.6.0 `src/container/stop.c`（在 `ds_container_request_halt()` 后先 pidfd 钉住 + 等 SigBlk 置位，最多半预算/150×20 ms，再进入现有 20 ms 轮询） |
| 方案 C 启动钩子 | 7.6.0 无（C 测试：pids 已被 cgroup2 占用时 force-cgroupv1 失去 Docker 内层 PIDs） | 阶段二再写，先用 QEMU 验证钩子时序 |

## 2. 7.6.0 Android 全局副作用位置（移植 Android-safe 的靶点）

| 位置 | 行为 | 建议 |
|---|---|---|
| `src/container/start.c:431–435`（`android_optimizations(1)` fork） | `cmd device_config put activity_manager max_phantom_processes 2147483647`、`cmd device_config set_sync_disabled_for_tests persistent`、`dumpsys deviceidle disable` | 屏蔽（空操作） |
| `src/container/start.c:473`（`android_remount_data_suid()`） | `mount -o remount,suid /data` | 屏蔽 |
| `src/container/cleanup.c:23`（`android_optimizations(0)`） | 恢复 `32`/`none`/`enable` | 屏蔽（避免覆盖用户手动设置） |
| `src/cgroup/mount.c` `ds_cgroup_host_bootstrap()` | 若 `/sys/fs/cgroup` 未挂 cgroup2 会尝试挂载 | 窗口前只读核对 K60 `/sys/fs/cgroup` 挂载形态；若已是 cgroup2（当前 pids 在 cgroup2）则无需动，慎改 |
| `src/cgroup/lifecycle.c:47–64` | 向 `/sys/fs/cgroup/cgroup.subtree_control` 和 `droidspaces/cgroup.subtree_control` 写控制器 | **保留**（pids 委派依赖它）；与当前生产一致 |
| `src/net/*`（`dns.c:66`、`route/policy.c:294`、`route/monitor.c`） | 写/维持 `ip_forward=1` | 保留（`net=nat` 需要，当前 7.1.0 同样有） |
| `src/security/selinux.c` | 配置需要时临时 permissive，退出时仅在确实切换过时恢复 | 保留（7.6.0 已加固）；确认配置 `selinux_permissive=0` |

## 3. 配置与事务工具

`server` / `gpu` 配置变更（阶段一）：

```diff
-nested_pids=1
```
其余键不动：`pids_limit=4096`/`1024`、`net_mode=nat`、`enable_gpu_mode=1`、`allow_swap=1`、`run_at_boot=1`、`force_cgroupv1=0`（缺省）。

阶段二再加：`force_cgroupv1=1`、按需 `cpu_quota`/`cpu_period`（外层配额）。

工具准备：
- `runtime_tx.py`：替换候选二进制 SHA 为 7.6.0+补丁静态 ELF 的 SHA（编译后冻结），继续拒绝漂移、保留 xattr/元数据、原子替换；生产仅允许非 `--offline` 模式。
- 新增配置事务脚本（或扩展 `pids_config_tx.py`）：只删除 `nested_pids` 行（阶段二加 `force_cgroupv1=1` 和 `cpu_quota`/`cpu_period`），保留其余内容与权限/元数据，离线测试 + K60 只读 preflight。
- 7.6.0 未知键行为：`nested_pids` 若不删会被当未知行保留并忽略；建议显式删掉避免困惑。

## 4. 维护窗口步骤（阶段一）

1. 只读快照：boot_id、内核、binary/config SHA 及 xattr、daemon/guard PID、容器 init/waiter PID、`/sys/fs/cgroup/droidspaces/{server,gpu}` 的 `pids.max/current/events/subtree_control`、Docker/8790/relay 健康、`/sys/fs/cgroup` 挂载与 `cgroup.controllers`。
2. 暂停 `k60-container-guard`。
3. 同窗口正常停止 `server` 再 `gpu`（不单独停 `gpu`），再停 daemon。
4. 备份：二进制 + 两份配置到 `/data/local/Droidspaces-backups/upgrade-<时间戳>/`（含 xattr/manifest，权限 0700/0600）。
5. preflight：候选 SHA/大小/类型、备份 SHA、配置转换结果、拒绝漂移（任何一项不符即中止）。
6. 原子激活：写候选二进制（保留 SELinux xattr `u:object_r:droidspacesd_exec:s0`）→ 替换两份配置（去 `nested_pids`）。
7. 启 daemon → 等 socket → 启 `server`、`gpu` → 恢复 guard。
8. 验收：
   - daemon/guard 常驻；容器 init/waiter PID；配置 SHA
   - cgroup：`pids.max=4096`/`1024`、`cgroup.subtree_control` 含 `pids`、`pids.events` 无异常飙升
   - 真实 Docker 临时探针（`--pids-limit=8 --network=none --read-only --cap-drop=ALL`）→ 探针 `errno=11`、宿主 scope `pids.max=8`、`events max>0`，随后删除探针
   - Docker healthy、8790 health、relay 200、NAT/SSH 正常、GPU 透传可用
   - 跨至少 2 个 guard 周期 PID 不变
   - 整机重启：boot 后 `run_at_boot` 自动拉起、xattr 保留、cgroup 限额与探针复测、8790/relay 恢复
9. 回滚（同窗口内）：停新容器与 daemon → 恢复 `35a50cfb…` 二进制和旧配置（含 `nested_pids=1`）→ 启 daemon、容器、guard → 验证（预计停机 < 2 分钟）。

## 5. 阶段二要点（单独确认）

- 新增启动钩子（KernelSU/Magisk 模块脚本）：必须在 Android 将 `pids` 控制器绑定到 cgroup2 之前，把 pids 绑到 v1（例如早期写 v1 pids 层级挂载）；钩子失败不得阻断开机，并保持 `force_cgroupv1=0` 回退路径。
- 时序风险：需要先确认 Android init 何时写 `+pids`（可选 post-fs-data 或更早钩子），并用冷启动反复验证；QEMU 无法完全模拟 Android 启动时序，最终需真机冷启动验收。
- 配置 `force_cgroupv1=1` 后，容器内 systemd/Docker 转为 v1 cgroup，Docker `--cpus`/`--pids-limit` 均可用（B/B2 已验证）；需重新验证 Docker、8790、GPU、NAT。
- 若阶段二失败：恢复 `force_cgroupv1=0`、删 `cpu_quota/cpu_period`、停用钩子，重启回到阶段一的 v2 委派。

## 6. 未决/风险

- 7.6.0 二进制尚需带两个补丁重新编译、冻结 SHA、在 QEMU 重跑 A/B/D 式验收。
- A2 结束 stop 时在带 dockerd 的 VM 里出现一次 graceful 超时转 SIGKILL；待快速停止补丁移植后重测确认。
- 生产 `/sys/fs/cgroup`、挂载与控制器布局需窗口前只读审计。
- 上游 7.6.0 安全公告：更新后需重启一次；当前不安装外部 rootfs 压缩包，风险窗口有限。

## 7. 待确认

1. 维护窗口时间（需要整机重启一次，server/gpu 中断数分钟）。
2. 只做阶段一，还是阶段二（Docker CPU 限额）同窗口一起做。
