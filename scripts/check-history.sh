#!/usr/bin/env bash
# Pre-push check: commits not yet on origin/main must use the project identity
# and must not carry secrets files.
set -euo pipefail
expected="${1:-71416591+IneshB@users.noreply.github.com}"
range="origin/main..HEAD"
bad=$(git log --format='%h %ae %ce' "$range" | awk -v e="$expected" '$2 != e || $3 != e')
if [ -n "$bad" ]; then echo "Unexpected author or committer:"; echo "$bad"; exit 1; fi
if git log --format='%B' "$range" | grep -niE 'co-authored-by|session'; then
  echo "Unexpected trailer or link in a commit message"; exit 1
fi
if git ls-files | grep -E '(^|/)\.env($|\.)' | grep -v '\.env\.example$'; then
  echo "An environment file is tracked"; exit 1
fi
echo "History check passed for $(git rev-list --count "$range") commit(s)."
