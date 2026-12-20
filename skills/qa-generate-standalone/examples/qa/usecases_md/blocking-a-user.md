# Blocking a user — Persona QA Use Cases

- **Doc Source**: `docs/usage/access-control/blocking-users.md`
- **Total Use Cases**: 7 (3 sections)

## 2.0 Blocking a user (Overview)

### UC-BLOCKING-A-USER-001 — Block a user from their profile page
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: outside-user@example.com exists and has commented on one of your issues
1. Sign in as repo-owner@example.com and open outside-user's profile.
2. Choose Block and confirm.
3. Open your account settings and the list of blocked users.

**Expected**: outside-user is listed as blocked; outside-user receives no notification about it.

### UC-BLOCKING-A-USER-002 — Organization owner cannot block a member of the organization
- **Role**: Organization Owner (`org-owner@example.com`) · **Type**: negative · **Priority**: P2
- **Preconditions**: collaborator@example.com is a member of the organization
1. Sign in as org-owner@example.com and open the organization's settings for blocked users.
2. Try to block collaborator@example.com.

**Expected**: The block is refused with a clear message (docs: owners can block users who are not members); membership is unchanged.

### UC-BLOCKING-A-USER-003 — Blocked site administrator can still act on the blocker's repository
- **Role**: Site Administrator (`site-admin@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: repo-owner@example.com has blocked site-admin@example.com
1. Sign in as site-admin@example.com.
2. Open an issue on repo-owner's repository and comment on it.
3. Star the repository.

**Expected**: All actions succeed, as the docs state admins keep all permissions when blocked.

## 2.1 Blocking a user > When you block a user

### UC-BLOCKING-A-USER-004 — Blocking removes collaboration, stars, watches and assignments in both directions
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: edge_case · **Priority**: P1
- **Preconditions**: outside-user is a collaborator on your repo, stars and watches it, and is assigned to one of its issues; You follow outside-user and are a collaborator on one of their repositories
1. As repo-owner@example.com block outside-user.
2. Check your repo's collaborators, stargazers, watchers and the issue's assignees.
3. Check your following list and your access to outside-user's repository.

**Expected**: outside-user is gone from collaborators, stars, watchers and assignees; you no longer follow them and lost collaborator access to their repo.

### UC-BLOCKING-A-USER-005 — Blocking cancels a pending repository transfer
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: outside-user has started transferring a repository to you
1. As repo-owner@example.com block outside-user.
2. As outside-user open the repository's settings.

**Expected**: The transfer is no longer pending and the repository still belongs to outside-user.

## 2.2 Blocking a user > When you block a user, the user cannot

### UC-BLOCKING-A-USER-006 — Blocked user cannot open issues, comment, star or fork
- **Role**: Outside User (`outside-user@example.com`) · **Type**: permissions · **Priority**: P1
- **Preconditions**: repo-owner@example.com has blocked outside-user@example.com; repo-owner has a public repository with an open issue
1. As outside-user open the repository and try to create a new issue.
2. Try to comment on and react to the existing issue.
3. Try to star and fork the repository.

**Expected**: Every action is refused with a message, not silently ignored and not a 500; nothing is created.

### UC-BLOCKING-A-USER-007 — Blocked user's @mention sends no notification
- **Role**: Outside User (`outside-user@example.com`) · **Type**: permissions · **Priority**: P2
- **Preconditions**: repo-owner@example.com has blocked outside-user@example.com
1. As outside-user write `@repo-owner` in a comment on a third party's issue.
2. As repo-owner open notifications.

**Expected**: repo-owner gets no notification for that mention.
