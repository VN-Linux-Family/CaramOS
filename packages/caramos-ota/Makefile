SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-ota
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
GPG_TTY ?= $(shell tty 2>/dev/null || true)
export GPG_TTY
# Dev VM target. Per-developer overrides go in vm.local.env (git-ignored); see VM_DEV_WORKFLOW.md.
-include vm.local.env
# Test VMs start from the latest released CaramOS (newest vX.Y.Z tag); override with BASE=x.y.z.
LATEST_RELEASE := $(shell git tag --list 'v[0-9]*' --sort=-v:refname 2>/dev/null | head -n 1 | sed 's/^v//')
BASE ?= $(or $(LATEST_RELEASE),1.0.16)
VM_DOMAIN ?= caram$(BASE)
VM_SNAPSHOT ?= clean
REMOTE_USER ?= caram
# Empty REMOTE_HOST = ask libvirt for the IP of VM_DOMAIN.
REMOTE_HOST ?=
REMOTE_PORT ?= 22
export BASE VM_DOMAIN VM_SNAPSHOT REMOTE_USER REMOTE_HOST REMOTE_PORT
TEST_RELEASE_FROM ?= $(BASE)
TEST_RELEASE_TARGET ?= $(shell PYTHONPATH=usr/lib/python3/dist-packages python3 -c 'from caramos_ota.release_metadata import PRODUCT_VERSION; print(PRODUCT_VERSION)' 2>/dev/null || printf 'dev')
VERSION ?=

VM_E2E_ENV = TEST_RELEASE_FROM='$(TEST_RELEASE_FROM)' TEST_RELEASE_TARGET='$(TEST_RELEASE_TARGET)'

.PHONY: help clean compile validate build release-deb source release-source ship sync test test-cli test-notifier smoke inspect status prepare-release prepare-rebuild check-release release-history setup-gpg gpg-unlock upload upload-test
.PHONY: vm-create vm-bootstrap vm-setup vm-snapshot vm-reset vm-status vm-ssh vm-logs vm-shot vm-e2e

help:
	@printf '%s\n' 'CaramOS OTA package workflow'
	@printf '%s\n' ''
	@printf '%s\n' 'Common targets:'
	@printf '%s\n' '  make clean           Clean Debian/Python build artifacts'
	@printf '%s\n' '  make compile         Compile Python sources'
	@printf '%s\n' '  make validate        Validate migration JSON metadata'
	@printf '%s\n' '  make build           Build binary .deb for local/VM test'
	@printf '%s\n' '  make ship            Build and ship .deb to VM via SSH'
	@printf '%s\n' '  make sync            rsync working tree into VM (no .deb build, seconds)'
	@printf '%s\n' '  make test            Run VM CLI E2E after ship'
	@printf '%s\n' '  make test-notifier   Prepare state and launch notifier in VM desktop'
	@printf '%s\n' '  make source          Build source package for PPA upload'
	@printf '%s\n' '  make upload          Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)'
	@printf '%s\n' '  make upload-test N=<n>  The same as <1.7 version>~test<n>-0caramos1 to the test PPA (caram-os-test),'
	@printf '%s\n' '                       after caramos-desktop with the same N. Uncommitted changes are left out'
	@printf '%s\n' '  make release-history Regenerate RELEASE_HISTORY from the Release notes in debian/changelog'
	@printf '%s\n' '  make setup-gpg       Configure local GPG agent/pinentry for release signing'
	@printf '%s\n' "  make prepare-rebuild PACKAGE=caramos-ota|caramos-desktop REASON='why, one line'"
	@printf '%s\n' '                       One more build of the same release (-0caramos2), when Launchpad could not build it'
	@printf '%s\n' ''
	@printf '%s\n' 'Dev VM (libvirt golden VM + snapshot, see VM_DEV_WORKFLOW.md):'
	@printf '%s\n' '  make vm-create       One-time: create the libvirt VM from the CaramOS $(BASE) ISO'
	@printf '%s\n' '  make vm-bootstrap    One-time: type the openssh-server install command into the VM'
	@printf '%s\n' '  make vm-setup        One-time: SSH key, passwordless sudo, guest agent'
	@printf '%s\n' '  make vm-snapshot     One-time: save the clean baseline (disk + RAM)'
	@printf '%s\n' '  make vm-reset        Revert the VM to the clean baseline (seconds)'
	@printf '%s\n' '  make vm-e2e          vm-reset + ship + test + vm-logs in one go'
	@printf '%s\n' '  make vm-status       Domain state, IP, snapshots, installed OTA version'
	@printf '%s\n' '  make vm-logs         Pull OTA state/logs/journal into dist-testkit/vm-logs/'
	@printf '%s\n' '  make vm-shot         Screenshot the VM desktop into dist-testkit/vm-shots/'
	@printf '%s\n' '  make vm-ssh          Open a shell in the VM'
	@printf '%s\n' ''
	@printf '%s\n' 'Variables:'
	@printf '%s\n' '  GPG_KEY=$(GPG_KEY)'
	@printf '%s\n' '  GPG_TTY=$(GPG_TTY)'
	@printf '%s\n' '  BASE=$(BASE) VM_DOMAIN=$(VM_DOMAIN) VM_SNAPSHOT=$(VM_SNAPSHOT)'
	@printf '%s\n' '  REMOTE_USER=$(REMOTE_USER) REMOTE_HOST=$(if $(REMOTE_HOST),$(REMOTE_HOST),<auto from libvirt>) REMOTE_PORT=$(REMOTE_PORT)'
	@printf '%s\n' '  TEST_RELEASE_FROM=$(TEST_RELEASE_FROM) TEST_RELEASE_TARGET=$(TEST_RELEASE_TARGET)'

