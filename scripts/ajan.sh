#!/usr/bin/env bash
# Usage: scripts/ajan.sh <codex|gemini> <G-XX> [model] [ek_not_dosyasi]
# Runs the task in its own git worktree on branch gorev/G-XX.
# The final report goes to .ajan/ozet/G-XX-<arac>.md, the full log to .ajan/logs/.
set -euo pipefail

ARAC="${1:?arac: codex|gemini}"
GOREV="${2:?gorev kimligi: G-XX}"
MODEL="${3:-}"
EK_NOT="${4:-}"

KOK="$(git rev-parse --show-toplevel)"
GOREV_DOSYA="$KOK/docs/gorevler/$GOREV.md"
[[ -f "$GOREV_DOSYA" ]] || { echo "Görev dosyası yok: $GOREV_DOSYA" >&2; exit 2; }

CODEX_BIN="${CODEX_BIN:-$HOME/Desktop/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}"
DAL="gorev/$GOREV"
AGAC="$KOK/.worktrees/$GOREV"
mkdir -p "$KOK/.ajan/logs" "$KOK/.ajan/ozet"
ZAMAN="$(date +%Y%m%d-%H%M%S)"
LOG="$KOK/.ajan/logs/$GOREV-$ARAC-$ZAMAN.log"
OZET="$KOK/.ajan/ozet/$GOREV-$ARAC.md"

# Create the worktree, or reuse it (for correction rounds)
if [[ ! -d "$AGAC" ]]; then
  if git -C "$KOK" show-ref --quiet "refs/heads/$DAL"; then
    git -C "$KOK" worktree add -q "$AGAC" "$DAL"
  else
    git -C "$KOK" worktree add -q -b "$DAL" "$AGAC" main
  fi
fi

# Privacy: real data must never be inside the worktree
if [[ -d "$AGAC/veri/gercek" ]] && [[ -n "$(ls -A "$AGAC/veri/gercek" 2>/dev/null)" ]]; then
  echo "DUR: worktree içinde veri/gercek dolu. Ajan çalıştırılmadı." >&2; exit 3
fi

ISTEM="Read AGENTS.md and the task file docs/gorevler/$GOREV.md. Carry out that task, staying within its scope.
Read docs/kararlar.md and the files referenced in the task. Never open veri/gercek/.
When you finish, run the tests and give your final message in the report format in AGENTS.md."
if [[ -n "$EK_NOT" && -f "$EK_NOT" ]]; then
  ISTEM="$ISTEM

CORRECTION ROUND — the orchestrator's notes:
$(cat "$EK_NOT")"
fi

echo "[$ARAC${MODEL:+ $MODEL}] $GOREV -> $AGAC (log: $LOG)"
case "$ARAC" in
  codex)
    "$CODEX_BIN" exec \
      --ignore-user-config \
      -m "${MODEL:-gpt-6.2-sol}" \
      -C "$AGAC" \
      -s workspace-write \
      -c sandbox_workspace_write.network_access=true \
      -c model_reasoning_effort="high" \
      -o "$OZET" \
      "$ISTEM" </dev/null >"$LOG" 2>&1 || echo "codex çıkış kodu: $?" >>"$LOG"
    ;;
  gemini)
    ( cd "$AGAC" && gemini ${MODEL:+-m "$MODEL"} --approval-mode auto_edit -p "$ISTEM" ) \
      </dev/null >"$LOG" 2>&1 || echo "gemini çıkış kodu: $?" >>"$LOG"
    # Gemini has no file for the last message; take the end of the log
    tail -n 40 "$LOG" >"$OZET"
    ;;
  *) echo "Bilinmeyen araç: $ARAC" >&2; exit 2 ;;
esac

# Objective evidence independent of the agent: diff and tests
{
  echo; echo "---"; echo "## Orkestratör doğrulaması"
  echo '```'; git -C "$AGAC" status --short | head -50; echo '```'
  if [[ -f "$AGAC/pyproject.toml" ]]; then
    echo "pytest:"; echo '```'
    (cd "$AGAC" && uv run pytest -q 2>&1 | tail -n 5) || true
    echo '```'
    echo "ruff:"; echo '```'
    (cd "$AGAC" && uv run ruff check . 2>&1 | tail -n 3) || true
    echo '```'
  fi
  echo "gizlilik:"; echo '```'
  (cd "$AGAC" && python3 "$KOK/scripts/gizlilik_kontrol.py" --tum 2>&1 | tail -n 5) || true
  echo '```'
} >>"$OZET"

echo "ÖZET: $OZET"
