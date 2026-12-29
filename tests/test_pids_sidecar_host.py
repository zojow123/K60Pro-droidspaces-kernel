#!/usr/bin/env python3
"""Compile the *actual patched accessor/hash code* with stand-in object types.

This is a bounded host storage/iteration regression, not a kernel build or
cgroup runtime test. Requires a pinned, patched ACK source via --kernel.
"""
import argparse
import os
import pathlib
import subprocess
import tempfile

HARNESS_HEAD = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdbool.h>
#define __rcu
#define CGROUP_SUBSYS_COUNT 7
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
#define struct_size(p, memb, n) (sizeof(*(p)) + sizeof((p)->memb[0]) * (n))
typedef uint64_t u64;
struct list_head { struct list_head *next, *prev; };
struct cgroup_subsys_state { int marker; };
struct cgroup_subsys { int id; };
struct cgroup_root;
struct cgroup {
    struct cgroup_root *root;
    int level;
    struct cgroup_subsys_state *subsys[CGROUP_SUBSYS_COUNT];
    struct list_head e_csets[CGROUP_SUBSYS_COUNT];
    uint64_t legacy_canary;
    u64 ancestor_ids[];
};
struct cgroup_root {
    struct cgroup cgrp;
    u64 cgrp_ancestor_id_storage;
    uint64_t legacy_root_canary;
};
struct css_set {
    struct cgroup_subsys_state *subsys[CGROUP_SUBSYS_COUNT];
    struct list_head e_cset_node[CGROUP_SUBSYS_COUNT];
    uint64_t legacy_canary;
};
static struct cgroup_root cgrp_dfl_root;
static struct css_set init_css_set;
"""
HARNESS_TAIL = r"""
static struct cgroup_subsys fake_subsys[CGROUP_SUBSYS_COUNT_ALL];
static struct cgroup_subsys *cgroup_subsys[CGROUP_SUBSYS_COUNT_ALL];
static void initialize_subsys(void)
{
    for (int i=0; i<CGROUP_SUBSYS_COUNT_ALL; i++) {
        fake_subsys[i].id=i;
        cgroup_subsys[i]=&fake_subsys[i];
    }
}
static void list_init(struct list_head *h) { h->next=h->prev=h; }
static bool list_empty(struct list_head *h) { return h->next==h; }
static void list_add_tail(struct list_head *n, struct list_head *h)
{
    n->next=h; n->prev=h->prev; h->prev->next=n; h->prev=n;
}
static void list_del(struct list_head *n)
{
    n->prev->next=n->next; n->next->prev=n->prev;
}
static void list_move_tail(struct list_head *n, struct list_head *h)
{
    list_del(n); list_add_tail(n,h);
}

static void check_cgroup(struct cgroup *cg)
{
    struct cgroup_subsys_state a[CGROUP_SUBSYS_COUNT_ALL];
    cg->legacy_canary=UINT64_C(0xfeed1234cafeabcd);
    for (int i=0; i<CGROUP_SUBSYS_COUNT_ALL; ++i) {
        a[i].marker=i;
        cgroup_css_at(cg,i)=&a[i];
        assert(cgroup_css_at(cg,i)->marker==i);
        list_init(cgroup_ecsets(cg,i));
        assert(list_empty(cgroup_ecsets(cg,i)));
        if(i<CGROUP_SUBSYS_COUNT) {
            assert(cgroup_ecsets(cg,i)==&cg->e_csets[i]);
            assert(&cgroup_css_at(cg,i)==&cg->subsys[i]);
        }
    }
    assert(cg->legacy_canary==UINT64_C(0xfeed1234cafeabcd));
    for (int i=0;i<CGROUP_SUBSYS_COUNT_ALL;i++)
        cgroup_css_at(cg,i)=NULL;
}

static void check_cset(struct css_set *cset)
{
    struct cgroup_subsys_state a[CGROUP_SUBSYS_COUNT_ALL], other;
    struct cgroup_subsys_state *template[CGROUP_SUBSYS_COUNT_ALL];
    cset->legacy_canary=UINT64_C(0xdeadc0de12345678);
#ifdef CONFIG_CGROUP_PIDS_K60_KABI
    cset_pids_slot(cset)->owner=cset;
#endif
    for(int i=0;i<CGROUP_SUBSYS_COUNT_ALL;i++) {
        a[i].marker=i;
        template[i]=&a[i];
        cset_css(cset,i)=template[i];
        assert(cset_css(cset,i)->marker==i);
        assert(cset_from_ecset_node(cset_ecset_node(cset,i),i)==cset);
        if(i<CGROUP_SUBSYS_COUNT) {
            assert(cset_ecset_node(cset,i)==&cset->e_cset_node[i]);
            assert(&cset_css(cset,i)==&cset->subsys[i]);
        }
    }
    assert(css_set_hash(template,NULL)==css_set_hash(NULL,cset));
    unsigned long h=css_set_hash(NULL,cset);
    cset_css(cset,CGROUP_SUBSYS_COUNT_ALL-1)=&other;
    assert(h!=css_set_hash(NULL,cset));
    assert(cset->legacy_canary==UINT64_C(0xdeadc0de12345678));
    for(int i=0;i<CGROUP_SUBSYS_COUNT_ALL;i++) cset_css(cset,i)=NULL;
}

