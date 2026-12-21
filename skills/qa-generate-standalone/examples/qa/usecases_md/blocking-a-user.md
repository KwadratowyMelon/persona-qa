# Blocking a user — Persona QA Use Cases

- **Doc Source**: `docs/usage/access-control/blocking-users.md`
- **Total Use Cases**: 18 (3 sections)

## 2.0 Blocking a user (Overview)

### UC-BLOCKING-A-USER-001 — Block a user from their profile page
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: outside-user@example.com exists and has commented on one of your issues
1. Sign in as repo-owner@example.com and open outside-user's profile.
2. Choose Block and confirm.
3. Open your account settings and the list of blocked users.

**Expected**: outside-user is listed as blocked; outside-user receives no notification about it.

### UC-BLOCKING-A-USER-002 — Organization owner cannot block a member of the organization
- **Role**: Organization Owner (`org-owner@example.com`) · **Type**: permissions · **Priority**: P2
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

### UC-BLOCKING-A-USER-008 — You cannot block yourself
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: negative · **Priority**: P3
1. As repo-owner@example.com open account settings > Blocked users.
2. Enter your own username and Block.

**Expected**: Record whether the docs' unstated rule holds: refused with a clear message, or allowed; either way no 500 and no change to your repositories.

### UC-BLOCKING-A-USER-009 — Block a user from one of their comments
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P2
- **Preconditions**: outside-user has commented on an issue in your repository
1. As repo-owner@example.com open the comment's menu and choose Block user; confirm.

**Expected**: outside-user appears in your blocked users list; the comment stays visible.

### UC-BLOCKING-A-USER-010 — Block a user from account settings by username
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P2
1. As repo-owner@example.com open account settings > Blocked users.
2. Enter `outside-user` and Block.

**Expected**: outside-user is listed as blocked, the same as when blocked from the profile.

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

### UC-BLOCKING-A-USER-011 — Blocking removes your own stars, watches and assignments on their side
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: You star and watch outside-user's repository and are assigned to one of its issues; outside-user follows you
1. As repo-owner@example.com block outside-user.
2. Open outside-user's repository: stargazers, watchers and the issue's assignees.
3. Open your followers list.

**Expected**: You are no longer a stargazer, watcher or assignee on their repository, and outside-user no longer follows you.

### UC-BLOCKING-A-USER-012 — Cancelling the block keeps every relationship
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: negative · **Priority**: P2
- **Preconditions**: outside-user is a collaborator on your repository and stars it
1. As repo-owner@example.com choose Block on outside-user's profile.
2. Cancel the confirmation.

**Expected**: outside-user is not blocked and is still a collaborator and stargazer.

### UC-BLOCKING-A-USER-013 — Collaborator removed by a block loses push access
- **Role**: Outside User (`outside-user@example.com`) · **Type**: permissions · **Priority**: P1
- **Preconditions**: outside-user was a collaborator on repo-owner's repository; repo-owner has blocked outside-user
1. As outside-user push a branch to repo-owner's repository.

**Expected**: The push is rejected; outside-user no longer has write access.

### UC-BLOCKING-A-USER-017 — Cancelled transfer cannot be accepted from the old link
- **Role**: Repository Owner (`repo-owner@example.com`) · **Type**: negative · **Priority**: P1
- **Preconditions**: outside-user started transferring a repository to repo-owner; repo-owner has the transfer acceptance page open
1. As repo-owner@example.com block outside-user in another tab.
2. Back on the open acceptance page, select Accept transfer.

**Expected**: The transfer is refused as no longer pending; the repository still belongs to outside-user and no 500 error appears.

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

### UC-BLOCKING-A-USER-014 — Users who are not blocked are unaffected
- **Role**: Collaborator (write access) (`collaborator@example.com`) · **Type**: happy_path · **Priority**: P2
- **Preconditions**: repo-owner has blocked outside-user
1. As collaborator@example.com star, watch and comment on an issue in repo-owner's repository.

**Expected**: All actions succeed; the block concerns only outside-user.

### UC-BLOCKING-A-USER-015 — User blocked by an organization cannot be added to its teams
- **Role**: Organization Owner (`org-owner@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: The organization has blocked outside-user
1. As org-owner@example.com open a team and try to add outside-user as member.

**Expected**: The addition is refused with a message; the team's members are unchanged.

### UC-BLOCKING-A-USER-016 — Blocked user's remaining interactions are all refused
- **Role**: Outside User (`outside-user@example.com`) · **Type**: permissions · **Priority**: P2
- **Preconditions**: repo-owner has blocked outside-user; outside-user owns a repository
1. As outside-user try to follow repo-owner and watch their repository.
2. Try to transfer your repository to repo-owner.
3. Try to assign repo-owner to an issue and to add them as collaborator.

**Expected**: Each attempt is refused with a message; nothing changes for repo-owner.

### UC-BLOCKING-A-USER-018 — Comment sent from a page opened before the block is refused
- **Role**: Outside User (`outside-user@example.com`) · **Type**: negative · **Priority**: P2
- **Preconditions**: outside-user has an issue on repo-owner's repository open with a drafted comment
1. As repo-owner@example.com block outside-user.
2. As outside-user, without reloading, submit the drafted comment.

**Expected**: The comment is refused with a message and is not saved; reloading shows no new comment.
