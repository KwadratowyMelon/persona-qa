# Coverage report

## Summary

- 2 chapters, 6 sections, 15 use cases, 5 roles.
- 0 of 6 sections have all four types.

## Sections × types

| # | Section | happy_path | edge_case | negative | permissions | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0 | Protected tags (Overview) | **0** | **0** | **0** | **0** | **0** |
| 1.1 | Protected tags > Setting up protected tags | 1 | 2 | **0** | 2 | 5 |
| 1.2 | Protected tags > Pattern protected tags | 1 | 1 | 1 | **0** | 3 |
| 2.0 | Blocking a user (Overview) | 1 | 1 | 1 | **0** | 3 |
| 2.1 | Blocking a user > When you block a user | **0** | 2 | **0** | **0** | 2 |
| 2.2 | Blocking a user > When you block a user, the user cannot | **0** | **0** | **0** | 2 | 2 |

### Sections with no use cases

- 1.0 Protected tags (Overview)

### Sections missing a type

- 1.1 Protected tags > Setting up protected tags: no negative
- 1.2 Protected tags > Pattern protected tags: no permissions
- 2.0 Blocking a user (Overview): no permissions
- 2.1 Blocking a user > When you block a user: no happy_path, negative, permissions
- 2.2 Blocking a user > When you block a user, the user cannot: no happy_path, edge_case, negative

## Roles × chapters

| Role | Protected tags | Blocking a user | Total |
| --- | --- | --- | --- |
| Repository Owner (`repo-owner`) | 6 | 3 | 9 |
| Collaborator (write access) (`collaborator`) | 2 | **0** | 2 |
| Organization Owner (`org-owner`) | **0** | 1 | 1 |
| Site Administrator (`site-admin`) | **0** | 1 | 1 |
| Outside User (`outside-user`) | **0** | 2 | 2 |

### Roles without use cases

None.

### Restricted roles never tested for permissions

- repo-owner (1 forbidden action(s))
- org-owner (1 forbidden action(s))

## Forbidden actions not tested

- repo-owner: "Change other users' repositories".
- org-owner: "Block a user who is an organization member": only a `negative` case (UC-BLOCKING-A-USER-002), no `permissions` case.
- outside-user: "Push to repositories they do not collaborate on".

## Questions the docs leave open

- 1.1 Does a rule with empty allowed users/teams also block the repository owner and site admins? (UC-PROTECTED-TAGS-003)
- 1.1 Is deleting a protected tag covered by the rule, or only create/update? (UC-PROTECTED-TAGS-005)
- 1.2 What happens when a tag matches two rules with different allowed users?
- 2.0 What does the blocked user see when an action is refused (message, hidden button)?
- 2.1 Does unblocking restore removed stars, watches, collaborations or assignments?

## Not covered

- 2.0 Blocking a user from one of their comments (docs list it as a way to block).
- 2.0 Blocking from account settings, as opposed to the profile page.
- 2.1 "The user stops following you" / "you stop following the user" are checked only one way (UC-BLOCKING-A-USER-004).
- 2.2 Blocked user cannot follow you, watch, transfer repositories to you, assign you, add you as collaborator.
- 2.2 "Be added as team member (if blocked by an organization)".
