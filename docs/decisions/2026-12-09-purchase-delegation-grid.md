# 2026-12-09: Purchase delegation grid and separation of duties

Status: **decided** by the Digital Transformation Director, 2026-12-09.
Context: Finance replied to our purchase/finance defaults (spec
`docs/superpowers/specs/2026-11-24-purchase-finance-complement-design.md`)
with a 9-step delegation grid. The grid let one person request, approve,
order, check the invoice and pay on the same file, mostly through stand-ins.

## Decision

The grid that applies (roles, not people):

| Step | Who |
|---|---|
| 1. Purchase request (category chosen first: stock, services, fixed assets) | Head of the requesting department |
| 2. Request approval | Purchasing officer for usual purchases; Executive Director for investments. Finance's "Executive Director approves every request" is **rejected** (as on 2026-11-22). |
| 3. Supplier record | Purchasing |
| 4. Supplier file validation | Finance, never the user who created the supplier. A RIB is entered and trusted by two different users. |
| 5. Quote choice | Purchasing. The Executive Director approves the chosen quote **only from 100,000 DA excl. tax** (the 3-quote tier). Finance's "Director approves every quote" is **rejected**. |
| 6. Purchase order | Purchasing |
| 7. Order validation | Finance; the Finance Head above a threshold set by senior management |
| 8. Receipt / service done | Storekeeper / requesting department. Finance cannot validate receipts. |
| 9. Invoice check (3-way match) | Finance, never the user who created or validated the order |
| 10. Payment | Finance Head; above a threshold set by senior management, a second signer (Executive Director) |

Stand-ins:
- A stand-in can never validate two steps of the same file. The system blocks
  it and the step goes to a third person named in writing, outside Finance.
- Finance never stands in for Purchasing.
- Within Finance, the same user cannot validate an order and check its
  invoice. (The broader rule that also counted supplier validation was dropped
  the same day: a supplier serves many files, so it would block the small
  Finance team. See the design spec.)

Accepted from Finance's reply: one Finance profile; supplier documents (RC or
licence, RIB or RIP, auto-entrepreneur/artisan card, NIS optional for
auto-entrepreneurs, tax certificate for individuals); reservations recorded
and lifted one by one; account classification and journal codes; no
withholding tax; request category chosen first.

## Waiting on Finance (built with defaults meanwhile, see the design spec §6)

1. The expected stock entries (Odoo 19 books the purchase at the bill and the
   stock variation at closing, account 603).
2. Class 6 sub-accounts per type of service.
3. One item bought for two uses (coffee resold vs consumed internally).

## Still to fix

- The amounts of the two "senior management" thresholds (order validation by
  the Finance Head, second payment signer) are not set yet.
- Today's build lets Finance create suppliers, does not stop the same user from
  entering and trusting a RIB, and does not stop an order's confirmer from
  checking its invoice. Fixing these changes access rules: plan it with the
  grid work.
