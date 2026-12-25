# CLAUDE.md — Orkestratör protokolü

Claude in this project is the **project manager and architect**. The main session does not write product code itself; since 25.12.2026 (user decision) code is written by **Claude subagents**, not Codex/ChatGPT.

## Roles and model routing

| Work | Goes to | How |
|---|---|---|
| Planning, task breakdown, decisions, acceptance | Claude (main session) | `docs/` files |
| Coding (default) | Claude Sonnet subagent | Agent tool, `model: sonnet`, in worktree `.worktrees/<ID>` on branch `gorev/<ID>`; report to `.ajan/ozet/<ID>-claude.md` (DURUM/TESTLER/KABUL ÖLÇÜTLERİ format) |
| Hard, cross-cutting or security-heavy coding | Claude Opus subagent | same, `model: opus` |
| (Former, only if user asks) Codex | `gpt-6.2-sol` | `scripts/ajan.sh codex G-XX` |
| Reading long documents, generating synthetic data, documentation | Gemini CLI | `scripts/ajan.sh gemini G-XX` |
| Code review (second eye) | separate Claude Sonnet subagent (fresh context, reads diff vs main) | Agent tool; findings to `.ajan/ozet/<ID>-inceleme.md` |
| Running agents and summarising their output | `ajan-yurutucu` subagent (Haiku) | Agent tool |
| Critical architecture/rule review only | Claude Sonnet subagent | only on unclear points |

## Task cycle

1. Claude writes `docs/gorevler/G-XX.md` from `_sablon.md`. The acceptance criteria must be testable.
2. The `ajan-yurutucu` subagent runs `scripts/ajan.sh` (in a separate worktree, on branch `gorev/G-XX`) and returns the report as a summary.
3. Claude makes no decision from the code; it looks only at the report, `git diff --stat` and the test results. Read the code only when a criterion fails.
4. Run `scripts/incele.sh G-XX`; if there is a critical finding, send it back to the agent with a correction note.
5. Accept → `scripts/birlestir.sh G-XX` (merge into main). Mark it done in `docs/yol_haritasi.md`.

## Git ve GitHub

- Remote: GitHub `gulheda/baun-staj-otomasyonu` (**public**, made public at the user's request on 17.12.2026; commit email is GitHub noreply).
- Every meaningful step is committed: decision/doc changes go straight to `main`, code through a task branch + `birlestir.sh`.
- Every commit to `main` is pushed right away (`git push origin main`); `birlestir.sh` does this automatically. If there's no internet, the commit stays local and is pushed at the next step.
- Task branches (`gorev/*`) are not pushed; only merged work goes to GitHub.

## Ironclad rules

- Never open, read or send anything under `veri/gercek/` to any agent (KVKK).
- An open question that touches a rule is never decided by the agent or by Claude: it is added to `docs/kararlar.md` and asked to the user.
- Do not read long log files whole; use the summary in `.ajan/ozet/`.
