# Only linked into conf.d by an explicit --agent-permissions request.
if command -q codex
    alias lfgc 'codex --no-daemon --dangerously-bypass-approvals-and-sandbox'
end
if command -q claude
    alias lfg 'claude --dangerously-skip-permissions'
    alias lfgt 'claude --dangerously-skip-permissions --tmux --worktree'
end
if command -q agy
    alias lfga 'agy --dangerously-skip-permissions'
end
