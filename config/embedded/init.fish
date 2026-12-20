# Only the opt-in appliance session loads this configuration.
set -g fish_greeting
function fish_prompt
    set -l last_status $status
    starship prompt --status=$last_status --terminal-width=$COLUMNS
end
