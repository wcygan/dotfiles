# Sent over SSH by embedded.py. Keep this compatible with BusyBox sh.
set -eu
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
fail() { echo "embedded: $*" >&2; exit 1; }
valid() {
    case "$1" in
        -) return 0 ;;
        *[!0-9a-f]*) return 1 ;;
        *) [ "${#1}" = 64 ] ;;
    esac
}
hash() { sha256sum "$1" | awk '{print $1}'; }
owned() { [ ! -L "$1" ] && [ "$(stat -c '%u:%a' "$1")" = 0:700 ]; }
read_state() {
    active=-
    previous=-
    [ ! -L current ] || fail "invalid selector"
    if [ -e current ]; then
        [ -f current ] || fail "invalid selector"
        read -r active previous < current
        valid "$active" && valid "$previous" || fail "invalid release ID"
    fi
    echo "active=$active previous=$previous"
}
check() (
    owned "$1" || fail "unsafe or missing release"
    cd "$1"
    [ "$(hash SHA256SUMS)" = "$2" ] || fail "manifest mismatch"
    sha256sum -c SHA256SUMS >/dev/null || fail "payload mismatch"
)
environment() {
    export PATH="$1/bin:$PATH" STARSHIP_CONFIG="$1/starship.toml"
    export XDG_CONFIG_HOME="$base/state/config" XDG_DATA_HOME="$base/state/data"
    export XDG_CACHE_HOME="$base/state/cache" XDG_STATE_HOME="$base/state"
    export HOME="$base/state"
    export STARSHIP_CACHE="$base/state/cache/starship"
    export TERM=xterm-256color RAYON_NUM_THREADS=1
}
require_memory() {
    available=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    [ "$available" -ge 131072 ] || fail "less than 128 MiB available"
}
require_disk() {
    remaining=$(df -Pk . | awk 'NR==2 {print $4}')
    [ "$remaining" -ge "$1" ] || fail "insufficient space"
}
smoke() (
    require_memory
    # Limit each noninteractive probe, never the user's interactive commands.
    ulimit -v 131072 || fail "unable to bound smoke test"
    export MALLOC_ARENA_MAX=1
    environment "$1"
    "$1/bin/rg" -q 'function fish_prompt' "$1/init.fish"
    "$1/bin/starship" --version
    "$1/bin/fish" --version
    prompt=$("$1/bin/fish" --no-config --private -c 'source $argv[1]; fish_prompt' "$1/init.fish")
    case "$prompt" in *TV*→*) ;; *) fail "prompt failed" ;; esac
)
select_pair() {
    printf '%s %s\n' "$1" "$2" > .lock/next
    mv .lock/next current
}
base=/media/dotfiles
[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = aarch64 ] &&
    [ "$(hostname)" = LGwebOSTV ] && [ "$(id -u)" = 0 ] || fail "wrong target"
for tool in awk cat df mkdir mv rm sha256sum stat tar; do
    command -v "$tool" >/dev/null || fail "missing $tool"
done
# The LG developer directory is world-writable. Only use its trusted sibling.
[ ! -L /media ] || fail "unsafe parent directory"
cd /media
case "$(stat -c '%u:%a' .)" in
    0:700|0:750|0:755) ;;
    *) fail "unsafe parent directory" ;;
esac
[ -w . ] && [ ! -L "$base" ] || fail "unsafe destination"
free=$(df -Pk . | awk 'NR==2 {print $4}')
mem=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
echo "available KiB: disk=$free memory=$mem"
if [ -e "$base" ]; then
    owned "$base" || fail "expected a private root-owned directory"
    cd "$base"
elif [ "$1" = inspect ]; then
    echo "active=- previous=-"
    exit 0
elif [ "$1" != deploy ]; then
    fail "no installation"
fi
if [ "$1" = inspect ]; then
    read_state
    if [ -e .lock ]; then echo "deployment lock present"; fi
    if [ "$active" != - ]; then check "$active" "$active"; fi
    exit 0
fi
require_memory
if [ "$1" = shell ]; then
    read_state
    [ "$active" != - ] || fail "disabled"
    owned state || fail "unsafe state"
    check "$active" "$active"
    environment "$base/$active"
    cd "$HOME"
    exec "$base/$active/bin/fish" --no-config --private -i -C "source $base/$active/init.fish"
fi
case "$1" in
    deploy)
        if [ "$2" != "$3" ]; then
            needed=$((65536 + 2 * $5))
            if [ -d "$base/$3" ]; then needed=$((65536 + $5)); fi
            require_disk "$needed"
        fi ;;
    rollback) ;;
    *) fail "unsupported action" ;;
esac
if [ ! -e "$base" ]; then mkdir "$base"; fi
cd "$base"
owned . || fail "unsafe destination"
mkdir .lock || fail "busy or interrupted, inspect before retrying"
trap 'rm -rf .lock' EXIT
printf '%s\n' "$$" > .lock/pid
trap 'exit 1' HUP INT TERM
read_state
[ "$active" = "$2" ] || fail "active release changed"
if [ "$1" = rollback ]; then
    [ "$previous" != - ] || [ "$active" != - ] || fail "nothing to restore"
    next=$previous
else
    next=$3
    valid "$next" && [ "$next" != - ] || fail "bad release"
    if [ "$next" != "$active" ]; then
        (ulimit -f "$((2 * $5))" && cat > .lock/archive)
        [ "$(hash .lock/archive)" = "$4" ] || fail "incomplete transfer"
    fi
    [ ! -L "$next" ] || fail "unsafe release"
    [ ! -L state ] || fail "unsafe state"
    if [ ! -e state ]; then mkdir state; fi
    owned state || fail "unsafe state"
    if [ ! -e "$next" ]; then
        [ "$next" != "$active" ] || fail "missing active release"
        require_memory
        require_disk "$((65536 + $5))"
        mkdir .lock/stage
        (cd .lock/stage && tar -xf ../archive)
        check .lock/stage "$next"
        smoke "$base/.lock/stage"
        mv .lock/stage "$next"
    fi
fi
if [ "$next" != - ]; then
    owned state || fail "unsafe state"
    check "$next" "$next"
    smoke "$base/$next"
fi
if [ "$next" != "$active" ]; then
    if [ "$1" = deploy ]; then
        require_memory
        require_disk 65536
    fi
    select_pair "$next" "$active"
fi
read_state
[ "$active" = "$next" ] || fail "activation mismatch"
