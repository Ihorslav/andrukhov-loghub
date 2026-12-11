# Стратегія розгалуження: GitHub Flow

```
main ──●────────●───────────●──────── (завжди готова до розгортання; кожен коміт → образ sha-<commit> у GHCR)
        \      / \         /
         ●──●─●   ●──✗──●─●            feature/* — години/день; PR + CI (+ approve у команді)
          PR #1     PR #2 (CI червоний → злиття заблоковано, виправлення → зелений)
```

1. Створити гілку від актуальної `main`: `git switch -c feature/<коротка-назва>`.
2. Невеликі коміти, `git push -u origin feature/<…>`, відкрити pull request у `main`.
3. CI (`.github/workflows/ci.yml`) запускається автоматично; рев'ю — щонайменше одне схвалення в командній роботі; у навчальному проєкті з одним розробником GitHub не дозволяє схвалити власний PR, тому кількість схвалень — 0, а злиття блокують лише обов'язкові перевірки CI.
4. Злиття (merge commit — зберігає історію гілок, що спираються одна на одну, як ЛР3 → ЛР4 → ЛР5) лише з зеленими перевірками; гілка видаляється після злиття.
5. Реліз з номером версії — тег `vX.Y.Z` на коміті в `main`.

## Правила захисту гілки `main`

| Правило | Значення |
|---|---|
| Require a pull request before merging | так (PR обов'язковий); approvals: 0 — один розробник, у команді 1 + dismiss stale approvals |
| Require status checks to pass | `Lint (ruff, hadolint, compose, правила)`, `Unit / component tests`, `SCA + secrets (Trivy fs)`, `IaC (terraform fmt/validate, ansible-lint)`, `Build + scan + push (platform)`, `Build + scan + push (demo)`, `Integration (docker compose)` |
| Require branches to be up to date before merging | так |
| Block force pushes / deletions | так |
| Do not allow bypassing the above settings | так (включно з адміністраторами) |

Застосування правил через GitHub CLI (`gh auth login` потрібен один раз):

```bash
gh api -X PUT repos/Ihorslav/andrukhov-loghub/branches/main/protection --input .github/branch-protection.json
```
