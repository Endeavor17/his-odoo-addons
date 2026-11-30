# his_hr_lifecycle — revues de contrat, abattement CNAS, départ

Spec : `docs/superpowers/specs/2026-11-29-hr-wave1-design.md` (§ 6.3).

Salariés **et** enseignants. Ne lit ni n'écrit aucune donnée Campus+ ou InSite (test à l'appui).

- **Revue de contrat** (W2-05) : à J-30 de la fin d'essai ou de CDD, enquête à la responsable
  (relance J-15 à elle, escalade J-7 à la Responsable RH), décision de la Responsable RH seule,
  lettre + décharge, trace au CV interne. « Ne pas renouveler » ouvre un départ en brouillon.
- **Abattement CNAS** (W2-04) : dépôt dans le délai (10 j, à confirmer), relance tant que la
  décision manque, paie prévenue, fin d'abattement dans l'échéancier.
- **Départ** (p.4) : liste générée depuis les biens détenus (`stock.lot.his_holder_employee_id`),
  quitus par la responsable, relances, puis **l'assistant de départ d'Odoo** à la date effective
  (archive l'employé et son compte), certificat + reçu pour solde, déclaration de sortie CNAS.

Solde de congés et heures sup non récupérées : saisis à la main jusqu'à la vague 2.
