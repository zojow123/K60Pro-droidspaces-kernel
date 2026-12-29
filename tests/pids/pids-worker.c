// SPDX-License-Identifier: GPL-2.0-only
/* Bounded cgroup test helper. One held fork child OR one held pthread.
 * No privilege changes, no busy looping.  Commands on stdin, status on stdout.
 * Controller kills this process on timeout; EOF also releases the worker. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static int held_pipe[2] = {-1, -1};
static pid_t child = -1;
static pthread_t thread;
static int thread_active;

static void wait_for_eof(int fd)
{
    char b;
    ssize_t n;
    do {
        n = read(fd, &b, 1);
    } while (n == 1 || (n < 0 && errno == EINTR));
}

static void *thread_main(void *arg)
{
    (void)arg;
    wait_for_eof(held_pipe[0]);
    return NULL;
}

static int release(void)
{
    int rc = 0;
    if (held_pipe[1] >= 0) {
        close(held_pipe[1]);
        held_pipe[1] = -1;
    }
    if (thread_active) {
        rc = pthread_join(thread, NULL);
        thread_active = 0;
    }
    if (child > 0) {
        int status;
        pid_t r;
        do {
            r = waitpid(child, &status, 0);
        } while (r < 0 && errno == EINTR);
        if (r != child || !WIFEXITED(status) || WEXITSTATUS(status))
            rc = ECHILD;
        child = -1;
    }
    if (held_pipe[0] >= 0) {
        close(held_pipe[0]);
        held_pipe[0] = -1;
    }
    return rc;
}

static int attempt(int keep, int want_thread)
{
    int fds[2];
    int rc;
    pid_t pid;
    if (held_pipe[1] >= 0)
        return EBUSY;
    if (pipe(fds))
        return errno;
    held_pipe[0] = fds[0];
    held_pipe[1] = fds[1];
    if (want_thread) {
        rc = pthread_create(&thread, NULL, thread_main, NULL);
        if (rc) {
            release();
            return rc;
        }
        thread_active = 1;
    } else {
        pid = fork();
        if (pid < 0) {
            rc = errno;
            release();
            return rc;
        }
        if (pid == 0) {
            close(fds[1]);
            close(STDIN_FILENO);
            close(STDOUT_FILENO);
            wait_for_eof(fds[0]);
            _exit(0);
        }
        child = pid;
    }
    return keep ? 0 : release();
}

static int guest(void)
{
    /* Fixed upper bound, no unbounded process creation. A missing or ineffective
     * cgroup cap fails rather than increasing the workload to find a limit. */
    enum { MAX_NEW = 32 };
    int pipefd[2];
    pid_t children[MAX_NEW];
    int n = 0, stop_errno = 0, rc = 1;
    if (pipe(pipefd))
        return 1;
    for (; n < MAX_NEW; n++) {
        pid_t p = fork();
        if (p < 0) {
            stop_errno = errno;
            break;
        }
        if (p == 0) {
            close(pipefd[1]);
            wait_for_eof(pipefd[0]);
            _exit(0);
        }
        children[n] = p;
    }
    /* Hold the bounded plateau briefly so the host can verify the actual
     * pids.current reached the requested container cap. */
    if (stop_errno == EAGAIN) {
        const struct timespec pause = { .tv_sec = 1, .tv_nsec = 0 };
        nanosleep(&pause, NULL);
    }
    close(pipefd[1]);
    close(pipefd[0]);
    for (int i = 0; i < n; i++) {
        int status;
        pid_t w;
        do {
            w = waitpid(children[i], &status, 0);
        } while (w < 0 && errno == EINTR);
        if (w != children[i] || !WIFEXITED(status) || WEXITSTATUS(status))
            return 1;
    }
    /* Require at least one successful fork before the controller refuses.
     * Parent will also require actual kernel limit and counter evidence. */
    if (n > 0 && stop_errno == EAGAIN)
        rc = 0;
    printf("{\"spawned\":%d,\"errno\":%d}\n", n, stop_errno);
    return rc;
}

int main(int argc, char **argv)
{
    char cmd[32];
    setvbuf(stdout, NULL, _IOLBF, 0);
    alarm(120);
    if (argc == 2 && argv[1][0] == 'g' && argv[1][1] == '\0')
        return guest();
    if (argc != 1)
        return 2;
    puts("ready");
    while (fgets(cmd, sizeof(cmd), stdin)) {
        int rc;
        switch (cmd[0]) {
        case 'f': rc = attempt(1, 0); break;
        case 't': rc = attempt(1, 1); break;
        case 'F': rc = attempt(0, 0); break;
        case 'T': rc = attempt(0, 1); break;
        case 'r': rc = release(); break;
        case 'q': return release() ? 1 : 0;
        default: rc = EINVAL;
        }
        printf("%d\n", rc);
    }
    return release() ? 1 : 0;
}
