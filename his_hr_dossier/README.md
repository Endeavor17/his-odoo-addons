# his_hr_dossier — socle RH

Spec : `docs/superpowers/specs/2026-11-29-hr-wave1-design.md` (§ 6.2).
Plans : `docs/superpowers/plans/2026-11-29-hr-wave1-pr1-core-and-departure.md`, `docs/superpowers/plans/2026-11-30-hr-wave1-pr2-hiring-and-induction.md`.

Ce que chaque processus RH réutilise, sans rien savoir de l'embauche ni du départ.

| Pièce | Modèle | Rôle |
|---|---|---|
| Rôles RH | groupes `group_hr_*` | accordés par le poste (rôles du catalogue), jamais à la main ; « RH Formation » est RH, « Chargé du pointage » ne l'est pas |
| Titulaires | `res.company._his_hr_user(role)` | qui reçoit les tâches : réglage, sinon 1er membre du groupe, sinon l'admin |
| Dossier | `his.hr.document(.type)` | pièces exigées par type de contrat (`_his_required`), 4 niveaux de confidentialité, conservation signalée (jamais supprimée) ; une pièce peut exister avant le salarié (embauche, dans `his_hr_lifecycle`) |
| Échéancier | `his.hr.deadline` | alimenté depuis la source (`_his_sync`), alerte / relance / escalade, une marche par jour |
| Décharges | `his.hr.acknowledgement` | lien personnel `/his/hr/ack/<jeton>` (nom tapé + empreinte du PDF), ou scan papier ; le signataire (`signer_name`, `signer_email`) peut ne pas encore être salarié |

## Points d'accroche pour les autres modules

- `his.hr.deadline._his_on_alert / _his_on_reminder / _his_on_escalation` : surcharger par `kind`.
- `<modèle source>._his_on_acknowledged(ack)` : appelé une fois quand une décharge est signée ou scannée.

## Pièges

- `mail.template` : `use_default_to` vaut True par défaut en 19 et ignore alors `email_to`.
- Les dates de contrat de `hr.version` sont `groups="hr.group_hr_manager"` : « RH administrative » l'implique.
- Le menu « Dossiers RH » est une application à part : `his_access_base` réserve « Employés » à l'annuaire.
- Un employé archivé perd ses échéances de **contrat** seulement ; la déclaration de sortie CNAS survit.
