# his_hr_pay — feuille de paie mensuelle, export PC Paie, bulletins, soldes de départ

Spec : `docs/superpowers/specs/2026-12-01-hr-wave2-time-to-pay-design.md` (§ 6.5). Plan :
`docs/superpowers/plans/2026-12-01-hr-wave2-pr3-pay.md` (décisions numérotées).

La paie reste dans PC Paie : ce module prépare, verrouille et exporte les éléments variables du
mois, puis range les bulletins que PC Paie produit.

- **Éléments de paie** (Dossiers RH > Paie > Éléments de paie) : code, libellé, unité (jours,
  heures, minutes) et **rubrique PC Paie, vide tant que la paie ne l'a pas remplie** (l'export la
  réclame). Chaque type de congé et chaque motif de justification pointe vers un élément ; les heures
  supplémentaires vont à l'élément de leur taux (150 %, 200 %).
- **Feuille du mois** (mois calendaire, PC Paie clôt le dernier jour) : créée et calculée le 1er
  pour le mois écoulé, avec une tâche à l'agent de pointage ; « Recalculer » tant qu'elle n'est pas
  verrouillée. Une ligne par salarié et élément :
  - congés validés, comptés dans le mois (jours calendaires pour les types concernés, jours fériés
    exclus ; jours ouvrés de l'horaire sinon ; heures pour la visite médicale) ;
  - absences acceptées (élément du motif), absences injustifiées ou refusées (en demi-journées) ;
  - minutes de retard et de départ anticipé injustifiées ou refusées ;
  - heures supplémentaires approuvées, par taux ;
  - jours travaillés = jours ouvrés de l'horaire (jours fériés et hors contrat exclus) − congés −
    absences.
  Salariés concernés : sous contrat dans le mois et « Sur la feuille de paie » (coché par défaut ; à
  décocher pour les vacataires).
- **Contrôle par exception** : l'onglet « À vérifier » liste les anomalies à justifier ou à
  trancher, les heures supplémentaires à approuver, les congés en attente, les pointages sans
  salarié, les salariés sans horaire, les taux d'heures supplémentaires sans élément. Tant qu'il en
  reste, le verrou demande un motif écrit (gardé dans le fil).
- **Verrou** (agent de pointage) : la feuille est recalculée puis figée. Un mois verrouillé refuse
  toute modification faite par une personne sur les congés, présences, heures supplémentaires et
  anomalies de ce mois ; seule la direction RH le rouvre, avec un motif. Les traitements automatiques
  (import des pointages) passent : leur effet devient un rappel.
- **Export PC Paie** (paie, feuille verrouillée) : CSV `matricule;period;rubric;quantity;origin_period`
  (format provisoire en attendant le vrai format d'import de PC Paie), gardé sur la feuille avec la
  date et l'auteur. Un mois n'est exporté qu'une fois : une correction faite après coup (mois rouvert,
  recalculé, reverrouillé) part avec l'export du mois suivant en **rappel**, avec son mois d'origine.
- **Bulletins** (paie, mois exporté) : une archive ZIP des PDF de PC Paie ; chaque fichier va au
  salarié dont le matricule figure dans son nom, comme document « Bulletin de paie » de son dossier,
  visible de lui seul (et de la paie), avec un message qui le prévient. Un fichier sans matricule, ou
  avec deux, est listé, jamais deviné ; un second envoi remplace le bulletin du mois.
- **Départ** : le solde de congé (attributions annuelles valables à la date d'effet − congés pris +
  droit acquis de l'année de référence en cours, à la demi-journée) et les heures supplémentaires
  non payées (approuvées depuis le dernier mois exporté jusqu'à la date d'effet) sont calculés ;
  la RH peut les corriger (tracé).

## Valeurs à valider

| Valeur | Défaut | Source |
|---|---|---|
| Rubriques PC Paie des éléments | vides | à remplir par la paie |
| Format du fichier d'export | CSV provisoire | spec § 6.5, en attendant le format d'import réel |
| Nom des bulletins | contient le matricule | spec § 6.5, à adapter sur un vrai échantillon |
| Absence en jours | minutes ÷ (heures par jour de l'horaire × 60), à la demi-journée | plan, règle 3 |

## Limites connues

- Un congé annuel à cheval sur la date d'effet d'un départ compte en entier dans le solde.
- Une feuille par société et par mois ; pas de feuille partielle pour un salarié parti en cours de mois
  (il y figure pour ses jours sous contrat).
