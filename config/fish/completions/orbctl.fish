# Let the installed version supply its completions on the first Tab press.
if command -q orbctl
    command orbctl completion fish | source
end