int main(void)
{
    initialize_subsys();
    cgrp_dfl_root.cgrp.root=&cgrp_dfl_root;
    cgrp_dfl_root.legacy_root_canary=55;
    check_cgroup(&cgrp_dfl_root.cgrp);
    assert(cgrp_dfl_root.legacy_root_canary==55);

    struct cgroup_root *legacy_root=calloc(1,CGROUP_ROOT_ALLOC_SIZE);
    assert(legacy_root);
    legacy_root->cgrp.root=legacy_root;
    legacy_root->legacy_root_canary=77;
    check_cgroup(&legacy_root->cgrp);
    assert(legacy_root->legacy_root_canary==77);

    for(int depth=1;depth<=64;depth++) {
        size_t bytes=struct_size((struct cgroup *)NULL, ancestor_ids, depth+1);
#ifdef CONFIG_CGROUP_PIDS_K60_KABI
        bytes+=sizeof(struct cgroup_pids_slot);
#endif
        struct cgroup *g=calloc(1,bytes);
        assert(g);
        g->level=depth;
        g->root=legacy_root;
        for(int j=0;j<=depth;j++) g->ancestor_ids[j]=(u64)(1+j);
        check_cgroup(g);
#ifdef CONFIG_CGROUP_PIDS_K60_KABI
        assert((uintptr_t)cgroup_pids_slot(g) % _Alignof(struct cgroup_pids_slot)==0);
        assert((char *)cgroup_pids_slot(g)>=(char *)&g->ancestor_ids[depth+1]);
        assert((char *)(cgroup_pids_slot(g)+1)==(char *)g+bytes);
#endif
        for(int j=0;j<=depth;j++) assert(g->ancestor_ids[j]==(u64)(1+j));
        free(g);
    }

    check_cset(&init_css_set);
    struct css_set *sets[32];
    sets[0]=&init_css_set;
    for(int n=1;n<32;n++) {
        sets[n]=calloc(1,CSS_SET_ALLOC_SIZE);
        assert(sets[n]);
        check_cset(sets[n]);
    }

    /* Simulate the source/destination effective-list splice using the
     * real patched node/owner helpers, all legacy IDs and private PIDs. */
    for(int id=0;id<CGROUP_SUBSYS_COUNT_ALL;id++) {
        struct cgroup *src=&cgrp_dfl_root.cgrp,*dst=&legacy_root->cgrp;
        struct list_head *s=cgroup_ecsets(src,id),*d=cgroup_ecsets(dst,id);
        list_init(s); list_init(d);
        for(int n=0;n<32;n++) list_add_tail(cset_ecset_node(sets[n],id),s);
        int n=0;
        while(!list_empty(s)) {
            assert(n<32);
            struct css_set *cset=cset_from_ecset_node(s->next,id);
            assert(cset==sets[n++]);
            list_move_tail(cset_ecset_node(cset,id),d);
        }
        assert(n==32);
        for(int k=0;k<32;k++) {
            struct css_set *cset=cset_from_ecset_node(d->next,id);
            assert(cset==sets[k]);
            list_del(cset_ecset_node(cset,id));
        }
        assert(list_empty(d));
    }
    for(int i=1;i<32;i++) free(sets[i]);
    free(legacy_root);
#ifdef CONFIG_CGROUP_PIDS_K60_KABI
    puts("PASS sidecar mode: 64 depths, roots, 32 csets, 256 list nodes, actual hash");
#else
    puts("PASS legacy mode: original array accesses/allocation sizes");
#endif
    return 0;
}
"""

def slice_between(t, start, end):
    return t[t.index(start):t.index(end,t.index(start))]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", type=pathlib.Path, required=True)
    p.add_argument("--cc",default=os.environ.get("CC","cc"))
    args=p.parse_args()
    hdr=(args.kernel/"kernel/cgroup/cgroup-internal.h").read_text()
    core=(args.kernel/"kernel/cgroup/cgroup.c").read_text()
    # Reuse actual definitions and helper bodies verbatim, including count
    # and allocation macros; mock only unrelated public types/list support.
    types=slice_between(hdr, "#ifdef CONFIG_CGROUP_PIDS_K60_KABI\nenum {",
                       "extern spinlock_t css_set_lock;")
    iteration=slice_between(hdr, "#define for_each_subsys(ss, ssid)",
                           "static inline bool cgroup_is_dead")
    accessors=slice_between(core,"#ifdef CONFIG_CGROUP_PIDS_K60_KABI\nstatic struct cgroup_pids_slot",
                           "/*\n * The default hierarchy always exists")
    hashing=slice_between(core,"static unsigned long css_set_hash(",
                         "void put_css_set_locked")
    # Place declarations before the hash function (definitions come later).
    forward="""static struct cgroup_subsys *cgroup_subsys[CGROUP_SUBSYS_COUNT_ALL];\n"""
    source=HARNESS_HEAD+types+iteration+forward+accessors+hashing+HARNESS_TAIL
    with tempfile.TemporaryDirectory(prefix="pids-sidecar-host-") as directory:
        output=pathlib.Path(directory)
        test=output/"test.c"
        test.write_text(source)
        for mode in ("legacy","sidecar"):
            binary=output/mode
            extra=[] if mode=="legacy" else ["-DCONFIG_CGROUP_PIDS_K60_KABI=1"]
            subprocess.run([args.cc,"-std=gnu11","-O1","-g","-Wall","-Wextra","-Werror",
                            "-fsanitize=address,undefined","-fno-sanitize-recover=all",
                            "-fno-omit-frame-pointer","-no-pie",*extra,str(test),"-o",str(binary)],check=True)
            subprocess.run([str(binary)],check=True,timeout=10)

if __name__=="__main__":
    main()
