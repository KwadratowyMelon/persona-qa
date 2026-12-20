# Use case index

| Chapter | Source | Sections | Use cases | File |
| --- | --- | --- | --- | --- |
| Protected tags | `docs/usage/access-control/protected-tags.md` | 2 | 8 | [protected-tags.md](./protected-tags.md) |
| Blocking a user | `docs/usage/access-control/blocking-users.md` | 3 | 7 | [blocking-a-user.md](./blocking-a-user.md) |

## Questions the docs leave open

- Protected tags: does a rule with empty allowed users/teams also block the repository owner and site admins? (UC-PROTECTED-TAGS-003)
- Protected tags: what happens when a tag matches two rules with different allowed users?
- Protected tags: is deleting a protected tag covered by the rule, or only create/update? (UC-PROTECTED-TAGS-005)
- Blocking: what does the blocked user see when an action is refused (message, hidden button)?
- Blocking: does unblocking restore removed stars, watches, collaborations or assignments?

## Not covered

- Blocking from a comment (docs mention it, no case yet); team-member block by an organization.
