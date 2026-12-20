# config/fish/conf.d/40-aliases.fish
#
# Session-safe aliases and interactive abbreviations.
# Keep wrappers tiny; prefer functions for nontrivial logic.

# ——— Aliases -> define callable functions ———
# Register literal command prefixes directly. Fish's alias helper parses
# a new script per alias. Keep it for pipelines and delayed expansions.
function __dotfiles_prefix --argument-names name
    set -l prefix $argv[2..]
    set -l body (string join ' ' -- $prefix)
    function $name --wraps "$body" --description "alias $name=$body" --inherit-variable prefix
        $prefix $argv
    end
end

function __maybe_alias --argument-names name target
    if command -q $target
        __dotfiles_prefix $name $target
    end
end

# Core CLI shorthands (only if binary exists)
__maybe_alias g git
__maybe_alias k kubectl
__maybe_alias d docker
__maybe_alias dc docker-compose
__maybe_alias ll eza
__maybe_alias j just
__maybe_alias o opencode

# Modern replacements for traditional tools
__maybe_alias cat bat       # cat -> bat (syntax highlighting)
__maybe_alias ls eza        # ls -> eza (better listing)
__maybe_alias find fd       # find -> fd (faster, friendlier)
__maybe_alias grep rg       # grep -> ripgrep (faster)
__maybe_alias sed sd        # sed -> sd (simpler syntax)
__maybe_alias du dust       # du -> dust (better disk usage)
__maybe_alias top btop      # top -> btop (better monitoring)
__maybe_alias htop btop     # htop -> btop (even better)

# Decorated examples using functions (more robust than raw alias)
if command -q eza
    functions -q la; or function la --wraps='eza -la' --description 'list all'
        eza -la $argv
    end
end

# ——— Interactive abbreviations ———
# Use for long flaggy commands; expands on SPACE/TAB in interactive shells.
if command -q kubectl
    abbr -a kctx 'kubectl config use-context'
    abbr -a kp 'kubectl get pods'
    abbr -a kn 'kubectl get nodes'
end
abbr -a gco 'git checkout'
abbr -a gs 'git status -sb'
abbr -a gl 'git log --oneline --graph --decorate --all'
abbr -a gb 'git branch'
abbr -a gd 'git diff'
abbr -a gp 'git push'
abbr -a l 'eza -la'
abbr -a gcl 'git clone'
abbr -a gc 'git commit'
abbr -a br 'broot'

# Cargo (Rust package manager)
if command -q cargo
    abbr -a cgc 'cargo check'
    abbr -a cgr 'cargo run'
    abbr -a cgb 'cargo build'
    abbr -a cgbr 'cargo build --release'
    abbr -a cgt 'cargo test'
    abbr -a cgd 'cargo doc'
    abbr -a cgdo 'cargo doc --open'
    abbr -a cgcl 'cargo clean'
    abbr -a cgf 'cargo fmt'
    abbr -a cgcli 'cargo clippy'
    abbr -a cga 'cargo add'
    abbr -a cgu 'cargo update'
    abbr -a cgw 'cargo watch'
end

# Global editor default if unset (harmless if already set elsewhere)
set -q EDITOR; or set -gx EDITOR nvim

# Initialize zoxide if available and replace cd
if command -q zoxide
    if test -f "$__dotfiles_hooks/zoxide.fish"; and not set -q _ZO_ECHO; and not set -q _ZO_RESOLVE_SYMLINKS
        source "$__dotfiles_hooks/zoxide.fish"
    else
        zoxide init fish | source
    end
    # Replace cd with zoxide's z function
    alias cd="z"
end

# User-specific aliases
__dotfiles_prefix c clear
alias dev 'cd ~/Development/'
__dotfiles_prefix lg lazygit
__dotfiles_prefix ldc lazydocker
__dotfiles_prefix py python3
__dotfiles_prefix p prime-agent --provider openai-codex --model openai-codex/gpt-6-luna --thinking high
# Keep terminal sessions independent of the app's shared server feature settings.
__dotfiles_prefix lfgc codex --no-daemon --dangerously-bypass-approvals-and-sandbox
__dotfiles_prefix lfg claude --dangerously-skip-permissions
__dotfiles_prefix lfgt claude --dangerously-skip-permissions --tmux --worktree
__dotfiles_prefix lfga agy --dangerously-skip-permissions
alias reload 'exec fish -l'

# Keep the Mac awake while a command runs (macOS only).
if command -q caffeinate
    __dotfiles_prefix caf caffeinate -i
end

if command -q lsof
    functions -q murder; or function murder --description 'Kill all processes bound to a TCP port'
        if test (count $argv) -eq 0
            echo "Usage: murder <port>" >&2
            return 1
        end

        set -l port $argv[1]
        set -l pids (lsof -ti "tcp:$port" 2>/dev/null)
        if test -z "$pids"
            echo "No process found on TCP port $port" >&2
            return 0
        end

        command kill -9 $pids
    end
end

# Computers
alias t 'ssh wcygan@betty -t "zellij attach main || zellij -s main"'
__dotfiles_prefix m1 ssh wcygan@betty
alias zt 'ssh wcygan@betty -t "zellij attach main || zellij -s main"'
alias zd 'ssh wcygan@betty -t "zellij attach dev || zellij -s dev --layout dev"'
__dotfiles_prefix ts tailscale status
__dotfiles_prefix td talosctl dashboard

# Git stuff
__dotfiles_prefix gaa git add .
alias gbddd 'git branch | grep -v "main" | xargs git branch -d'
__dotfiles_prefix gsw git switch -c
alias gpu 'eval git push -u origin $(git rev-parse --abbrev-ref HEAD)'
__dotfiles_prefix gds git diff --stat
__dotfiles_prefix gca git commit --amend --no-edit
__dotfiles_prefix grco git rebase --continue
__dotfiles_prefix gpr git pull --rebase

# General
__dotfiles_prefix nv nvim
__dotfiles_prefix vim nvim
__dotfiles_prefix vi nvim

# Zellij (when using locally)
if command -q zellij
    __dotfiles_prefix zj zellij
    __dotfiles_prefix zja zellij attach
    __dotfiles_prefix zjl zellij list-sessions
    __dotfiles_prefix zjk zellij kill-session
    __dotfiles_prefix zjka zellij kill-all-sessions
    abbr -a zjs 'zellij -s'
    abbr -a zjd 'zellij delete-session'
end

# Intuitive map function
# For example, to list all directories that contain a certain file:
# find . -name .gitattributes | map dirname
alias map "xargs -n1"

# Projects
alias dotfiles 'zed $HOME/Development/dotfiles'
alias n 'zed $HOME/Development/notes'

functions -e __maybe_alias __dotfiles_prefix
