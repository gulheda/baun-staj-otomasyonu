#!/usr/bin/env bash
# Usage: scripts/birlestir.sh <G-XX> "<kısa açıklama>"
# Merges an accepted task into main and removes the worktree.
set -euo pipefail
GOREV="${1:?G-XX}"; ACIKLAMA="${2:-$GOREV tamamlandı}"
KOK="$(git rev-parse --show-toplevel)"; AGAC="$KOK/.worktrees/$GOREV"
if [[ -n "$(git -C "$AGAC" status --porcelain)" ]]; then
  git -C "$AGAC" add -A && git -C "$AGAC" commit -qm "$GOREV: $ACIKLAMA"
fi
python3 "$KOK/scripts/gizlilik_kontrol.py" --dal "gorev/$GOREV"
git -C "$KOK" merge --no-ff -q "gorev/$GOREV" -m "$GOREV: $ACIKLAMA"
git -C "$KOK" worktree remove "$AGAC"
git -C "$KOK" branch -q -d "gorev/$GOREV"
git -C "$KOK" push -q origin main || echo "UYARI: push başarısız (internet?). Sonra: git push origin main"
echo "Birleştirildi: $GOREV"
