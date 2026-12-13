#!/usr/bin/env bash
set -euxo pipefail

find . -type d -name __pycache__ -prune -exec rm -rf {} +

if ! command -v hk >/dev/null 2>&1; then
  mkdir -p ~/.local/bin
  curl -fsSL https://github.com/jdx/hk/releases/latest/download/hk-aarch64-apple-darwin.tar.gz | tar -xz -C ~/.local/bin hk
fi
hk install
hk fix --all
