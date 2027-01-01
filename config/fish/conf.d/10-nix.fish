# Priority PATH setup - Nix profile packages take precedence
# Load order: Nix > user paths > brew/dnf > system paths

# IMPORTANT: fish_add_path adds to fish_user_paths which persists across sessions
# We use --path to only modify PATH for this session, and --move so existing
# inherited paths are moved to the requested priority.

# Move existing paths once, in descending priority. fish_add_path ignores
# missing directories. Keep the legacy profile as a fallback after migration.
set -l brew /usr/local/bin
if test -d /opt/homebrew/bin
  set brew /opt/homebrew/bin
end
set -l profile $HOME/.nix-profile
set -l state $HOME/.local/state
if set -q XDG_STATE_HOME; and string match -q '/*' -- "$XDG_STATE_HOME"
  set state "$XDG_STATE_HOME"
end
if test -d "$state/dotfiles/current/bin"
  set profile "$state/dotfiles/current"
end
fish_add_path --path --move --prepend "$profile/bin" $HOME/.nix-profile/bin \
  /nix/var/nix/profiles/default/bin $HOME/go/bin $HOME/.cargo/bin \
  $HOME/.blood/bin $HOME/.tiup/bin $HOME/bin $HOME/.local/bin $HOME/.bun/bin $brew

# Keep Docker Desktop credential helpers available after Nix and system tools.
fish_add_path --path --append $HOME/.docker/bin

set -g __dotfiles_hooks "$profile/share/dotfiles"

# Use the active generation's completions (including Docker and kubectl).
# Keep user completions first and avoid duplicate entries on reload.
set -l completions "$profile/share/fish/vendor_completions.d"
if test -d "$completions"; and not contains -- "$completions" $fish_complete_path
  set -g fish_complete_path $fish_complete_path[1] "$completions" $fish_complete_path[2..]
end

# Set flake features at the process level (good default)
set -gx NIX_CONFIG 'experimental-features = nix-command flakes'

# Prefer the profile's filtered trust store; retain explicit CA overrides.
if test -f "$profile/etc/ssl/certs/ca-bundle.crt"
  set -q NIX_SSL_CERT_FILE; or set -gx NIX_SSL_CERT_FILE "$profile/etc/ssl/certs/ca-bundle.crt"
  set -q SSL_CERT_FILE; or set -gx SSL_CERT_FILE "$profile/etc/ssl/certs/ca-bundle.crt"
  set -q SSL_CERT_DIR; or set -gx SSL_CERT_DIR "$profile/etc/ssl/certs"
end

# Prefer Nix's Fish integration. It prepends its own profiles globally,
# so restore the session's path order and the original user-path scope.
if not set -q __nix_env_imported; and not set -q __ETC_PROFILE_NIX_SOURCED
  if test -f /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.fish
    set -l saved_path $PATH
    set -l saved_users $fish_user_paths
    set -l had_global 0
    set -qg fish_user_paths; and set had_global 1
    source /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.fish
    if test $had_global = 1
      set -g fish_user_paths $saved_users
    else
      set -eg fish_user_paths
    end
    set -gx PATH $saved_path
    set -g __nix_env_imported 1
  else if test -f /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
    for line in (bash -c 'source /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh >/dev/null 2>&1; env -0' | string split0)
      set kv (string split -m1 '=' -- $line)
      set -l k $kv[1]
      set -l v $kv[2]
      # Keep Fish-owned process state and PATH ordering.
      if test -n "$k"; and not contains -- "$k" PATH PWD OLDPWD SHLVL _
        set -gx "$k" "$v"
      end
    end
    set -g __nix_env_imported 1
  end
end

# Handy abbr/aliases (fish native)
abbr -a nix-search 'nix search nixpkgs'
abbr -a nix-list   'nix profile list'
abbr -a nix-clean  'nix-collect-garbage -d'
abbr -a nix-shell-pure 'nix-shell --pure'
abbr -a nix-build-dry 'nix build --dry-run --no-write-lock-file'
