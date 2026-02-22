# Development Flow

## Git Flow

```
Clarify task -> branch with git -> test -> PR -> merge to main -> deploy
```

---

## End-to-End Cycle

### 1. Confirm Task

Use `PROGRAM.md` and `STATUS.yml` to confirm what to build now.

### 2. Sync and Create Feature Branch

```bash
cd <repo-path-from-resource-map>
git pull
git checkout -b feature/<name>

# Install dependencies (based on project stack)
# pnpm install / go mod download / cargo fetch / pip install -r requirements.txt
```

### 3. Develop and Commit

Develop on `feature/<name>` and commit:

```bash
# Validation commands (based on project stack)
# pnpm check / go vet ./... / cargo test / pytest
git status
git add <files>
git commit -m "feat: xxx"
git push
```

Update `STATUS.yml` during development to track progress.

### 4. Create PR

```bash
cd <repo-path-from-resource-map>
gh pr create --base main --head feature/<name>
```

### 5. Merge

```bash
cd <repo-path-from-resource-map>
gh pr merge <PR-number> --merge --delete-branch
```

### 6. Post-Merge Sync

```bash
cd <repo-path-from-resource-map>
git pull
```

### 7. Update Program Status

Update `STATUS.yml`. If the Program is complete, write `workspace/RESULT.md`.

---

## Branch Types

| Branch | Purpose |
|------|------|
| `main` | Stable release line |
| `dev` | Integration testing (optional) |
| `feature/*` | Feature development |
| `fix/*` | Bug fixes |

---

## Commit Convention

Format: `<type>: <description>`

| Type | Meaning |
|------|------|
| `feat` | New feature |
| `fix` | Bug fix |
| `docs` | Documentation |
| `refactor` | Refactor |
| `test` | Tests |
| `chore` | Misc maintenance |

Examples:
- `feat: add user authentication`
- `fix: resolve race condition in queue`
- `refactor: extract message parser`

---

## Deployment (Optional)

Describe your deployment mechanism here. Remove this section if not needed.