clean:
	./tools/caramos-ota-testkit.sh clean-build

compile:
	./tools/caramos-ota-testkit.sh compile

validate:
	./tools/caramos-ota-testkit.sh validate

build release-deb: clean compile validate
	./tools/caramos-ota-testkit.sh build-deb

# A release (a version without ~) is not built while a picture's source is neither confirmed nor accepted
# (TC-PKG-14, tools/unconfirmed_accepted.tsv). The version is read when the recipe is expanded, so
# `make -n source` shows whether the check runs; a version that cannot be read counts as a release.
CHANGELOG_VERSION = $(shell dpkg-parsechangelog -S Version 2>/dev/null)

source release-source: clean compile validate
	$(if $(findstring ~,$(CHANGELOG_VERSION)),,python3 -I '$(TOP)/tools/unconfirmed_copyright.py')
	./tools/caramos-ota-testkit.sh build-source

inspect: build
	@deb="$$(find dist-testkit -maxdepth 1 -type f -name '$(PACKAGE)_*.deb' | sort | tail -n 1)"; \
	  test -n "$$deb"; \
	  dpkg-deb -c "$$deb" | sed -n '1,220p'

ship:
	$(VM_E2E_ENV) ./tools/ship-ota-to-vm.sh

sync:
	./tools/vm-dev.sh sync

# The VM side runs from script files (tools/vm-guest/e2e.sh), never from the ssh command line: see VM_DEV_WORKFLOW.md.
test test-cli:
	./tools/vm-dev.sh e2e install-and-cli $(VM_E2E_ENV)

test-notifier:
	./tools/vm-dev.sh e2e install-shipped
	./tools/vm-dev.sh e2e prepare-check $(VM_E2E_ENV)
	./tools/vm-dev.sh gui-bg caramos-ota-notifier

vm-create:
	./tools/vm-dev.sh create

vm-bootstrap:
	./tools/vm-dev.sh bootstrap

vm-setup:
	./tools/vm-dev.sh setup

vm-snapshot:
	./tools/vm-dev.sh snapshot

vm-reset:
	./tools/vm-dev.sh reset

vm-status:
	./tools/vm-dev.sh status

vm-ssh:
	./tools/vm-dev.sh ssh

vm-logs:
	./tools/vm-dev.sh logs

vm-shot:
	./tools/vm-dev.sh shot

# Logs are collected even when the E2E fails; the exit code is still the E2E's.
vm-e2e:
	$(MAKE) vm-reset
	$(MAKE) ship
	rc=0; $(MAKE) test || rc=$$?; $(MAKE) vm-logs; exit $$rc

smoke: compile validate
	PYTHONPATH=usr/lib/python3/dist-packages python3 ./usr/bin/caramos-ota-update --help >/dev/null
	@printf '%s\n' '[OK] CLI smoke passed'

status:
	@git status --short
	@printf '\nLatest package changelog:\n'
	@dpkg-parsechangelog -S Version

# Stamps the release's files and writes its package list (tools/ppa-packages.py) from the main PPA's index and the
# repository; PACKAGES_FILE=<Packages> reads that file instead, for tests.
prepare-release:
	@test -n '$(VERSION)' || { echo 'Usage: make prepare-release VERSION=1.0.17' >&2; exit 2; }
	./tools/prepare-release.py '$(VERSION)'$(if $(PACKAGES_FILE), --packages-file '$(PACKAGES_FILE)')

# One more build of a package of the release, when Launchpad could not build it and nothing changes on computers
# (docs/release-version-tracking.md): a changelog entry with the next revision and REASON as its line. PACKAGE is a
# variable of this file too, so only the one of the command line counts. REASON goes through the environment, never
# through make or the shell: it may hold quotes and $.
REBUILD_PACKAGE = $(and $(filter line,$(origin PACKAGE)),$(filter caramos-ota caramos-desktop,$(PACKAGE)))

