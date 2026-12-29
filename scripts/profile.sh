# Sourced by build.sh and package.sh. The historical CPU-1 branch never emits AK3.
case "${GITHUB_REF:-}" in
  refs/heads/experiment/cpu-1|refs/heads/review/cpu1-validation) profile=cpu1 ;;
  *) profile=${KERNEL_PROFILE:-stable} ;;
esac
case "$profile" in
  cpu1|stable) ;;
  *) echo 'Unknown KERNEL_PROFILE' >&2; exit 1 ;;
esac
