# PIDs-3f 生产候选升级与回滚手册

> 2026-12-29 已按用户「切换」指令执行首次生产二进制切换并恢复服务，实际记录见 `SWITCH-RESULTS.md`。本文件作为后续维护/回滚的操作依据；后续再次切换仍须明确批准。

## 结论/边界

候选为 `candidate-droidspaces-aarch64`，SHA256 `35a50cfb5fbc36382e1faf86b77d78ecc1b497107bac7abd0d1571b77ff4903e`，由 PIDs-3e 源码不带 `DS_ANDROID_SAFE` 编译，ELF64 ARM64 静态。它是 stock v7.1.0 行为 + PIDs 嵌套/配置冲突/停止修复，不是 3e 的受限旁路版。生产旧二进制 SHA256 `9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df`。

只替换 `/data/local/Droidspaces/bin/droidspaces`，不改容器 rootfs、不改两份 container.config；本轮不做生产切换。`runtime_tx.py` 只负责预检、备份、替换、回滚，不自动杀进程/停服务。

## 只读核对到的生产约束（2026-12-29，之后须重新检测）

- `server`/`gpu`：`net_mode=nat`、`enable_gpu_mode=1`、`allow_swap=1`、`run_at_boot=1`，无 `pids_limit`/`nested_pids`，启动容器时使用 stock Android 优化。
- 运行方式：KernelSU/ Magisk 模块 `data/adb/modules/droidspaces/post-fs-data.sh` 启动 `bin/droidspaces daemon`；当前 daemon PID 1819。替换二进制后旧进程仍执行旧 inode，必须重建 daemon。
- 可执行文件 SELinux 标签为 `u:object_r:droidspacesd_exec:s0`，不能丢；`runtime_tx.py` 备份/恢复 xattr 并通过 setxattr 校验。
- `k60-container-guard/service.sh`（当时 PID 3633）每 30 秒检查 server/gpu，掉线就自动 `--conf ... start`。维护时必须先暂停该 guard，否则会与人工停止/替换竞争。
- `server` PID 8223、`gpu` PID 11533（只读预检时）；具体值不写死，脚本实时检测。

## 执行前必须获得明确维护窗口批准

1. 确认无训练/签到/其他任务依赖，接受 `server` 与 `gpu` 同时停止（禁止单独停 `gpu`；8790 由 gpu 承载）。
2. 暂停 `k60-container-guard/service.sh`（仅按 `/proc/<pid>/cmdline` 精确匹配，不动无关进程），记录其启动命令用于恢复。不要在 guard 运行时尝试替换。
3. 用现有生产 CLI 正常停止 `server`、`gpu`（同一维护窗口内两者都停），等待退出、无对应 cgroup 与 PID；再停止旧 daemon：核对 PID 文件/命令行后发 SIGTERM，确认抽象 socket 无服务。不要 kill -9 正在运行的容器。
4. 将候选二进制以 root-only 临时文件传到 K60（例如 `/data/local/tmp/.pids3f-candidate`，不覆盖生产文件），核对 SHA256 `35a50...`；运行只读 `runtime_tx.py preflight --root /proc/1/root/data/local/Droidspaces --backup-dir /proc/1/root/data/local/Droidspaces-backups/<new> --candidate <temp> --candidate-sha256 35a50...`（不加 --offline；此命令不会创建备份目录）。必须 `ready_for_activation: true` 且 guard/daemon/containers 均为空。
5. 运行 `runtime_tx.py backup --root /proc/1/root/data/local/Droidspaces --backup-dir /proc/1/root/data/local/Droidspaces-backups/<new>`：只备份旧二进制和两份 config，目录 0700、文件 0600，manifest 记录 SHA/mode/uid/gid/SELinux。不要删旧备份。
6. 运行 `runtime_tx.py activate --root /proc/1/root/data/local/Droidspaces --backup-dir /proc/1/root/data/local/Droidspaces-backups/<new> --candidate <temp> --candidate-sha256 35a50...`（同一候选路径/SHA/新备份目录）。脚本会再次验证原二进制/配置未漂移（防 TOCTOU），保留模式/uid/gid/SELinux，写临时文件+fsync+原子 rename，失败自动回滚。
7. 启动新 daemon：通过宿主根环境执行 `/data/local/Droidspaces/bin/droidspaces daemon`（实际命令应复现模块启动环境/chroot），确认 pidfile 指向新进程、cmdline 使用新路径、`droidspaces mode` 为 daemon、日志无错误。先保持 `nested_pids` 未启用。
8. 启动 `server` 和 `gpu`，验证 Docker 容器 healthy、8790 健康、relay检查、两份配置未变、原版全局行为恢复正常；此时才恢复 guard 脚本并确认其成功启动。

## 失败回滚（同一维护窗口）

1. 若新 daemon/容器异常：按刚才记录的新 daemon/容器 PID，先通过新 CLI 正常停止两容器和新 daemon；不单独停 gpu、不清 rootfs。
2. 确认 guard 仍暂停、daemon/两容器均退出后运行 `runtime_tx.py rollback --root /proc/1/root/data/local/Droidspaces --backup-dir /proc/1/root/data/local/Droidspaces-backups/<new>`（不加 --offline）。脚本校验备份 SHA，原子恢复旧二进制内容和 SELinux 标签/权限。
3. 用旧路径重新启动原版 daemon（原二进制已恢复），按原配置启动 server/gpu（原 `run_at_boot=1` 会用于重启校验），验证 Docker、8790、relay 与配置哈希。确认健康后恢复 guard；保留备份待稳定观察。
4. 若 activate 在脚本内部失败，脚本会尝试自动恢复原文件；仍需重新启动旧 daemon/容器并确认。

## 回滚不是

- 不需要改 kernel/boot、不操作 boot_a、不切槽、不清数据。
- 不自动改/合并配置文件；配置若被其他操作改动，脚本拒绝 activate/rollback 并要求人工处理。

## 后续（未执行）

生产切换成功且稳定后，才另外评估给 server/gpu 写 `nested_pids=1` 和 `pids_limit`，逐容器维护；接着再做 Docker 独立 CPU 与长期压力。
