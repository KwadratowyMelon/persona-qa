# Protected tags — Persona QA Use Cases

- **Doc Source**: `docs/usage/access-control/protected-tags.md`
- **Total Use Cases**: 8 (2 sections)

## 1.1 Protected tags > Setting up protected tags

### UC-PROTECTED-TAGS-001 — Owner protects release tags so only one collaborator can push them
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: Repository has a second user with write access (collaborator@example.com)
1. Sign in as repo-owner@example.com and open the repository's Settings > Tags page.
2. Enter the pattern `v*`, add collaborator@example.com as allowed user and select Save.
3. As collaborator@example.com run `git tag v1.0.0 && git push origin v1.0.0`.

**Expected**: The rule is listed on the Tags settings page and the collaborator's push of v1.0.0 succeeds.

### UC-PROTECTED-TAGS-002 — Collaborator not on the allowed list cannot push a protected tag
- **Role**: Collaborator (write access) (`collaborator@example.com`) · **Type**: permissions · **Priority**: P1
- **Preconditions**: Rule `v*` exists with only repo-owner@example.com allowed; collaborator@example.com has write access
1. As collaborator@example.com create tag `v2.0.0` locally.
2. Run `git push origin v2.0.0`.
3. Open the repository's Tags list in the web UI.

**Expected**: The push is rejected with a message naming the protected tag; v2.0.0 does not appear in the Tags list.

### UC-PROTECTED-TAGS-003 — Rule with empty allowed users and teams blocks everyone, including the owner
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: edge_case · **Priority**: P1
- **Preconditions**: Repository has no tag rules
1. As repo-owner@example.com add a rule for pattern `locked-*` and leave allowed users and teams empty; Save.
2. As repo-owner@example.com push tag `locked-1`.
3. As collaborator@example.com push tag `locked-2`.

**Expected**: Both pushes are rejected, as the docs state no one is allowed when the fields are empty. Record whether the owner is blocked too; the docs do not say.

### UC-PROTECTED-TAGS-004 — Collaborator cannot open the Tags settings page
- **Role**: Collaborator (write access) (`collaborator@example.com`) · **Type**: permissions · **Priority**: P2
- **Preconditions**: collaborator@example.com has write but not admin access
1. Sign in as collaborator@example.com and open the repository.
2. Look for Settings; then open `/<owner>/<repo>/settings/tags` directly.

**Expected**: Settings is not offered and the direct URL returns a 403/404 page, not a 500; no rule can be saved.

### UC-PROTECTED-TAGS-005 — Updating an existing protected tag is blocked, not just creating one
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: Tag `v1.0.0` exists; Rule `v*` allows only repo-owner@example.com
1. As collaborator@example.com move the tag: `git tag -f v1.0.0 HEAD` and `git push -f origin v1.0.0`.
2. As collaborator@example.com try `git push origin :v1.0.0` to delete it.

**Expected**: Both the forced update and the delete are rejected; v1.0.0 still points to the original commit.

## 1.2 Protected tags > Pattern protected tags

### UC-PROTECTED-TAGS-006 — Regex rule protects semantic-version tags only
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: No other tag rules
1. As repo-owner@example.com add the rule `/\Av\d+\.\d+\.\d+\z/` allowing only yourself.
2. As collaborator@example.com push `v2.1.0`, then push `v2.1`, then push `v2.1.0-rc1`.

**Expected**: Only `v2.1.0` is rejected; `v2.1` and `v2.1.0-rc1` are accepted because the anchored regex does not match them.

### UC-PROTECTED-TAGS-007 — Glob `v*` also matches tags that are not versions
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: Rule `v*` allows only repo-owner@example.com
1. As collaborator@example.com push the tags `version2` and `v`.
2. Push the tag `release-v1`.

**Expected**: `version2` and `v` are rejected (the docs list them as matches); `release-v1` is accepted.

### UC-PROTECTED-TAGS-008 — Invalid regular expression is refused when saving the rule
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: negative · **Priority**: P2
1. As repo-owner@example.com open Settings > Tags.
2. Enter the pattern `/v[0-9/` (unclosed bracket) and Save.

**Expected**: Saving fails with a readable validation error; no rule is stored and the page does not return a 500.
