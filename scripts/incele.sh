#!/usr/bin/env bash
# Usage: scripts/incele.sh <G-XX> [codex|gemini]
# Reviews the task branch's changes against main with a second agent. Report: .ajan/ozet/G-XX-inceleme.md
set -euo pipefail
GOREV="${1:?G-XX}"; ARAC="${2:-codex}"
KOK="$(git rev-parse --show-toplevel)"; AGAC="$KOK/.worktrees/$GOREV"
CODEX_BIN="${CODEX_BIN:-$HOME/Desktop/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}"
OZET="$KOK/.ajan/ozet/$GOREV-inceleme.md"; mkdir -p "$KOK/.ajan/ozet" "$KOK/.ajan/logs"
LOG="$KOK/.ajan/logs/$GOREV-inceleme-$(date +%Y%m%d-%H%M%S).log"

# Uncommitted changes in the worktree are committed to the branch first (so the review sees them)
if [[ -n "$(git -C "$AGAC" status --porcelain)" ]]; then
  git -C "$AGAC" add -A && git -C "$AGAC" commit -qm "$GOREV: ajan çıktısı (inceleme öncesi)"
fi

ISTEM="Review this branch's changes against main for the task docs/gorevler/$GOREV.md.
Check against the rules in AGENTS.md and the task's acceptance criteria. Report only real problems:
correctness bugs, rule misreadings (docs/kurallar), missing tests, KVKK/license violations.
Do not report style. Format: one line per finding, '[KRİTİK|ÖNEMLİ|KÜÇÜK] file:line — problem'. If there is nothing, write 'BULGU YOK'."

case "$ARAC" in
  codex)
    # 'codex exec review --base' does not accept a custom prompt; a read-only exec is used in the worktree instead
    "$CODEX_BIN" exec --ignore-user-config -m gpt-6.2-sol -C "$AGAC" -s read-only -o "$OZET" \
      "$ISTEM
Look at the changes with 'git diff main...HEAD' and the files they touch." \
      </dev/null >"$LOG" 2>&1 || echo "çıkış: $?" >>"$LOG"
    ;;
  gemini)
    ( cd "$AGAC" && git diff main...HEAD | gemini --approval-mode plan -p "$ISTEM" ) >"$OZET" 2>"$LOG" || true
    ;;
esac
echo "İNCELEME: $OZET"
