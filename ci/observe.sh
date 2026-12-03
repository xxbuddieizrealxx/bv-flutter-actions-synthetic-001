# The parent owns descriptor 4 and prints only revalidated protocol records.
obs_begin() {
  if [[ -n "${obs_active:-}" ]]; then
    printf 'done %s\n' "$obs_active" >&4
  fi
  obs_active=$1
  printf 'begin %s\n' "$obs_active" >&4
}
obs_finish() {
  local code=$?
  trap - EXIT
  if [[ -n "${obs_active:-}" ]]; then
    if (( code )); then
      printf 'fail %s %d\n' "$obs_active" "$code" >&4
    else
      printf 'done %s\n' "$obs_active" >&4
    fi
  fi
  return "$code"
}
trap obs_finish EXIT
