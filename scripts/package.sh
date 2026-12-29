#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_REF:-} == refs/heads/experiment/device-1 && ${GITHUB_EVENT_NAME:-} == workflow_dispatch ]] || { echo "DEVICE-1: no flash ZIP" >&2; exit 1; }
cd "$(dirname "$0")/../dist"
sha256sum -c SHA256SUMS
test -s NOT_VERIFIED.txt && test -s Image
printf 'Offline evidence only. No packaging.\n'
