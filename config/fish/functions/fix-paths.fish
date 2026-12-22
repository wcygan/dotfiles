function fix-paths --description 'Reset and rebuild PATH with correct priority'
    # Clear any persistent user paths
    set -e fish_user_paths

    # Rebuild PATH in correct priority order.
    # 1. System essentials as fallback paths.
    set -l new_path /usr/local/bin /usr/bin /bin /usr/sbin /sbin

    # 2. User manual installs.
    test -d $HOME/go/bin; and set new_path $HOME/go/bin $new_path
    test -d $HOME/.cargo/bin; and set new_path $HOME/.cargo/bin $new_path
    test -d $HOME/.blood/bin; and set new_path $HOME/.blood/bin $new_path
    test -d $HOME/.tiup/bin; and set new_path $HOME/.tiup/bin $new_path
    test -d $HOME/.bun/bin; and set new_path $HOME/.bun/bin $new_path
    test -d $HOME/.local/bin; and set new_path $HOME/.local/bin $new_path
    test -d $HOME/bin; and set new_path $HOME/bin $new_path

    # 3. Homebrew.
    test -d /opt/homebrew/bin; and set new_path /opt/homebrew/bin $new_path
    test -d /opt/homebrew/sbin; and set new_path /opt/homebrew/sbin $new_path

    # 4. Nix profile bins first for reproducible tools.
    test -d /nix/var/nix/profiles/default/bin; and set new_path /nix/var/nix/profiles/default/bin $new_path
    test -d $HOME/.nix-profile/bin; and set new_path $HOME/.nix-profile/bin $new_path

    set -l state $HOME/.local/state
    if set -q XDG_STATE_HOME; and string match -q '/*' -- "$XDG_STATE_HOME"
        set state "$XDG_STATE_HOME"
    end
    test -d "$state/dotfiles/current/bin"; and set new_path "$state/dotfiles/current/bin" $new_path

    # Set the new PATH
    set -gx PATH $new_path
    fish_add_path --path --append $HOME/.docker/bin

    echo "✅ PATH has been reset with correct priority:"
    echo ""
    echo "Current npm:"
    which npm
    npm --version 2>/dev/null || echo "npm not found"
    echo ""
    echo "PATH order (first 10):"
    echo $PATH | tr ' ' '\n' | head -10
end
