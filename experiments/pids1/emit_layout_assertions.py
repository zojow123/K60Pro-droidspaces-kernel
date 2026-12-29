#!/usr/bin/env python3
"""Generate compile-time C assertions from the real Run 4 ARM64 Image BTF.
This checks selected addressable member offsets, sizes, and public IDs, not full ABI.
Usage: generate into a new external Kbuild directory, then build pids1_layout_probe.o.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from verify_pids1_abi import BASELINE_BTF_SHA, find_btf, public_subsystem_ids
from verify_cpu1 import verify as verify_cpu1

TYPES = ('cgroup','cgroup_root','css_set','cgroup_subsys_state','cgroup_subsys',
         'cgroup_taskset','css_task_iter','cgroup_namespace','task_struct','module',
         'task_group','rq','cfs_rq','sched_entity')


def generate(run4, out):
    verify_cpu1(run4, pinned=True)
    _,btf=find_btf((run4/'Image').read_bytes(),expected_sha=BASELINE_BTF_SHA)
    code=['/* Generated from the verified Run 4 image, do not edit offsets by hand. */',
          '#include <linux/cgroup.h>','#include <linux/module.h>',
          '#include <linux/sched.h>','#include <linux/build_bug.h>',
          '#include "kernel/sched/sched.h"','#include "kernel/cgroup/cgroup-internal.h"',
          '#ifndef CONFIG_CGROUP_PIDS_K60_KABI','#error "PIDs-1 sidecar not selected"','#endif']
    emitted=0; omitted=[]
    for name in TYPES:
        records=[(i,x) for i,x in enumerate(btf.types[1:],1) if x[0:2]==(4,name)]
        if len(records)!=1:
            raise ValueError(f'{name}: expected one unambiguous named layout; got {len(records)}')
        _,rec=records[0]
        _,_,size,_,fl,body=rec
        code += [f'_Static_assert(sizeof(struct {name}) == {size}, "{name}.size");'];emitted+=1
        for i in range(0,len(body),3):
            field=btf.string(body[i]); encoded=body[i+2]
            offset=encoded & 0xffffff if fl else encoded
            if not field or (fl and encoded >> 24) or offset % 8:
                omitted.append(f'{name}.{field or "<anonymous>"}');continue
            if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',field):
                raise ValueError(f'non-C field identifier {name}.{field}')
            code += [f'_Static_assert(offsetof(struct {name}, {field}) == {offset//8}, "{name}.{field}");'];emitted+=1
    ids=public_subsystem_ids(btf)
    if ids[-1] != ('CGROUP_SUBSYS_COUNT',7) or len(ids)!=8:
        raise ValueError('unexpected Run 4 public controller list')
    for name,value in ids:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name):
            raise ValueError('invalid enum name')
        code.append(f'_Static_assert({name} == {value}, "public {name}");')
    for obj,field in [('css_set','subsys'),('css_set','e_cset_node'),('cgroup','subsys'),('cgroup','e_csets')]:
        code.append(f'_Static_assert(ARRAY_SIZE(((struct {obj} *)0)->{field}) == CGROUP_SUBSYS_COUNT, "{obj}.{field} legacy array width");')
    code.extend(['_Static_assert(pids_cgrp_id == 7 && CGROUP_SUBSYS_COUNT_ALL == 8, "private pids id/count");',
                 'MODULE_LICENSE("GPL");'])
    out.mkdir(exist_ok=False,parents=True)
    (out/'pids1_layout_probe.c').write_text('\n'.join(code)+'\n')
    (out/'Makefile').write_text('obj-m := pids1_layout_probe.o\nccflags-y += -I$(srctree)\n')
    return emitted,len(ids)+5,omitted

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run4',required=True,type=Path);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    try: layouts,ids,omitted=generate(a.run4,a.out)
    except (OSError,ValueError) as e:p.exit(1,f'BLOCK: {e}\n')
    print(f'Emitted {layouts} size/offset + {ids} public-ID/array-width/private-count assertions; {len(omitted)} non-addressable/unnamed members not checked. Compile is required to verify.')
