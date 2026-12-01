# his_hr_time — pointages des tourniquets, anomalies, heures supplémentaires

Spec : `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md` (§ 6.4). Plan :
`docs/superpowers/plans/2026-12-01-hr-wave2-pr2-time.md` (décisions numérotées).

Le module natif **Présences** (`hr_attendance`) porte les présences et le calcul des heures
supplémentaires ; ce module y amène les tourniquets ZKTeco et le contrôle quotidien du TO-BE W2-02.

- **Pointages.** Chaque salarié porte son identifiant ZK (fiche salarié, onglet RH, « Tourniquets »).
  Deux entrées, un seul code : Dossiers RH > Pointage > Importer les pointages (CSV ou XLSX exporté du
  logiciel ZKTeco, noms des colonnes gardés pour la fois suivante), ou la méthode
  `his.hr.punch.his_import_rows(rows)` appelée par l'API externe avec un compte de **service** portant
  le rôle « Flux des tourniquets » (crée des pointages, rien d'autre). Heures en heure locale du campus.
  Un même pointage importé deux fois n'est gardé qu'une fois ; un identifiant inconnu est gardé
  (filtre « Sans salarié ») et rattaché dès que la RH saisit l'identifiant sur la fiche.
- **Présences.** Par salarié et journée de travail : premier pointage = arrivée, dernier = départ
  (les pauses ne sont pas payées à part). Un pointage seul ne fait pas de présence. Un import tardif
  refait la journée. Une présence saisie à la main par la RH n'est jamais touchée. **Poste de nuit** :
  « Début de la journée de travail » sur l'horaire (ex. 12 h pour 20 h → 6 h) ; la nuit entière compte
  pour une journée.
- **Contrôle quotidien** (6 h, la veille) : pour chaque salarié suivi (« Pointage suivi » sur le
  contrat, coché par défaut ; à décocher pour les vacataires) qui a un identifiant ZK et devait
  travailler selon son horaire, déduction faite des congés validés, jours fériés et arrêts déclarés
  (même pas encore validés) : **absence**, **retard**, **départ anticipé**, **pointage manquant**.
  **Garde-fou** : si aucun pointage n'a été importé ce jour-là pour la société, aucune anomalie,
  une alerte « Aucune donnée des tourniquets » à l'agent de pointage.
- **Justification.** Le salarié justifie depuis Congés > Mes anomalies de pointage : un motif de la
  liste (configurable, chaque motif dit s'il est payé) et une pièce facultative. L'agent de pointage
  accepte ou refuse (motif du refus obligatoire) ; il peut aussi justifier à la place du salarié,
  même après le délai. La responsable voit les anomalies et le motif de son équipe, **jamais**
  l'explication ni la pièce (loi 18-07).
- **Notifications coupées par défaut** : le premier mois tourne en parallèle de l'Excel. Une fois
  activées (Paramètres > Dossiers RH > Pointage), salarié et responsable reçoivent une activité avec
  le délai ; sans réponse, l'anomalie devient **injustifiée**. Une absence injustifiée (ou refusée)
  n'ouvre pas droit au congé annuel.
- **Heures supplémentaires.** Barème « Algeria (to validate) » posé sur tous les contrats ; les
  heures sont **à approuver** (réglage de la société). La responsable demande à l'avance (Dossiers
  RH > Pointage > Demandes d'heures supplémentaires, pour son équipe, jamais pour elle-même) : sa
  demande vaut approbation, et les heures du jour sont approuvées d'office si la demande les couvre.
  Au-delà, ou sans demande, l'agent de pointage tranche dans l'écran natif. **Urgence** : saisie
  après coup dans le délai, signalée à la RH. Au-delà d'un seuil mensuel (désactivé par défaut), la
  demande attend la direction RH.
- **Changements d'horaire** : un autre horaire pour une personne, ou un échange entre deux
  personnes, sur une ou plusieurs dates, avant ou après coup (dans le délai) ; les jours déjà
  contrôlés sont recontrôlés.
- **Compteurs et seuils** : le 1er du mois, jours d'absence injustifiée et retards du mois écoulé ;
  au-delà d'un seuil, une alerte (une par mois et par nature, l'historique reste) pour la
  responsable et l'administration RH. La suite disciplinaire reste humaine. Le 1er décembre, rappel
  à l'administration RH de saisir les jours fériés de l'année suivante.
- **Rôles** : l'agent de pointage reçoit « Présences : gérer toutes les présences » ; la direction
  RH, l'administration des barèmes. Le pointage par le bouton d'Odoo reste coupé : les tourniquets
  sont la seule source.

## Valeurs à valider (Paramètres > Dossiers RH > Pointage)

| Réglage | Défaut | Source |
|---|---|---|
| Tolérance de retard | 10 min | TO-BE W2-02 Δ3 (à fixer par la RH) |
| Délai de réponse à une anomalie | 2 jours ouvrés | TO-BE W2-02 Δ4 |
| Prévenir salariés et responsables | non | spec § 8 : un mois en parallèle |
| Seuil d'absences injustifiées / de retards par mois | 0 (désactivé) | TO-BE Δ10, Adm. 34 : vides tant que la RH ne les fixe pas |
| Approbation de la direction RH au-delà de N heures sup. par mois | 0 (jamais) | spec § 6.4 |
| Barème : 40 h par semaine, +50 % | | Loi 90-11 art. 22 et 31 |
| Barème : jours de repos et fériés ×2, tolérance 15 min | | à fixer par la RH |

## Limites connues

- Le délai des urgences et des changements d'horaire est compté en jours calendaires (celui des
  anomalies en jours ouvrés).
- Une demande d'heures supplémentaires vaut pour une personne et un jour.
- Un échange d'horaire de nuit garde le « début de journée » de l'horaire propre du salarié pour
  dater ses pointages.
