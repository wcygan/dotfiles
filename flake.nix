{
  description = "System packages";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
  };

  outputs =
    { self, nixpkgs, unstable }:
    let
      allSystems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      forAllSystems =
        f:
        nixpkgs.lib.genAttrs allSystems (
          system:
          f {
            pkgs = import nixpkgs {
              inherit system;
              config.allowUnfree = true;
            };
          }
        );
    in
    {
      # Individual cached outputs avoid building a Linux link farm on macOS.
      legacyPackages = forAllSystems ({ pkgs }: {
        embedded-tools = { inherit (pkgs) fish ripgrep starship ncurses patchelf; };
      });

      packages = forAllSystems (
        { pkgs }:
        let
          # Some clients do not apply NSS intermediate-certificate distrust.
          cacert = pkgs.cacert.override {
            blacklist = [ "Comodo AAA Services root" ];
          };
          curl = pkgs.curl.overrideAttrs (old: {
            configureFlags = builtins.filter (flag: flag != "--without-ca-bundle" && flag != "--without-ca-path") old.configureFlags ++ [
              "--with-ca-bundle=${cacert}/etc/ssl/certs/ca-bundle.crt"
              "--with-ca-path=${cacert.hashed}/etc/ssl/certs"
            ];
          });
          modern = import unstable {
            system = pkgs.stdenv.hostPlatform.system;
            config.allowUnfree = true;
          };
          inherit (modern) hyperfine typst graphviz ocrmypdf ffmpeg yt-dlp uv;
          zed = pkgs.symlinkJoin {
            name = "zed-${modern.zed-editor.version}";
            paths = [ modern.zed-editor ];
            postBuild = "ln -s zeditor $out/bin/zed";
          };
          # nixpkgs still ships Bun before its certificate security fix.
          bun = modern.bun.overrideAttrs {
            version = "1.4.4";
            src = pkgs.fetchurl {
              url = "https://github.com/oven-sh/bun/releases/download/bun-v1.4.4/bun-${{
                  aarch64-darwin = "darwin-aarch64";
                  aarch64-linux = "linux-aarch64";
                  x86_64-linux = "linux-x64-baseline";
              }.${pkgs.stdenv.hostPlatform.system}}.zip";
              sha256 = {
                aarch64-darwin = "c240d7f0ccb90c263a849fcdb09b7ee62630d921348ed6aafda86b9d577bc510";
                aarch64-linux = "baa6bb36f51d6e58561e02bbea825038a9df454f673d6d776e8bbf86f8c7850e";
                x86_64-linux = "e0446eb55995772eb9894bebae9a6be368d985a8b9271ee124486f9946eedd76";
              }.${pkgs.stdenv.hostPlatform.system};
            };
          };

          # Use the locked compiler by default. Leave explicit project pins to rustup.
          rust = pkgs.runCommand "workstation-rust" { } ''
            mkdir -p "$out/bin"
            ln -s ${pkgs.rustup}/bin/rustup "$out/bin/rustup"
            for tool in ${pkgs.rustc}/bin/{rustc,rustdoc} ${pkgs.cargo}/bin/cargo \
                ${pkgs.clippy}/bin/{cargo-clippy,clippy-driver} ${pkgs.rustfmt}/bin/{rustfmt,cargo-fmt} \
                ${pkgs.rust-analyzer}/bin/rust-analyzer; do
              name=$(basename "$tool")
              cat > "$out/bin/$name" <<EOF
          #!${pkgs.runtimeShell}
          if [[ -n \$RUSTUP_TOOLCHAIN || \$1 == +* ]]; then
            exec ${pkgs.rustup}/bin/$name "\$@"
          fi
          # Cargo compiles dependencies from their own directories. Their toolchain
          # files must not switch compilers partway through a build.
          dir=\$PWD
          cargo_home=\''${CARGO_HOME:-\$HOME/.cargo}
          case \$dir/ in
            "\$cargo_home"/registry/*|"\$cargo_home"/git/*) dir=/ ;;
          esac
          while [[ -n \$dir && \$dir != / ]]; do
            if [[ -f \$dir/rust-toolchain.toml || -f \$dir/rust-toolchain ]]; then
              exec ${pkgs.rustup}/bin/$name "\$@"
            fi
            dir=\''${dir%/*}
          done
          exec "$tool" "\$@"
          EOF
              chmod +x "$out/bin/$name"
            done
          '';
          # Generate hooks once per package revision instead of forking on each prompt.
          fishHooks = pkgs.runCommand "fish-hooks" { } ''
            mkdir -p "$out/share/dotfiles"
            ${pkgs.starship}/bin/starship init fish --print-full-init > "$out/share/dotfiles/starship.fish"
            ${pkgs.direnv}/bin/direnv hook fish > "$out/share/dotfiles/direnv.fish"
            ${pkgs.zoxide}/bin/zoxide init fish > "$out/share/dotfiles/zoxide.fish"
            for hook in "$out"/share/dotfiles/*.fish; do
              ${pkgs.fish}/bin/fish --no-config --no-execute "$hook"
            done
          '';
          essentials = with pkgs; [
            fishHooks python313 fish tmux starship direnv zoxide fzf ripgrep
            cacert cacert.hashed neovim
          ];
          core = essentials ++ (with pkgs; [
            git gh git-lfs gnumake just uv zsh
            curl wget jq yq fd bat eza delta
            hyperfine atuin nix-direnv htop btop ncdu
            age sops tree unzip zip rsync broot dust sd zellij
          ] ++ lib.optionals stdenv.hostPlatform.isLinux [ stdenv.cc.cc.lib ]);
          infrastructure = with pkgs; [
            docker-client docker-compose lazydocker crane skaffold nmap mtr httpie
            k9s kubectl kubent talosctl grpcurl grpcui buf doggo dive
          ];
          development = with pkgs; [
            lazygit jujutsu cmake pkg-config act rust go nodejs bun pnpm zed
            temporal-cli nil nixd nixpkgs-fmt repomix ast-grep
          ];
          media = with pkgs; [
            immich-go ffmpeg yt-dlp exiftool poppler-utils ocrmypdf typst graphviz
          ];
          environment = name: paths: pkgs.buildEnv {
            inherit name paths;
            passthru = { inherit uv; };
          };
        in
        rec {
          setup = pkgs.python313;
          # Keep the small profile on one nixpkgs input, including its passthru.
          minimal = pkgs.buildEnv {
            name = "dotfiles-minimal";
            paths = essentials ++ [ pkgs.gitMinimal pkgs.uv ];
            passthru.uv = pkgs.uv;
          };
          server = environment "dotfiles-server" (core ++ infrastructure);
          workstation = environment "dotfiles-workstation" (core ++ infrastructure ++ development ++ media);
          default = workstation;
        }
      );

      checks = forAllSystems ({ pkgs }:
        let packages = self.packages.${pkgs.stdenv.hostPlatform.system};
        in {
          inherit (packages) minimal server workstation setup;
        });

      devShells = forAllSystems (
        { pkgs }:
        {
          default = self.devShells.${pkgs.stdenv.hostPlatform.system}.checks;

          config-checks = pkgs.mkShell {
            packages = with pkgs; [
              (python313.withPackages (ps: [ ps.python-rapidjson ]))
              git
              neovim
              starship
            ];
          };

          # Only what the test suite and syntax checks run, so CI does not
          # download the whole profile for them. DOTFILES_DEV_SHELL=checks
          # makes bootstrap.sh use it.
          checks = pkgs.mkShell {
            packages = with pkgs; [
              python313
              self.packages.${pkgs.stdenv.hostPlatform.system}.default.uv
              fish
              # The Fish configuration under test loads the direnv hook.
              direnv
              git
              gnumake
              shellcheck
            ];
            shellHook = ''
              export NIX_SSL_CERT_FILE="''${NIX_SSL_CERT_FILE-${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt}"
              export SSL_CERT_FILE="''${SSL_CERT_FILE-${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt}"
            '';
          };
        }
      );

      formatter = forAllSystems ({ pkgs }: pkgs.nixpkgs-fmt);
    };
}
