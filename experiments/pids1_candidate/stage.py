#!/usr/bin/env python3
"""Retain only a successful PIDs-1 offline-tested raw kernel; no boot packaging."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct

DEVICE = "Redmi K60 Pro / socrates / 22127RK46C"
ROM = "HyperOS OS3.0.304.0.WMKCNXM / Android 16"
RELEASE = "5.15.194-android13-8-00019-gf4321180a397-ab15212794"
RUN5_IMAGE = "b4aa3066bf3b987ef66114af86831fdd29d6e3c9b43ff883ca066041d00ba9f6"
PRIMARY = {
    "Image", "Module.symvers", "kernel.config", "utsrelease.h",
    "compiler.txt", "sources.lock.json", "cpu-sidecar.patch", "source.patch",
    "pids-sidecar.patch", "abi-report.json",
}
EVIDENCE = PRIMARY | {"SHA256SUMS", "pids1-abi-gate.json", "config.diff", "build.log"}


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def manifest(directory):
    result = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        require(re.fullmatch("[0-9a-f]{64}", digest) and name in PRIMARY and name not in result,
                "invalid source manifest")
        require(sha((directory / name).read_bytes()) == digest, "checksum mismatch: " + name)
        result[name] = digest
    require(set(result) == PRIMARY, "incomplete source manifest")
    return result


def raw_header(data):
    require(len(data) >= 64 and not data.startswith(b"ANDROID!"), "not a raw ARM64 Image")
    _, _, text, size, flags, r2, r3, r4, magic, pe = struct.unpack_from("<IIQQQQQQII", data)
    require(magic == 0x644D5241, "missing ARM64 Image header magic")
    require(size >= len(data) and size % 4096 == 0 and not (r2 or r3 or r4), "invalid ARM64 image extent/reserved fields")
    require(data.startswith(b"MZ") and 64 <= pe <= len(data)-6, "missing EFI PE header")
    require(data[pe:pe+4] == b"PE\0\0" and struct.unpack_from("<H",data,pe+4)[0] == 0xAA64,
            "wrong EFI PE machine")
    return {"file_bytes": len(data), "image_memory_bytes": size, "text_offset": text,
            "flags": flags, "magic": "ARM64", "pe_offset": pe, "pe_machine": "AA64"}


def check_gate(gate):
    require(gate.get("status") == "PASS_OFFLINE_ONLY" and gate.get("reference_run4_verified") is True,
            "full offline gate did not pass")
    require(set(gate["candidate_manifest"]) == PRIMARY, "incomplete ABI gate manifest")
    require(gate["config_delta"] == {"CONFIG_CGROUP_PIDS": ["n","y"], "CONFIG_CGROUP_PIDS_K60_KABI": [None,"y"]},
            "wrong device config delta")
    vendor=gate["vendor_abi"]
    require(vendor["modules"] == 404 and vendor["matched_symbols"] == 3063
            and len(vendor["not_in_kernel_symvers"]) == 1502
            and not vendor["crc_mismatches"] and not vendor["unclassified_missing_imports"], "vendor ABI gate numbers")
    exports=gate["exports"]
    require(exports["reference_count"] == exports["candidate_count"] == 15469
            and not any(exports[k] for k in ("removed","added","changed")), "exports gate")
    layouts=gate["layouts"]
    require(layouts["reference_names"] == layouts["common_names"] == 10623
            and not layouts["removed"] and not layouts["changed"], "BTF layout gate")


def stage(candidate, reference, output, source_commit, run_id):
    require(re.fullmatch("[0-9a-f]{40}", source_commit) and run_id.isdecimal(), "invalid run identity")
    gate = json.loads((candidate/"pids1-abi-gate.json").read_text())
    check_gate(gate)
    sums=manifest(candidate)
    require((candidate/"utsrelease.h").read_text().strip() == f'#define UTS_RELEASE "{RELEASE}"',
            "wrong UTS release")
    require(json.loads((candidate/"abi-report.json").read_text()) == gate["vendor_abi"], "vendor evidence disagreement")
    image=(candidate/"Image").read_bytes()
    header=raw_header(image)
    old=raw_header((reference/"Image").read_bytes())
    require(all(header[k] == old[k] for k in ("text_offset","flags","pe_offset","pe_machine")),
            "raw Image header differs in boot protocol fields")
    require(not output.exists(), "candidate output already exists")
    info={"status":"EXPERIMENTAL_NOT_STABLE_OFFLINE_ONLY","device":DEVICE,"rom":ROM,
          "kernel_release":RELEASE,"source_commit":source_commit,"run_id":run_id,
          "image_sha256":sums["Image"],"reference_run5_image_sha256":RUN5_IMAGE,
          "same_binary_as_run5":sums["Image"] == RUN5_IMAGE,"header":header,
          "run4_header":old,"offline_abi_gate":gate["status"],
          "candidate_btf_sha256":gate["candidate_btf_sha256"],
          "boot_image":False,"flashable_zip":False,"device_tested":False}
    output.mkdir()
    for n in sorted(EVIDENCE):
        require((candidate/n).is_file() and not (candidate/n).is_symlink(), "invalid evidence file " + n)
        shutil.copyfile(candidate/n, output/n)
    (output/"candidate-info.json").write_text(json.dumps(info,ensure_ascii=False,indent=2)+"\n")
    (output/"NOT_STABLE_先读我.md").write_text(
        "# PIDs-1 EXPERIMENTAL / OFFLINE ONLY — 不是稳定版或刷机包\n\n"
        f"目标：{DEVICE}，{ROM}。\n\n"
        f"GitHub Actions Run {run_id}，提交 {source_commit}；实际 Image SHA-256: {sums['Image']}。"
        " 完整离线 ABI gate 已通过，本机型实机尚未验证。\n\n"
        "Image 是原始 ARM64 Linux 内核，不是 Android boot.img，不可将它直接作为 fastboot boot 或 flash 的输入。"
        " 仅在核实当前 ROM 完整版本、当前槽及同 ROM 启动分区安全副本、USB 恢复条件之后，"
        "才安排另行授权的临时启动测试。不要改动 bootloader 锁、vbmeta 或其他槽，也不要复制历史 AVB 尾标充作有效签名。"
        " 未取得可信匹配 boot 基线前不制作 boot.img。\n\n"
        "SHA256SUMS 是原内核完整 ABI 验证清单；CANDIDATE-SHA256SUMS 是这次实验交付的全部文件清单。"
        " 不以 Run5 旧哈希代替此次实际文件；若两者不同，这是重新构建的候选。\n",
        encoding="utf-8")
    sums_all="".join(f"{sha(f.read_bytes())}  {f.name}\n" for f in sorted(output.iterdir()) if f.is_file())
    (output/"CANDIDATE-SHA256SUMS").write_text(sums_all)
    print(json.dumps(info,ensure_ascii=False))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate",type=Path,required=True);p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--source-commit",required=True)
    p.add_argument("--run-id",required=True)
    a=p.parse_args();stage(a.candidate,a.reference,a.output,a.source_commit,a.run_id)
