# his_purchase_finance — accounts set up by the module

At install and at upgrade, `hooks.setup_accounts` adds what is missing (never
changes an existing account):

- the purchase stock, stored-purchase and consumption sub-accounts per point of
  sale (`30xxxx`, `31xxxx`, `32xxxx`, `38xxxx`, `60xxxx`), Copy Center raw
  materials included (`310100`, `381100`, `601100`);
- the payables `401000`, `401200`, `404000` and the purchase journals AGEN,
  ACOP, ACAF, ARES.

## Service categories → class 6 account

A product category with one of these names (case ignored) gets this expense
account, only if it has no account of its own (it reads the company default):

| Category name        | l10n_dz account                                   |
|----------------------|---------------------------------------------------|
| Rent                 | 613000 Locations                                  |
| Maintenance          | 615000 Entretien, réparations et maintenance      |
| Insurance            | 616000 Primes d'assurances                        |
| Documentation        | 618000 Documentation et divers                    |
| Fees                 | 622000 Rémunérations d'intermédiaires et honoraires |
| Advertising          | 623000 Publicité, publication, relations publiques |
| Transport            | 624000 Transports de biens et transport collectif |
| Travel               | 625000 Déplacements, missions et réceptions       |
| Postal and Telecom   | 626000 Frais postaux et de télécommunications     |
| Bank Services        | 627000 Services bancaires et assimilés            |

No category is created: the catalogue manager creates the service categories.
"Training Services" (his_hr_training) is not mapped: the chart has no training
account, Finance chooses one.

Finance changes any of these in Inventory › Configuration › Product
Categories (Account Properties).
