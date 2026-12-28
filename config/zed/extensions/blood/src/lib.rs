use zed_extension_api::{self as zed, LanguageServerId, Result};

struct BloodExtension;

impl zed::Extension for BloodExtension {
    fn new() -> Self {
        Self
    }

    /// Start the installed compiler's own language server.
    fn language_server_command(
        &mut self,
        _: &LanguageServerId,
        worktree: &zed::Worktree,
    ) -> Result<zed::Command> {
        let command = worktree
            .which("blood")
            .ok_or("`blood` is not on PATH. Install the Blood toolchain, then restart Zed.")?;
        Ok(zed::Command {
            command,
            args: vec!["lsp".into()],
            env: worktree.shell_env(),
        })
    }
}

zed::register_extension!(BloodExtension);
