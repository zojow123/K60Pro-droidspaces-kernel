// SPDX-License-Identifier: GPL-2.0-only
// For the isolated guest only: a single bounded task plus one rejected fork.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <sys/wait.h>
#include <unistd.h>
int main(void)
{
    struct timespec start, now;
    volatile uint64_t acc = 0;
    alarm(4);
    pid_t pid = fork();
    if (pid == 0) _exit(0);
    if (pid > 0) {
        int status;
        while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
        fputs("unexpected successful fork\n", stderr);
        return 1;
    }
    if (errno != EAGAIN) { perror("fork"); return 1; }
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return 1;
    do {
        for (unsigned int k=0; k<4096; ++k) acc += k;
        if (clock_gettime(CLOCK_MONOTONIC, &now)) return 1;
    } while ((now.tv_sec-start.tv_sec)*1000000000LL + now.tv_nsec-start.tv_nsec < 1200000000LL);
    alarm(0);
    puts("PIDS_VM_CPU_WORKER_PASS: EAGAIN and bounded work");
    return 0;
}
