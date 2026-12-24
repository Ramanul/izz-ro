#!/usr/bin/env bash
# Runs a command again when it fails: Cloudflare's upload API sometimes answers "unknown error"
# (code 10013) to one request out of many, and that left the site unpublished for hours.
# Still fails closed: after the last try it returns the command's own exit code.
# Usage: tools/retry.sh <command> [args...]
set -uo pipefail

attempts="${RETRY_ATTEMPTS:-3}"
delay="${RETRY_DELAY_SECONDS:-20}"

for ((try = 1; ; try++)); do
  "$@" && exit 0
  code=$?
  if ((try >= attempts)); then
    echo "::error::failed $attempts times, last exit code $code: $*"
    exit "$code"
  fi
  echo "::warning::try $try of $attempts failed (exit code $code), trying again in ${delay}s: $*"
  sleep "$delay"
  delay=$((delay * 3))
done
