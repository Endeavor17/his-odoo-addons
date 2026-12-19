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
  (les pauses ne sont pas payées à part). Un pointage seul, ou deux passages à moins de 5 minutes
  (badge passé deux fois), ne fait pas de présence. Un import tardif refait la journée. Une présence
  saisie ou corrigée à la main par la RH n'est plus jamais touchée. **Poste de nuit** : « Début de la
  journée de travail » sur l'horaire (ex. 12 h pour 20 h → 6 h) ; la nuit entière compte pour une
  journée, selon l'horaire en vigueur ce jour-là (changement d'horaire compris).
- **Contrôle quotidien** (6 h : la veille et les jours encore dans le délai de réponse ; une journée
  de nuit pas encore finie attend) : pour chaque salarié suivi (« Pointage suivi » sur le
  contrat, coché par défaut ; à décocher pour les vacataires) qui a un identifiant ZK et devait
  travailler selon son horaire, déduction faite des congés validés, jours fériés et arrêts déclarés
  (même pas encore validés) : **absence**, **retard**, **départ anticipé**, **pointage manquant**.
  **Garde-fou** : si aucun pointage n'a été importé ce jour-là pour la société, aucune anomalie,
  et une alerte « Aucune donnée des tourniquets » à l'agent de pointage si quelqu'un était attendu
  (close à l'arrivée des pointages). Un congé, un arrêt ou un jour férié saisi après coup recontrôle
  les jours passés concernés : l'anomalie disparaît (et revient si le congé est refusé ou annulé).
  Rien n'est contrôlé avant la date de mise en service (`his_hr.matching_start_date`, posée à
  l'installation) : l'historique d'un lecteur importé d'un coup ne crée pas d'anomalies.
- **Justification.** Le salarié justifie depuis Congés > Mes anomalies de pointage : un motif de la
  liste (configurable, chaque motif dit s'il est payé) et une pièce facultative. L'agent de pointage
  accepte ou refuse (motif du refus obligatoire) ; il peut aussi justifier à la place du salarié,
  même après le délai. La responsable voit les anomalies et le motif de son équipe, **jamais**
  l'explication ni la pièce (loi 18-07).
- **Notifications coupées par défaut** : le premier mois tourne en parallèle de l'Excel. Une fois
  activées (Dossiers RH > Configuration > Réglages, bloc Pointage), salarié et responsable reçoivent une activité avec
  le délai ; sans réponse, l'anomalie devient **injustifiée** ; une justification reçue donne une
  activité à l'agent de pointage (2 jours). Une absence injustifiée (ou refusée)
  n'ouvre pas droit au congé annuel.
- **Heures supplémentaires** (TO-BE 02a, spec `docs/superpowers/specs/2026-12-19-hr-overtime-design.md`).
  Barème « Algeria (to validate) » posé sur tous les contrats ; les heures sont **à approuver**. La
  responsable fait la demande (DHS) pour une personne de son équipe, jamais pour elle-même : date, heure
  de début, heures, **motif de la liste** (Dossiers RH > Configuration > Motifs des heures
  supplémentaires, à remplacer par celle du §2.3 de la politique), contrepartie **payée** ou
  **récupérée** (et, si elle est connue, la date de récupération, après la semaine des heures).
  - **Contrôles bloquants** : 24 h à l'avance, 12 h de travail par jour heures prévues comprises, 8 h
    supplémentaires par semaine (lundi-dimanche, celle de la règle des 40 h), plafond mensuel coupé par
    défaut. Une demande envoyée ne se modifie plus : on en refait une.
  - **La Responsable RH décide** chaque demande (approuver, ou refuser avec un motif). La direction
    décide quand la Responsable RH a fait la demande, ou qu'il s'agit d'elle ou de l'agent de pointage.
    Toujours en attente N heures avant le début (4 h) : la direction est prévenue.
  - **Urgence** : l'ordre de la responsable, saisi le jour même ou après (dans le délai) ; elle vaut
    approbation tout de suite, même au-delà des plafonds (signalé), et la RH la **régularise** le
    lendemain matin. Une urgence refusée garde ses heures (elles ont été faites sur ordre, à confirmer
    par le juridique) : le refus revient à la responsable.
  - **Le salarié est prévenu** à l'approbation (Congés > Mes heures supplémentaires). S'il doit
    récupérer, il **accepte ou refuse** ; refusée, la contrepartie devient payée. Sans compte Odoo, la
    responsable saisit son accord sur papier.
  - **Semaine d'heures supplémentaires** (TO-BE 02b ; Pointage > Semaines d'heures supplémentaires).
    Chaque lundi, les heures de la semaine passée (lundi-dimanche) sont rapprochées des demandes
    **approuvées**. Ce qui les dépasse (15 min de tolérance) est un **écart** : la responsable le
    justifie (avec une explication) ou le rejette sous 48 h ; sans réponse, il passe à la Responsable
    RH. Les heures approuvées mais pas faites ne sont pas un écart. Un pointage manquant reste une
    anomalie de pointage (l'agent corrige la présence, les heures apparaissent ensuite).
  - **La Responsable RH valide les semaines** en une fois (la direction pour elle-même et l'agent de
    pointage). Seule la validation approuve les heures : jusqu'aux heures approuvées (plus l'écart s'il
    est justifié), dans l'ordre des jours ; une ligne à cheval est approuvée pour sa part couverte, le
    reste refusé. Un écart rejeté n'enlève jamais les heures approuvées. Plus personne n'approuve une
    ligne à la main. La décision se rejoue quand le cœur recrée les lignes (présence corrigée) ; un
    mois de paie verrouillé refuse la validation. Réglage : validation automatique des semaines sans
    écart à trancher (coupée par défaut).
  - **Contrepartie** à la validation : les heures des demandes à récupérer **acceptées** par le salarié
    (jours ouvrés) sont prises sur les heures à 150 % et ne sont pas payées ; un écart justifié est
    toujours payé ; un jour de repos ou férié travaillé est payé à son taux **et** crédité en repos
    (art. 36, à valider). La récupération elle-même : TO-BE 02c.
  - **Récupération** (TO-BE 02c ; Pointage > Soldes de récupération). À la validation de la semaine,
    les heures à récupérer deviennent un **crédit** (type « Récupération en repos », en heures) : à
    planifier sous 15 jours, à prendre sous 30 jours. Si la demande portait une date, l'absence est
    posée et validée tout de suite (au plus les heures du jour) ; une date déjà passée revient à la
    responsable. Sinon la responsable (ou la RH) fixe le jour avec le salarié, en une saisie : l'absence
    est validée directement. Le salarié ne la demande jamais lui-même ; il est prévenu la veille.
    Relance de la responsable à J+7 sans date. Au-delà de 30 jours, ou sur demande de la responsable,
    la **direction** décide par écrit : report daté, jour imposé, ou paiement des heures restantes
    (éléments « Récupération non prise » de la feuille du mois, selon l'origine : heures
    supplémentaires ou jour de repos travaillé).
  - **Motif répété** : un même motif dans un même service chaque mois des 3 derniers mois donne une
    alerte à la direction (revoir les effectifs).
  - Rapports : vues tableau croisé et graphique des demandes (service, motif, mois).
- **Changements d'horaire** : un autre horaire pour une personne, ou un échange entre deux
  personnes de son équipe (jamais pour elle-même), sur une ou plusieurs dates, avant ou après coup
  (dans le délai) ; les pointages sont redatés, les présences refaites et les jours déjà contrôlés
  recontrôlés.
- **Compteurs et seuils** : à partir du 8 (justifications tranchées), jours d'absence injustifiée
  et retards non acceptés du mois écoulé ;
  au-delà d'un seuil, une alerte (une par mois et par nature, l'historique reste) pour la
  responsable et l'administration RH. La suite disciplinaire reste humaine. Le 1er décembre, rappel
  à l'administration RH de saisir les jours fériés de l'année suivante.
