function fish_user_key_bindings
    # Nix ships the bindings next to the helper. The script binds keys on load.
    if set -l helper (command -s fzf-share)
        set -l bindings (path dirname "$helper")/../share/fzf/key-bindings.fish
        if not test -f "$bindings"
            set bindings (fzf-share)/key-bindings.fish
        end
        source "$bindings"
    else if functions -q fzf_key_bindings
        fzf_key_bindings
    end
end
