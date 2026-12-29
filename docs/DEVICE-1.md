# DEVICE-1 / socrates — experimental, NOT flashable
Branch-only manual workflow_dispatch, generic kernel job. The packaging step only checks hashes. Output is unverified until offline review. No AnyKernel or boot image. Run 6 configuration plus CONFIG_CGROUP_DEVICE=y. Private devices slot follows PIDs. Keep GPU on unified v2; test server v1 independently. No device test yet.

Run `python3 -B scripts/verify_device1_abi.py --candidate DIST --run4 ORIGINAL_RUN4 --report report.json` then compare to Run 6, check ARM64 header, test permission enforcement, migration and mixed hierarchy before considering hardware.
