# Completions for Blood CLI (https://blood-lang.org/)

set -l __blood_subcommands \
    new check test build run lint map show profile bench pkg toolchain \
    load cache update daemon lsp guide

set -l __blood_guide_topics \
    std list language ownership effects bytes packages concurrency testing ui perf ffi style naming traps

# Global flags
complete -c blood -l db -r -d 'Database directory'
complete -c blood -l store-branch -x -d 'Store branch name'
complete -c blood -l json -d 'Output JSON'
complete -c blood -l color -xa 'auto always never' -d 'Color output mode'
complete -c blood -l no-color -d 'Disable colored output'
complete -c blood -l frozen -d 'Skip store sync'
complete -c blood -l self-profile -d 'Print compiler self-profile'
complete -c blood -s V -l version -d 'Print version'
complete -c blood -s h -l help -d 'Print help'
complete -c blood -l help-all -d 'Print all verbs'

# Top-level subcommands
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a new -d 'Create a package, library, or workspace'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a check -d 'Typecheck & ownership check'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a test -d 'Run tests'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a build -d 'Compile binary, shared lib, wasm, or IR'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a run -d 'Build and run an entry or .blood script'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a lint -d 'Soundness, style & dead-code lints'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a map -d 'Workspace tree, module deps & outline'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a show -d 'Inspect symbols (source, --sig, --callers)'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a profile -d 'Runtime + compiler performance diagnosis'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a bench -d 'Statistical benchmark harness'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a pkg -d 'Manage dependencies'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a toolchain -d 'Manage compiler versions'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a load -d 'Bind workspace into store'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a cache -d 'Manage build/check cache'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a update -d 'Install latest Blood release'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a daemon -d 'Manage background daemon'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a lsp -d 'Run Blood language server'
complete -c blood -n "not __fish_seen_subcommand_from $__blood_subcommands" -a guide -d 'Built-in offline language reference'

# Subcommand-specific flags & arguments
complete -c blood -n '__fish_seen_subcommand_from new' -l lib -d 'Create a library package'
complete -c blood -n '__fish_seen_subcommand_from new' -l workspace -d 'Create a workspace'

complete -c blood -n '__fish_seen_subcommand_from test' -s k -x -d 'Filter tests by substring'
complete -c blood -n '__fish_seen_subcommand_from test' -l list -d 'List tests without running'
complete -c blood -n '__fish_seen_subcommand_from test' -l show-output -d 'Show stdout/stderr for passing tests'
complete -c blood -n '__fish_seen_subcommand_from test' -l trace -d 'Trace test execution'
complete -c blood -n '__fish_seen_subcommand_from test' -l release -d 'Build tests in release mode'
complete -c blood -n '__fish_seen_subcommand_from test' -l guard -d 'Enable runtime guard checks'
complete -c blood -n '__fish_seen_subcommand_from test' -l asan -d 'Enable AddressSanitizer'
complete -c blood -n '__fish_seen_subcommand_from test' -l tsan -d 'Enable ThreadSanitizer'
complete -c blood -n '__fish_seen_subcommand_from test' -l ubsan -d 'Enable UndefinedBehaviorSanitizer'
complete -c blood -n '__fish_seen_subcommand_from test' -l seed -x -d 'Property test seed'
complete -c blood -n '__fish_seen_subcommand_from test' -l seeds -x -d 'Number of property test seeds'
complete -c blood -n '__fish_seen_subcommand_from test' -l fuzz -d 'Run fuzzing'
complete -c blood -n '__fish_seen_subcommand_from test' -l replay -x -d 'Replay a failing property test tape'

complete -c blood -n '__fish_seen_subcommand_from build' -s o -r -d 'Output path'
complete -c blood -n '__fish_seen_subcommand_from build' -l dev -d 'Debug/dev build'
complete -c blood -n '__fish_seen_subcommand_from build' -l opt -d 'Optimized build'
complete -c blood -n '__fish_seen_subcommand_from build' -l lto -d 'Enable LTO'
complete -c blood -n '__fish_seen_subcommand_from build' -l pgo -d 'Enable PGO'
complete -c blood -n '__fish_seen_subcommand_from build' -l asan -d 'Enable AddressSanitizer'
complete -c blood -n '__fish_seen_subcommand_from build' -l tsan -d 'Enable ThreadSanitizer'
complete -c blood -n '__fish_seen_subcommand_from build' -l ubsan -d 'Enable UndefinedBehaviorSanitizer'

complete -c blood -n '__fish_seen_subcommand_from run' -l release -d 'Run release build'
complete -c blood -n '__fish_seen_subcommand_from lint' -l fix -d 'Apply automatic lint fixes'
complete -c blood -n '__fish_seen_subcommand_from map' -l sig -d 'Include signatures'

complete -c blood -n '__fish_seen_subcommand_from show' -l sig -d 'Show symbol signature'
complete -c blood -n '__fish_seen_subcommand_from show' -l callers -d 'Show callers'
complete -c blood -n '__fish_seen_subcommand_from show' -l expanded -d 'Show macro/derive expansion'

complete -c blood -n '__fish_seen_subcommand_from pkg; and not __fish_seen_subcommand_from add remove update lock fetch why info' \
    -a 'add remove update lock fetch why info' -d 'Package action'
complete -c blood -n '__fish_seen_subcommand_from toolchain; and not __fish_seen_subcommand_from install list default use' \
    -a 'install list default use' -d 'Toolchain action'
complete -c blood -n "__fish_seen_subcommand_from guide; and not __fish_seen_subcommand_from $__blood_guide_topics" \
    -a "$__blood_guide_topics" -d 'Guide topic'
