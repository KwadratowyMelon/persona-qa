# Orders

Orderly keeps track of customer orders. What you can do depends on your role.

| Action | Viewer | Operator | Supervisor | Admin |
|---|---|---|---|---|
| See orders | yes | yes | yes | yes |
| Create orders and add notes | no | yes | yes | yes |
| Approve orders and export the list | no | no | yes | yes |
| Delete orders | no | no | no | yes |

Buttons and links for actions that your role does not have are not shown.

## Sign in

Sign in with your e-mail and password. Your e-mail and role are shown at the top of every page, next to **Sign out**.

## Order list

The list shows every order with its number, customer, date, status and total. A status is Open, Approved or Shipped.

- **Customer** finds orders whose customer name contains the text. Capital letters do not matter.
- **Status** shows only the orders with that status.
- Press **Apply** to use both. If nothing matches, the page says "No orders found."
- Click a column heading to sort by it. Click it again to reverse the order. Totals are sorted by amount.

## New order

Enter the customer, product, unit price, quantity and, if there is one, the discount in percent.

- The quantity is a whole number from 1 to 999.
- The discount is a whole number from 0 to 50.
- The total is the unit price times the quantity, less the discount on that whole amount.

If a value is not allowed, the order is not created and a message says why.

## Order details

Click an order number to open it. The page shows all its data.

### Notes

Type a note and press **Save note**. The note is kept with the order, with the e-mail of the person who wrote it, and everyone who opens the order sees it.

### Approving an order

A supervisor or an admin presses **Approve** on an open order. Its status changes to Approved.

### Deleting an order

An admin presses **Delete**. The app asks for confirmation first. If you cancel, the order stays. A deleted order cannot be restored.

## Export

**Export CSV**, next to the filters, downloads the list as a file. It contains the orders that the current filters show, in the same order.
