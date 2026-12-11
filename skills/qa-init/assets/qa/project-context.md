# Project QA Context

Use this file to document project-specific UI conventions, seed records, login flows, and known baseline console warnings that should NOT be reported as regressions.

## Login Flow
- Login URL: `/` (or `/login`)
- Credentials come from `qa/roles.json` (`username` / `password`).

## Known Baseline Console Warnings (Ignore)
- *(Add benign dev-mode warnings here so `/qa-test` focuses on real defects.)*

## Historical Bug Patterns to Probe
- Confirm destructive actions (delete buttons) show confirmation modals.
- Verify empty/invalid form submissions highlight fields clearly without duplicate error text or HTTP 500 responses.
- Verify restricted roles cannot access or mutate unauthorized screens or API actions.