prepare-rebuild: export REBUILD_REASON := $(value REASON)
prepare-rebuild:
	$(if $(and $(filter 1,$(words $(REBUILD_PACKAGE))),$(strip $(value REASON))),,$(error Usage: make prepare-rebuild PACKAGE=caramos-ota|caramos-desktop REASON='why, one line'))
	./tools/prepare-release.py --rebuild '$(REBUILD_PACKAGE)' --reason="$$REBUILD_REASON"

# The first command: no release while a picture's source is neither confirmed nor accepted (TC-PKG-14,
# tools/unconfirmed_accepted.tsv), before any version is looked at.
# The repository's `make release` and `make docker-release` run this target too. Any build of the release passes
# (1.7.0-0caramos2 is one of 1.7.0), and prepare-release.py --check wants the same number in caramos-desktop.
# rollout_row.py: a release with the handover's step has to say its own number in it, or it goes to every computer at once.
# REPOSITORY: the repository with the tags, when this folder is a copy without them (tools/release/release.py).
check-release:
	python3 -I '$(TOP)/tools/unconfirmed_copyright.py'
	@test -n '$(VERSION)' || { echo 'Usage: make check-release VERSION=1.0.17' >&2; exit 2; }
	./tools/prepare-release.py --check '$(VERSION)'
	@version="$$(dpkg-parsechangelog -S Version)"; [[ "$${version%-0caramos*}" == '$(VERSION)' && "$$version" == *-0caramos[1-9]* ]] || { echo "Error: changelog version $$version is not a build of $(VERSION)" >&2; exit 1; }
	python3 -I '$(TOP)/tools/release/rollout_row.py' --check '$(VERSION)' --tree '$(TOP)' --repository '$(or $(REPOSITORY),$(TOP))'
	python3 -I ./tools/ppa-packages.py --check --release '$(VERSION)'$(if $(PACKAGES_FILE), --packages-file '$(PACKAGES_FILE)')

# caramos_ota/release_history.py from the "Release notes" blocks of debian/changelog (tools/release-history.py).
release-history:
	python3 -I ./tools/release-history.py --write

setup-gpg:
	@echo '== Installing release signing tools =='
	@sudo apt-get update
	@sudo apt-get install -y devscripts dput gnupg2 pinentry-curses
	@echo '== Configuring ~/.gnupg/gpg-agent.conf =='
	@mkdir -p "$${HOME}/.gnupg"
	@chmod 700 "$${HOME}/.gnupg"
	@{ \
	  echo 'pinentry-program /usr/bin/pinentry-curses'; \
	  echo 'default-cache-ttl 86400'; \
	  echo 'max-cache-ttl 604800'; \
	} > "$${HOME}/.gnupg/gpg-agent.conf"
	@chmod 600 "$${HOME}/.gnupg/gpg-agent.conf"
	@profile="$${HOME}/.zshrc"; \
	  if [[ -n "$${BASH_VERSION:-}" ]]; then profile="$${HOME}/.bashrc"; fi; \
	  touch "$$profile"; \
	  if ! grep -Fq 'GPG signing for Debian/Launchpad releases' "$$profile"; then \
	    { \
	      echo ''; \
	      echo '# GPG signing for Debian/Launchpad releases'; \
	      echo 'export GPG_TTY=$$(tty)'; \
	      echo 'gpg-connect-agent updatestartuptty /bye >/dev/null 2>&1 || true'; \
	    } >> "$$profile"; \
	    echo "[OK] Added GPG_TTY setup to $$profile"; \
	  else \
	    echo "[OK] GPG_TTY setup already exists in $$profile"; \
	  fi
	@gpgconf --kill gpg-agent || true
	@echo '[OK] GPG agent configured. Open a new terminal or run: source ~/.zshrc'
	@echo 'Before an upload: make gpg-unlock'

# gpg asks for the passphrase itself in this terminal (loopback) instead of through a pinentry, which
# never reaches the user in a VS Code / SSH terminal and times out. gpg-agent caches it for debsign.
gpg-unlock:
	@if printf 'CaramOS OTA release signing preflight\n' | gpg --pinentry-mode error --clearsign -u '$(GPG_KEY)' >/dev/null 2>&1; then \
	  echo '[OK] GPG signing key is already unlocked: $(GPG_KEY)'; \
	else \
	  echo 'Enter the GPG passphrase for $(GPG_KEY):'; \
	  printf 'CaramOS OTA release signing preflight\n' | gpg --pinentry-mode loopback --clearsign -u '$(GPG_KEY)' >/dev/null; \
	  echo '[OK] GPG signing key is unlocked: $(GPG_KEY)'; \
	fi

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-ota --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-ota --ppa test --n '$(N)' --key '$(GPG_KEY)'
