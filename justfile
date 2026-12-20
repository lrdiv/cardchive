# Run `just` to list recipes.
default:
    @just --list

# Run the test suite
test *args:
    uv run --extra dev pytest {{args}}

# Run locally
run:
    .venv/bin/python -m cardchive

# Build dist/cardchive_<ver>_arm64.deb
build:
    scripts/build-deb.sh

# Install the .deb in a clean arm64 Debian container and verify it
test-deb release="bookworm":
    scripts/test-deb.sh {{release}}

# Test, build, install and reboot the device (flags: --skip-tests --no-reboot)
deploy *args:
    scripts/deploy.sh {{args}}

# Stream a few seconds of a show and exercise the player controls
smoke *args:
    uv run python scripts/smoke_player.py {{args}}

# Regenerate packaging/icon.png
icon:
    uv run python scripts/make_icon.py
