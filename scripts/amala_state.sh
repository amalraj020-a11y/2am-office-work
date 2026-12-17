#!/usr/bin/env bash
# Persist Amala state (SQLite + logs + health) on a dedicated `amala-state` branch so main stays clean.
# usage: amala_state.sh pull|push     env: GITHUB_TOKEN, GITHUB_REPOSITORY, AMALA_STATE_DIR
set -euo pipefail
DIR="${AMALA_STATE_DIR:-.amala-state}"
REPO_URL="https://github.com/${GITHUB_REPOSITORY}.git"
AUTH="$(printf 'x-access-token:%s' "${GITHUB_TOKEN}" | base64 -w0)"
GIT_AUTH=(-c "http.https://github.com/.extraheader=AUTHORIZATION: basic ${AUTH}")
case "${1:-}" in
  pull)
    rm -rf "$DIR"
    if git "${GIT_AUTH[@]}" clone --quiet --depth 1 --branch amala-state "$REPO_URL" "$DIR" 2>/dev/null; then
      echo "state restored from amala-state ($(git -C "$DIR" rev-parse --short HEAD))"
    else
      echo "no amala-state branch yet: initialising empty state"
      mkdir -p "$DIR"; git -C "$DIR" init --quiet -b amala-state; git -C "$DIR" remote add origin "$REPO_URL"
    fi ;;
  push)
    python3 -m amala --state-dir "$DIR" audit-state || { echo "state NOT pushed: privacy audit failed" >&2; exit 3; }
    cd "$DIR"
    git config user.name 'amala-state'; git config user.email 'amala-state@users.noreply.github.com'
    git add -A
    if git diff --cached --quiet; then echo "state unchanged"; exit 0; fi
    git commit --quiet -m "amala state $(date -u +%FT%TZ)"
    for i in 1 2 3; do
      git "${GIT_AUTH[@]}" push --quiet origin amala-state && { echo "state pushed"; exit 0; }
      git "${GIT_AUTH[@]}" pull --quiet --rebase origin amala-state || true; sleep $((i*3))
    done
    echo "FAILED to push state" >&2; exit 1 ;;
  *) echo "usage: $0 pull|push" >&2; exit 2 ;;
esac
