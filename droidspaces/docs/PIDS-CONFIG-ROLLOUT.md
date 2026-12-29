# PIDs-3g/H 同时维护执行结果（2026-12-29）

## 结果：成功启用 server/gpu 外层 PIDs 限额与嵌套委派

用户明确「同时维护」后，K60 Pro boot e4a33865… 未变，生产二进制仍 35a50cfb…，daemon 10306。流程：暂停 guard PID12554；同窗口正常停止 server(旧10384)、gpu(旧11400)，均 rc0 且 cgroup/pidfile 消失；pids_config_tx 预检 ready=true guard/容器均空；分别备份配置（目录 `/data/local/Droidspaces-backups/config-20261229-1933-server`、`...-gpu`，0700/files0600）；原子 activate；启动 server、gpu；恢复 guard。

配置 diff 仅末尾各追加两行（config-diff.txt）：server `nested_pids=1` + `pids_limit=4096`，新 SHA dd4d23749430907f6fbe2f1b8364f33e090a3fac4cac421adff724d424b9b43c；gpu `nested_pids=1` + `pids_limit=1024`，新 SHA 0461f5a8a8072e376432853f24fda5e95875b7b5ae6d87fbdc2b05b97b9b0e4f。原配置备份 SHA 分别 7c3cb663…/83c04107…，rollback 可用。

## 最终状态

- server init 14642、ds-waiter 14641，根 cgroup pids.max 4096、subtree_control=pids、events max0，当前任务约129；system.slice subtree=pids；现有 Docker uptime-kuma scope pids.max=614（systemd 默认可派生值）、events max0。
- gpu init 15393、ds-waiter 15392，根 cgroup pids.max 1024、subtree_control=pids、events max0，当前任务约32；system.slice子树已委派 pids；服务健康。
- 进程 PIDs 跨 guard 恢复周期不变，guard 新 PID 17298，日志无额外自动重启。daemon 10306、二进制和 context/权限未变。
- server docker healthy（uptime-kuma 788420b5cf80），mihomo/ssh active，gpu llama-embed-proxy/ssh/8790 health ok，relay 200，最终 `server:0 gpu:0 relay:0`。

## 真实 Docker 内层 PIDs 限额验证（临时、无网络、只读、cap-drop ALL）

使用生产 server 内现有 alpine 镜像创建临时容器，`--pids-limit=8`，期间不接触生产 uptime-kuma：
- 第一个临时容器：实际 `HostConfig.PidsLimit=8`；shell fork 报 `/bin/sh: can't fork: Resource temporarily unavailable`，容器退出码2。
- 第二个临时容器：容器运行中读取对应 systemd scope `/sys/fs/cgroup/droidspaces/server/system.slice/docker-<id>.scope`，实际 `pids.max='8'`，`pids.current='3'`，`pids.events='max 40'`，后续 docker exec 被 OCI runtime 拒绝。证明内层 Docker scope 限额实际生效，而非仅 Docker info 显示能力。
- 两个临时容器已 `docker rm -f`，`docker ps -a` 仅余生产 uptime-kuma。生产 outer `pids.events` 仍 max0，未误触发外层限额。

说明：此验证不是对生产 uptime-kuma 设置限额，也没有改 Docker CPU；CFS=false 仍待后续。临时容器执行方式导致精确成功子进程计数不等同 QA /docktest，但 cgroup max/events 和 fork refused 已确认限制生效。

## 清理/回滚

临时工具目录 /data/local/tmp/.pids3g-tools-20261229-1933 已删除，配置文件/备份保留。若后续回滚某个容器的 PIDs 配置：重传 pids_config_tx.py+runtime_tx.py，维护窗暂停 guard，正常停止目标容器（gpu 维护需与 server 同窗口，不单独停 gpu），在 stopped 状态运行 pids_config_tx rollback 使用对应 config-20261229-1933-* 备份，随后重启容器并恢复 guard；无需改内核或二进制。
