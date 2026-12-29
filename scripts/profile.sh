# Sourced by build.sh and package.sh. The historical CPU-1 branch never emits AK3.
ref=${GITHUB_REF:-}
# A checkout of the local experiment never defaults to the stable flash ZIP.
if [[ -z $ref ]]; then
  local_ref=$(git symbolic-ref -q HEAD 2>/dev/null || true)
  [[ $local_ref != refs/heads/experiment/pids-1-local ]] || ref=$local_ref
fi
case "$ref" in
  refs/heads/experiment/pids-1-local) profile=pids1 ;;
  refs/heads/experiment/cpu-1|refs/heads/review/cpu1-validation) profile=cpu1 ;;
  *) profile=${KERNEL_PROFILE:-stable} ;;
esac
case "$profile" in
  pids1|cpu1|stable) ;;
  *) echo 'Unknown KERNEL_PROFILE' >&2; exit 1 ;;
esac
