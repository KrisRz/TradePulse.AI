#!/bin/bash
# Build the Kraken paper-bot Lambda zip.
#
# Contents: app/backend/{paper_trading,backtesting} + package __init__ chain
# + `requests` (built for manylinux/x86_64 — Lambda's platform, not macOS).
# numpy/pandas come from the AWS managed AWSSDKPandas-Python311 layer;
# boto3 from the Lambda runtime itself.
#
# Usage:
#   scripts/build_lambda_package.sh                -> dist/kraken_paper_lambda.zip
#   scripts/build_lambda_package.sh --kraken-paper -> the same (kept so existing
#                                                     commands and docs still work)
#
# Terraform keys the function's deployment off the hash of that zip, so a
# rebuild is a redeploy on the next apply.
#
# The zips of the closed Binance channels (paper_bot_lambda.zip,
# shadow_bot_lambda.zip, venue_4h_lambda.zip) are no longer built; their build
# variants are in the tree at tag `binance-final`.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$ROOT/dist/kraken_paper_build"
ZIP="$ROOT/dist/kraken_paper_lambda.zip"

case "${1:-}" in
  ""|--kraken-paper)
    ;;
  *)
    echo "usage: $0 [--kraken-paper]" >&2
    exit 2
    ;;
esac

rm -rf "$BUILD" "$ZIP"
mkdir -p "$BUILD"

# --- app code (only the dependency-light packages the bot needs) ---
mkdir -p "$BUILD/app/backend"
touch "$BUILD/app/__init__.py" "$BUILD/app/backend/__init__.py"
cp -R "$ROOT/app/backend/paper_trading" "$BUILD/app/backend/"
cp -R "$ROOT/app/backend/backtesting"   "$BUILD/app/backend/"
find "$BUILD" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

# --- third-party: exact pins, built for the Lambda platform ---
# Versions live in app/backend/requirements-lambda.txt so a rebuild ships the
# same bytes we validated, instead of whatever PyPI serves today.
"$ROOT/.venv/bin/pip" install -r "$ROOT/app/backend/requirements-lambda.txt" \
    --target "$BUILD" \
    --platform manylinux2014_x86_64 \
    --implementation cp \
    --python-version 3.11 \
    --only-binary=:all: \
    --quiet

# numpy/pandas must NOT be in the zip (layer provides them)
rm -rf "$BUILD"/numpy* "$BUILD"/pandas* 2>/dev/null || true

( cd "$BUILD" && zip -qr "$ZIP" . )
echo "Built: $ZIP ($(du -h "$ZIP" | cut -f1))"
