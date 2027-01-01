# Nix Dotfiles Makefile
# Run `make help` for available commands.

BOOTSTRAP := ./bootstrap.sh
DOTFILES_DEV_SHELL ?= checks
NIX_DEV := DOTFILES_DEV_SHELL="$(DOTFILES_DEV_SHELL)" $(BOOTSTRAP) --run
UV_RUN := $(NIX_DEV) uv run --locked

.PHONY: \
	help install profile install-packages agent-skills agent-skills-check link link-dry git-user rustup setup-rustup-components \
	setup-shell-handoff shell-handoff uninstall uninstall-dry verify doctor \
	test test-pre test-local test-shell test-docker test-linux docker-test docker-fedora docker-ubuntu test-macos test-macos-vm \
	test-syntax test-eval docs-audit docs-build latest update clean docs quickstart

help:
	@echo "Nix Dotfiles Management"
	@echo ""
	@echo "Setup:"
	@echo "  make check-plan              - Show checks selected for local changes"
	@echo "  make check-changed           - Run checks selected for local changes"
	@echo "  make install                 - Install profile, links, Rust tools, and verify"
	@echo "  make profile                 - Install or upgrade the Nix package profile"
	@echo "  make agent-skills            - Install the pinned shared Codex user skill catalog"
	@echo "  make agent-skills-check      - Verify the pinned shared Codex user skill catalog"
	@echo "  make link                    - Link managed configuration"
	@echo "  make link-dry                - Preview managed configuration links"
	@echo "  make git-user                - Configure the local Git identity"
	@echo "  make setup-rustup-components - Prepare the optional project rustup pin"
	@echo "  make setup-shell-handoff     - Configure Bash/zsh to launch Fish"
	@echo "  make uninstall               - Remove managed links (asks for confirmation)"
	@echo "  make doctor                  - Run setup diagnostics"
	@echo "  make verify                  - Run strict post-installation acceptance"
	@echo "  make latest                  - git pull --rebase, then install"
	@echo "  make update                  - Update flake.lock, then the profile"
	@echo "  make nightly-status          - Show the nightly updater (also nightly-enable, nightly-disable)"
	@echo "  make clean                   - Clean Nix profiles (private role roots remain)"
	@echo ""
	@echo "Validation:"
	@echo "  make test                    - Run the locked Python test suite in the Nix dev shell"
	@echo "  make test-syntax             - Parse shell and workflow-owned source files"
	@echo "  make test-eval               - Evaluate all declared flake systems without building"
	@echo "  make test-linux              - Tests, install twice, doctor, verify in an Ubuntu container"
	@echo "  make test-docker             - Install twice, doctor, verify on Ubuntu and Fedora"
	@echo "  make test-macos              - Exercise both roles and rollback in an isolated HOME"
	@echo "  make test-macos-vm           - Run install twice in an ephemeral Tart macOS VM"
	@echo "  make docs-audit              - Check the docs lockfile against current npm advisories"
	@echo "  make docs-build              - Install and build documentation reproducibly"
	@echo "  make docs                    - Serve the documentation site locally"

install:
	@$(BOOTSTRAP) install

profile:
	@$(BOOTSTRAP) profile

install-packages: profile

agent-skills:
	@$(BOOTSTRAP) agent-skills

agent-skills-check:
	@$(BOOTSTRAP) agent-skills --check

link:
	@$(BOOTSTRAP) link

link-dry:
	@$(BOOTSTRAP) link --dry-run

git-user:
	@$(BOOTSTRAP) git-user

rustup setup-rustup-components:
	@$(BOOTSTRAP) rustup

shell-handoff setup-shell-handoff:
	@$(BOOTSTRAP) shell-handoff

uninstall:
	@$(BOOTSTRAP) uninstall

uninstall-dry:
	@$(BOOTSTRAP) uninstall --dry-run

verify:
	@$(BOOTSTRAP) verify

doctor:
	@$(BOOTSTRAP) doctor

# Python tests supersede the retired shell test harnesses.  Keep the legacy
# target names as aliases so existing local automation remains usable.
test: test-pre

test-pre:
	@$(NIX_DEV) uv lock --check
	@$(UV_RUN) ruff check .
	@$(UV_RUN) pytest

test-local:
	@$(UV_RUN) pytest tests/test_ephemeral.py tests/test_links.py tests/test_cleanup.py

test-shell:
	@$(UV_RUN) pytest tests/test_shell_handoff.py tests/test_fish_config.py

test-syntax:
	@sh -n src/dotfiles_setup/embedded.sh
	@bash -n src/dotfiles_setup/constrained-build.sh
	@bash -n bootstrap.sh config/shell-nix.sh
	@$(NIX_DEV) bash -c 'for file in config/embedded/init.fish config/fish/*.fish config/fish/conf.d/*.fish config/fish/functions/*.fish config/fish/completions/*.fish; do fish --no-execute "$$file" || exit; done'
	@make --dry-run help >/dev/null

test-eval:
	@nix --extra-experimental-features "nix-command flakes" flake check --all-systems --no-build --no-write-lock-file

test-docker:
	@python3 tests/docker_matrix.py $(if $(DOCKER_CASE),--case $(DOCKER_CASE),)

# Linux evidence from any host with Docker. DOCKER_CASE=fedora selects Fedora.
test-linux:
	@python3 tests/docker_matrix.py --target tests --case $(or $(DOCKER_CASE),ubuntu)

test-macos:
	@python3 tests/macos_e2e.py

test-macos-vm:
	@python3 tests/macos_vm_e2e.py

docker-test: test-docker

docker-ubuntu:
	@docker build -f Dockerfile.ubuntu --target acceptance -t nixdotfiles:test-ubuntu .
	@docker run --rm -it nixdotfiles:test-ubuntu /bin/bash

docker-fedora:
	@docker build -f Dockerfile.fedora --target acceptance -t nixdotfiles:test-fedora .
	@docker run --rm -it nixdotfiles:test-fedora /bin/bash

latest:
	@git pull --rebase
	@$(BOOTSTRAP) install

update:
	@nix --extra-experimental-features "nix-command flakes" flake update --refresh
	@$(BOOTSTRAP) profile

clean:
	@nix-collect-garbage -d

docs:
	@npm --prefix docs start

# An offline npm audit can report zero findings without querying the registry.
docs-audit:
	@npm --prefix docs audit --offline=false --package-lock-only --ignore-scripts --audit-level=low \
		--include=dev --include=optional --include=peer

docs-build:
	@npm --prefix docs ci
	@npm --prefix docs run build

quickstart: install test-pre


.PHONY: nightly-enable nightly-disable nightly-status
nightly-enable:
	@$(BOOTSTRAP) nightly-schedule enable

nightly-disable:
	@$(BOOTSTRAP) nightly-schedule disable

nightly-status:
	@$(BOOTSTRAP) nightly-schedule status

.PHONY: check-plan check-changed
check-plan:
	@python3 scripts/check_changes.py

check-changed:
	@python3 scripts/check_changes.py --run
