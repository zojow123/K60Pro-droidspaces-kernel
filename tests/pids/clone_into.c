// SPDX-License-Identifier: GPL-2.0-only
// Isolated v2 functional probe. No mounts; at most one held task and one attempted task.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/magic.h>
#include <linux/sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static int readn(int d, const char *name, int is_event) {
 char buf[128]; int v=-1; int fd=openat(d,name,O_RDONLY|O_CLOEXEC); if(fd<0)return -1;
 ssize_t n=read(fd,buf,sizeof buf-1); close(fd); if(n<=0)return -1;buf[n]=0;
 if(sscanf(buf,is_event?"max %d":"%d",&v)!=1)return -1;
 return v;
}
static int setmax(int d, char n) {int f=openat(d,"pids.max",O_WRONLY|O_CLOEXEC);if(f<0)return -1;int ok=(write(f,&n,1)==1);close(f);return ok?0:-1;}
static int reap(pid_t p) {int s;pid_t r;do r=waitpid(p,&s,0);while(r<0&&errno==EINTR);return r==p&&WIFEXITED(s)&&WEXITSTATUS(s)==0?0:-1;}
static int count(int d,int want){for(int i=0;i<50;++i){if(readn(d,"pids.current",0)==want)return 0;usleep(20000);}return -1;}
static pid_t create(int dir, int readfd, int writefd) {
 struct clone_args a={.flags=CLONE_INTO_CGROUP, .exit_signal=SIGCHLD,.cgroup=(uint64_t)dir};
 pid_t p=(pid_t)syscall(SYS_clone3,&a,sizeof a);
 if(p==0){char c;ssize_t n=0;if(writefd>=0)close(writefd);if(readfd>=0){do n=read(readfd,&c,1);while(n<0&&errno==EINTR);}_exit(n<0?2:0);}return p;
}
int main(int argc,char **argv){
 if(argc!=3||strcmp(argv[1],"--disposable")!=0){fputs("usage: clone-into --disposable <empty delegated v2 parent>\n",stderr);return 2;}
 int ret=1,d=-1,pipefd[2]={-1,-1},parent=-1;pid_t held=-1,extra=-1;struct statfs fs;char sub[4096];const char *stage="parent";
 parent=open(argv[2],O_DIRECTORY|O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
 if(parent<0||fstatfs(parent,&fs)<0||fs.f_type!=CGROUP2_SUPER_MAGIC||readn(parent,"pids.current",0)!=0)goto done;
 int n=snprintf(sub,sizeof sub,"%s/pids-clone3-XXXXXX",argv[2]);if(n<=0||(size_t)n>=sizeof sub||!mkdtemp(sub))goto done;
 d=open(sub,O_DIRECTORY|O_RDONLY|O_CLOEXEC|O_NOFOLLOW);if(d<0)goto cleanup;
 stage="cap=0 rejects clone directly into destination";if(setmax(d,'0')||count(d,0))goto cleanup;int before=readn(d,"pids.events",1);if(before<0)goto cleanup;
 errno=0;extra=create(d,-1,-1);if(extra!=-1||errno!=EAGAIN||count(d,0)||readn(d,"pids.events",1)<=before)goto cleanup;
 stage="cap=1 charges destination";if(setmax(d,'1')||pipe2(pipefd,O_CLOEXEC))goto cleanup;
 held=create(d,pipefd[0],pipefd[1]);if(held<=0||count(d,1)||count(parent,1))goto cleanup;
 stage="second clone rejected with no leaked charge";errno=0;extra=create(d,-1,-1);if(extra!=-1||errno!=EAGAIN||count(d,1))goto cleanup;
 close(pipefd[1]);pipefd[1]=-1;stage="release";if(reap(held))goto cleanup;held=-1;if(count(d,0)||count(parent,0))goto cleanup;
 stage="capacity reusable";extra=create(d,-1,-1);if(extra<0||reap(extra))goto cleanup;extra=-1;if(count(d,0))goto cleanup;
 ret=0;
cleanup:
 if(pipefd[1]>=0)close(pipefd[1]);
 if(pipefd[0]>=0)close(pipefd[0]);
 if(extra>0)(void)reap(extra);
 if(held>0)(void)reap(held);
 if(d>=0)close(d);
 if(rmdir(sub)){perror("remove own subgroup");ret=1;}
done:
 if(parent>=0)close(parent);
 if(ret){fprintf(stderr,"clone3 destination test FAILED: %s\n",stage);return ret;}
 puts("PIDS_VM_CLONE_INTO_PASS: cap=0 rejects, target+ancestor charged, second EAGAIN, release/reuse");return 0;
}
