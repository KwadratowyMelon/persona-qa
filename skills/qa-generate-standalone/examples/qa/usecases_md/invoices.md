# Invoices — Persona QA Use Cases

- **Doc Source**: `docs/manual/invoices.md`
- **Total Use Cases**: 4 (2 sections)

## 1.1 Invoices > Create an invoice

### UC-INVOICES-001 — Accountant creates an invoice with two line items
- **Role**: Accountant (`accountant@example.com`) · **Type**: happy_path · **Priority**: P1
- **Preconditions**: A customer exists
1. Sign in as accountant@example.com.
2. Open Invoices and click New invoice.
3. Pick the customer, set today as issue date, add two line items and save.

**Expected**: The invoice is saved and appears first in the Invoices list with the correct total.

### UC-INVOICES-002 — Due date before issue date is rejected
- **Role**: Accountant (`accountant@example.com`) · **Type**: negative · **Priority**: P2
- **Preconditions**: A customer exists
1. Sign in as accountant@example.com.
2. Start a new invoice with issue date 2026-03-10 and due date 2026-03-09.
3. Try to save.

**Expected**: Saving is blocked with a clear message on the due date field; no invoice is created.

### UC-INVOICES-003 — Viewer cannot create an invoice
- **Role**: Read-Only Viewer (`viewer@example.com`) · **Type**: permissions · **Priority**: P1
1. Sign in as viewer@example.com.
2. Open Invoices and look for New invoice.
3. Open /invoices/new directly.

**Expected**: The button is hidden and the URL shows an access-denied page; no invoice is created and no 500 error appears.

## 1.2 Invoices > Delete an invoice

### UC-INVOICES-004 — Cancelling the delete confirmation keeps the draft
- **Role**: Accountant (`accountant@example.com`) · **Type**: edge_case · **Priority**: P2
- **Preconditions**: A draft invoice exists
1. Sign in as accountant@example.com.
2. Click Delete on the draft invoice.
3. Click Cancel in the confirmation dialog, then reload the list.

**Expected**: The draft is still listed, unchanged.
