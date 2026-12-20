status is-interactive; or return
if test -f "$__dotfiles_hooks/starship.fish"
    source "$__dotfiles_hooks/starship.fish"
else if set -l exe (command -s starship)
    # Older Nix profiles ship the template alongside the executable.
    set -l template (path dirname "$exe")/../share/starship/shell-integration/starship.fish.in
    if test -f "$template"; and string match -q '*::STARSHIP::*' < "$template"
        string replace -a '::STARSHIP::' (string escape -- "$exe") < "$template" | source
    else
        starship init fish --print-full-init | source
    end
else
    return
end

# The default prompt is left-only. Honor changes to the config, including
# overrides installed by direnv, without launching an empty second renderer.
if functions -q fish_right_prompt; and not functions -q __dotfiles_starship_right
    functions -c fish_right_prompt __dotfiles_starship_right
    function fish_right_prompt
        set -l config (path dirname "$__fish_config_dir")/starship.toml
        if set -q STARSHIP_CONFIG; or test "$RIGHT_TRANSIENT" = 1; or contains -- --final-rendering $argv
            __dotfiles_starship_right $argv
        else if test -f "$config"; and string match -qr 'right_format' < "$config"
            __dotfiles_starship_right $argv
        end
    end
end
