# Coverage report

## Summary

- 2 chapters, 6 sections, 34 use cases, 5 roles.
- 6 of 6 sections have all four types.
- Cases tagged `doc-gap` (record the outcome, not pass/fail): 2 (UC-BLOCKING-A-USER-008, UC-PROTECTED-TAGS-003).
- Negatives by kind: bad-input 3, wrong-state 1, broken-rule 0, consequence-check 2, cancel 2.

## Sections × types

| # | Section | happy_path | edge_case | negative | permissions | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0 | Protected tags (Overview) | 1 | 1 | 1 | 1 | 4 |
| 1.1 | Protected tags > Setting up protected tags | 1 | 2 | 2 | 3 | 8 |
| 1.2 | Protected tags > Pattern protected tags | 1 | 1 | 1 | 1 | 4 |
| 2.0 | Blocking a user (Overview) | 3 | 1 | 1 | 1 | 6 |
| 2.1 | Blocking a user > When you block a user | 1 | 2 | 2 | 1 | 6 |
| 2.2 | Blocking a user > When you block a user, the user cannot | 1 | 1 | 1 | 3 | 6 |

### Sections with no use cases

None.

### Sections skipped (navigation only)

None.

### Sections missing a type

None.

## Roles × chapters

| Role | Protected tags | Blocking a user | Total |
| --- | --- | --- | --- |
| Repository Owner (`repo-owner`) | 10 | 9 | 19 |
| Collaborator (write access) (`collaborator`) | 5 | 1 | 6 |
| Organization Owner (`org-owner`) | **0** | 2 | 2 |
| Site Administrator (`site-admin`) | **0** | 1 | 1 |
| Outside User (`outside-user`) | 1 | 5 | 6 |

### Roles without use cases

None.

### Restricted roles never tested for permissions

None.

## Forbidden actions not tested

None.

### Tested

- repo-owner: Change other users' repositories — UC-PROTECTED-TAGS-014
- collaborator: Change repository settings — UC-PROTECTED-TAGS-004
- collaborator: Create or update a protected tag unless allowed by the rule — UC-PROTECTED-TAGS-002, UC-PROTECTED-TAGS-003, UC-PROTECTED-TAGS-015
- org-owner: Block a user who is an organization member (docs: only non-members) — UC-BLOCKING-A-USER-002
- outside-user: Push to repositories they do not collaborate on — UC-PROTECTED-TAGS-012, UC-BLOCKING-A-USER-013
- outside-user: Interact with a user who blocked them — UC-BLOCKING-A-USER-006, UC-BLOCKING-A-USER-007, UC-BLOCKING-A-USER-016

## Questions the docs leave open

- 1.1 Does a rule with empty allowed users/teams also block the repository owner and site admins? (UC-PROTECTED-TAGS-003)
- 1.1 Is deleting a protected tag covered by the rule, or only create/update? (UC-PROTECTED-TAGS-005)
- 1.2 What happens when a tag matches two rules with different allowed users?
- 2.0 What does the blocked user see when an action is refused (message, hidden button)?
- 2.1 Does unblocking restore removed stars, watches, collaborations or assignments?

## Not covered

None.