- **Rôles** : l'agent de pointage reçoit « Présences : gérer toutes les présences » ; la direction
  RH, l'administration des barèmes. Le pointage par le bouton d'Odoo reste coupé : les tourniquets
  sont la seule source.

## Valeurs à valider (Dossiers RH > Configuration > Réglages, bloc Pointage)

| Réglage | Défaut | Source |
|---|---|---|
| Tolérance de retard | 10 min | TO-BE W2-02 Δ3 (à fixer par la RH) |
| Délai de réponse à une anomalie | 2 jours ouvrés | TO-BE W2-02 Δ4 |
| Prévenir salariés et responsables | non | spec § 8 : un mois en parallèle |
| Seuil d'absences injustifiées / de retards par mois | 0 (désactivé) | TO-BE Δ10, Adm. 34 : vides tant que la RH ne les fixe pas |
| Demande au moins N heures avant le début | 24 h | TO-BE 02a Δ2 |
| Journée de travail au plus (heures sup. comprises) | 12 h | TO-BE 02a Δ2 |
| Heures sup. au plus par semaine | 8 h (20 % de 40 h) | TO-BE 02a Δ2, politique |
| Heures sup. au plus par mois | 0 (sans plafond) | lean.md point 1 : 24 h à retirer ou justifier |
| Remonter à la direction une demande non tranchée, N heures avant | 4 h | lean.md point 4 |
| Motif répété : alerte après N mois de suite | 3 | TO-BE 02a Δ7 |
| La responsable traite un écart sous N heures | 48 h | TO-BE 02b Δ2-Δ3 |
| Planifier une récupération sous N jours | 15 | TO-BE 02c Δ2, politique §2.2 |
| Prendre une récupération sous N jours (ensuite la direction) | 30 | TO-BE 02c Δ5, politique |
| Relancer la responsable sans date après N jours | 7 | TO-BE 02c Δ3 |
| Validation automatique des semaines sans écart | non (la RH valide) | lean.md point 6 |
| Barème : 40 h par semaine, +50 % | | Loi 90-11 art. 22 et 31 |
| Barème : jours de repos et fériés ×2, tolérance 15 min | | à fixer par la RH |

## Limites connues

- Le délai des urgences et des changements d'horaire est compté en jours calendaires (celui des
  anomalies en jours ouvrés).
- Une demande d'heures supplémentaires vaut pour une personne ; une semaine validée ne se rouvre pas
  (des heures arrivées après coup au-delà du retenu sont refusées).
- La règle native des 40 h compte la semaine du lundi au dimanche (semaine algérienne : dimanche-
  jeudi) ; un échange d'horaire un jour de repos produit des heures à ×2 à approuver.
- Un réglage mis à 0 (tolérance, délai) revient à sa valeur par défaut (Odoo efface le paramètre).
- Le mode kiosque natif n'est pas désactivé par le module (il exige de toute façon un agent).
- Pas de relance du salarié avant que l'anomalie devienne injustifiée, ni d'escalade des
  justifications en attente : les activités en retard les signalent.
