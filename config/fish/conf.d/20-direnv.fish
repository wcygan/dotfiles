# Enable direnv in fish
status is-interactive; or return
if test -f "$__dotfiles_hooks/direnv.fish"
  source "$__dotfiles_hooks/direnv.fish"
else if type -q direnv
  direnv hook fish | source
end
