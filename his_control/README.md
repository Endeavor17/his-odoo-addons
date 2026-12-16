# HIS Internal Control

One role, **Internal Controller**, for the person who reviews the steps that one colleague takes alone
(decision of 2026-12-16). It opens one menu, **Control**, and writes nothing.

| Menu | Shows |
|---|---|
| Purchases | Steps of each file, requests, orders, anomalies, supplier invoices, supplier payments |
| Tills and Meals | Cash gaps, transfers and counts; meal credit corrections |
| Pay and Hours | Teacher pay lines and decisions; monthly sheets; worked hours, lateness, unjustified absences, overtime |
| Rights | Stand-ins; people who hold two incompatible roles |

**Left out on purpose:** salaries, employee contracts, sick and maternity days, anomaly explanations, candidates,
students, customer invoices. The teacher pay *run* is left out too: its attachments hold identity cards and bank
details. The limits are record rules, so they also hold through the API.

The role is refused to anyone who buys, invoices, receives goods, sells at a till, corrects meal credits, runs HR or
teacher pay, or gives access rights (`his_access_base/models/separation.py`).

Install: `odoo-upgrade --install his_control` on the server, then give the role to a job position.
