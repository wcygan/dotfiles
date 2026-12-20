# Internal Bash wrapper for the first Python runtime and minimal generations.
# No Python or privileged daemon configuration is required on a fresh host.
set -euo pipefail

# Values are KiB. Available RAM already includes reclaimable file cache.
# Under a cgroup, count inactive files but never assume host swap is usable.
headroom() {
    local key value unit available=0 swap=0 limit usage inactive=0 room
    while read -r key value unit; do
        case "$key" in
            MemAvailable:) available=$value ;;
            SwapFree:) swap=$value ;;
        esac
    done < /proc/meminfo
    local root=/sys/fs/cgroup prefix counter stat
    for prefix in "$root/memory" "$root/memory/memory"; do
        if [[ $prefix == "$root/memory" ]]; then
            [[ -r $prefix.max ]] || continue
            read -r limit < "$prefix.max" || return 1
            [[ $limit != max ]] || continue
            counter=$prefix.current
            stat=inactive_file
        else
            [[ -r $prefix.limit_in_bytes ]] || continue
            read -r limit < "$prefix.limit_in_bytes" || return 1
            # v1 reports unlimited as LONG_MAX rounded down to the page size.
            [[ $limit != 18446744073709551615 ]] || continue
            if [[ $limit =~ ^[0-9]{19}$ ]] && (( limit >= 9223372036854710272 )); then
                continue
            fi
            counter=$prefix.usage_in_bytes
            stat=total_inactive_file
        fi
        read -r usage < "$counter" || return 1
        [[ $limit =~ ^[0-9]+$ && $usage =~ ^[0-9]+$ ]] || return 1
        inactive=0
        if [[ -r $prefix.stat ]]; then
            while read -r key value; do
                if [[ $key == "$stat" ]]; then inactive=$value; break; fi
                if [[ $key == inactive_file ]]; then inactive=$value; fi
            done < "$prefix.stat"
        fi
        [[ $inactive =~ ^[0-9]+$ ]] || return 1
        # Usage and cache are separate samples. Never credit more than usage.
        if (( inactive > usage )); then inactive=0; fi
        room=$(( (limit - usage + inactive) / 1024 ))
        if (( room < available )); then available=$room; fi
        swap=0
    done
    if (( available < $1 * 1024 || available + swap < $2 * 1024 )); then
        echo "Deferring Nix build: low memory ($available KiB available, $swap KiB usable swap). Retry when idle." >&2
        return 1
    fi
}

child=
stop_child() {
    local signal i
    [[ -n $child ]] || return 0
    # Give the client two seconds to disconnect, then escalate. A client
    # stuck in uninterruptible I/O may outlive even KILL, so bound both waits.
    for signal in TERM KILL; do
        kill -"$signal" "$child" 2>/dev/null || true
        for ((i = 0; i < 10; i++)); do
            if ! kill -0 "$child" 2>/dev/null; then
                wait "$child" 2>/dev/null || true
                return 0
            fi
            sleep 0.2
        done
    done
    echo "Nix client $child did not exit after KILL; inspect before retrying." >&2
}
guarded() {
    headroom 128 320 || return 75
    "$@" &
    child=$!
    while kill -0 "$child" 2>/dev/null; do
        if ! headroom 128 320; then
            stop_child
            child=
            return 75
        fi
        sleep 0.5
    done
    local result=0
    wait "$child" || result=$?
    child=
    return "$result"
}

main() {
    case "$1" in
        --check-start) headroom 256 384; return ;;
        --check-running) headroom 128 320; return ;;
    esac
    if [[ $(uname -s) != Linux ]]; then exec "$@"; fi
    headroom 256 384 || return 75
    export GC_NPROCS=1 GC_FREE_SPACE_DIVISOR=6 LC_ALL=C
    local path
    plan=$(mktemp)
    trap 'rm -f "$plan"' EXIT
    trap 'stop_child; exit 1' HUP INT TERM
    # Ordinary daemon users cannot rely on max-substitution-jobs. Let the
    # evaluator exit, then warm only immutable cache paths from its dry run.
    guarded "$@" --dry-run 2>"$plan" || { cat "$plan" >&2; return 1; }
    while read -r path; do
        if [[ $path =~ ^/nix/store/[a-z0-9]{32}-[a-zA-Z0-9+._?=-]+$ &&
              $path != *.drv && ! -e $path ]]; then
            guarded nix-store --realise --max-jobs 0 "$path" >/dev/null
        fi
    done < "$plan"
    # Only the original locked flake command can create the profile link.
    guarded "$@"
}
main "$@"
