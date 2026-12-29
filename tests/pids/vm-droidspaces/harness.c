// SPDX-License-Identifier: GPL-3.0-or-later
/* VM-only harness linked to unmodified Droidspaces v7.1.0 cgroup.c, utils.c,
 * pid.c, android/android.c. Not a container boot or substitute runtime. */
#include "droidspace.h"

int ds_log_silent = 0;
char ds_log_container_name[256] = "";
int ds_log_container_fd = -1;

int main(int argc, char **argv)
{
    static struct ds_config cfg;
    long long mem, quota, period, pids;
    int swap_capped;
    char cmdline[512], dir[PATH_MAX];
    const char *name = "pids-test-harness";
    int expected_hierarchy;
    alarm(20);
    if (geteuid() || !argc ||
        read_file("/proc/cmdline", cmdline, sizeof(cmdline)) < 0 ||
        !strstr(cmdline, " pids_ds_probe ") ||
        access("/pids-ds-vm-only", F_OK))
        return 77;
    if (argc != 2 || (strcmp(argv[1],"v1") && strcmp(argv[1],"v2") && strcmp(argv[1],"missing")))
        return 2;
    expected_hierarchy = !strcmp(argv[1],"v1") ? 1 : 2;
    snprintf(cfg.container_name,sizeof(cfg.container_name),"%s",name);
    cfg.pids_limit = 24;
    if (!strcmp(argv[1],"missing")) {
        if (ds_cgroup_ctrl_dir("pids",name,dir,sizeof(dir)) != 0)
            return 1;
        ds_cgroup_apply_limits(&cfg);
        ds_cgroup_get_limits(name,&mem,&quota,&period,&pids,&swap_capped);
        if (cfg.pids_limit != 0 || pids != 0)
            return 1;
        printf("DS_PIDS_SOURCE_PASS missing unavailable cap cleared to 0\n");
        return 0;
    }
    if (!ds_cgroup_has_controller("pids") ||
        ds_cgroup_ctrl_dir("pids",name,dir,sizeof(dir)) != expected_hierarchy) {
        fprintf(stderr,"wrong controller hierarchy\n");
        return 1;
    }
    ds_cgroup_apply_limits(&cfg);
    ds_cgroup_get_limits(name,&mem,&quota,&period,&pids,&swap_capped);
    if (cfg.pids_limit != 24 || pids != 24) {
        fprintf(stderr,"actual apply/readback failed request=%lld current=%lld\n",cfg.pids_limit,pids);
        return 1;
    }
    printf("DS_PIDS_SOURCE_PASS %s requested=24 actual=24 path=%s\n", argv[1],dir);
    /* Exercise the real existing runtime cap lowering and readback. */
    cfg.pids_limit = 16;
    ds_cgroup_apply_limits(&cfg);
    ds_cgroup_get_limits(name,&mem,&quota,&period,&pids,&swap_capped);
    if (cfg.pids_limit != 16 || pids != 16)
        return 1;
    printf("DS_PIDS_SOURCE_PASS %s requested=16 actual=16\n",argv[1]);
    return 0;
}
