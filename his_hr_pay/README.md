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
  pour le mois écoulé (ou au passage suivant si le 1er a été manqué), avec une tâche à l'agent de
  pointage ; « Recalculer » tant qu'elle n'est pas
  verrouillée. Une ligne par salarié et élément :
  - congés validés, comptés dans le mois (jours calendaires pour les types concernés, jours fériés
    exclus ; jours ouvrés de l'horaire sinon ; heures pour la visite médicale) ; un type sans élément
    est signalé, ses jours restent retirés des jours travaillés ;
  - absences acceptées (élément du motif), absences injustifiées ou refusées (en demi-journées) ;
  - minutes de retard et de départ anticipé injustifiées ou refusées ;
  - récupération non prise payée sur décision de la direction (TO-BE 02c), par origine ; une
    récupération prise compte comme travaillée ;
  - heures supplémentaires approuvées et payées, par taux, **moins les heures récupérées en repos**
    (posées à la validation de la semaine, TO-BE 02b ; une règle « à récupérer » n'y va pas) ;
  - jours travaillés = jours ouvrés de l'horaire (jours fériés et hors contrat exclus) − jours ouvrés
    couverts par les congés − absences.
  Salariés concernés : sous contrat dans le mois (sans date de début : sous contrat) et « Sur la
  feuille de paie » (coché par défaut ; à décocher pour les vacataires).
- **Contrôle par exception** : l'onglet « À vérifier » liste les anomalies à justifier ou à
  trancher, les heures supplémentaires à approuver et les semaines d'heures supplémentaires non validées, les congés en attente, les pointages sans
  salarié, les salariés sans horaire, les taux d'heures supplémentaires et les types de congé sans
  élément. Tant qu'il en
  reste, le verrou demande un motif écrit (gardé dans le fil).
- **Verrou** (agent de pointage) : la feuille est recalculée puis figée. Un mois verrouillé refuse
  toute modification faite par une personne sur les congés, présences, heures supplémentaires et
  anomalies de ce mois (prolonger un long arrêt au-delà du mois reste possible) ; seule la direction
  RH le rouvre, avec un motif. Les traitements automatiques ne le modifient pas non plus : les
  pointages arrivés pendant le verrou sont gardés, sans refaire les présences ni recontrôler les
  jours, et les heures supplémentaires gardent leur statut quand Odoo les recalcule ; la
  réouverture reprend tout (présences refaites, jours recontrôlés).
- **Export PC Paie** (paie, feuille verrouillée) : CSV `matricule;period;rubric;quantity;origin_period`
  (format provisoire en attendant le vrai format d'import de PC Paie), gardé sur la feuille avec la
  date et l'auteur. Les mois s'exportent dans l'ordre, une fois chacun : une correction faite après
  coup (mois rouvert, recalculé, reverrouillé) part avec l'export du mois suivant en **rappel**, avec
  son mois d'origine ; tant que le mois rouvert n'est pas reverrouillé, l'export suivant attend.
- **Bulletins** (paie, mois exporté) : une archive ZIP des PDF de PC Paie ; chaque fichier va au
  salarié dont le matricule figure dans son nom, comme document « Bulletin de paie » de son dossier
  (niveau RH restreint : ni le recrutement ni la formation), visible du salarié et de la paie, avec un
  message qui le prévient. Un fichier sans matricule, avec deux, en double pour un salarié, qui n'est
  pas un PDF, ou un fichier caché de macOS, est listé, jamais deviné ; un second envoi remplace le
  bulletin du mois.
- **Départ** : le solde de congé (attributions annuelles valables à la date d'effet − congés pris +
  droit acquis de l'année de référence en cours, à la demi-journée) et les heures supplémentaires
  non récupérées (heures restantes des crédits de récupération, TO-BE 02c ; les heures payées partent
  avec la feuille du mois) sont calculés ;
  la RH peut les corriger (tracé).

## Valeurs à valider

| Valeur | Défaut | Source |
|---|---|---|
| Rubriques PC Paie des éléments | vides | à remplir par la paie |
| Format du fichier d'export | CSV provisoire | spec § 6.5, en attendant le format d'import réel |
| Nom des bulletins | contient le matricule | spec § 6.5, à adapter sur un vrai échantillon |
| Absence en jours | minutes ÷ (heures par jour de l'horaire × 60), à la demi-journée supérieure | plan, règle 3 |
| Motifs de justification | rendez-vous médical, grève des transports, badge oublié : payés ; urgence familiale, autre : non payés | pointage (PR 2), à valider |
| « Sur la feuille de paie » | coché | spec § 6.4 (vacataires hors feuille) |

## Limites connues

- Un congé annuel à cheval sur la date d'effet d'un départ compte en entier dans le solde.
- Une feuille par société et par mois ; pas de feuille partielle pour un salarié parti en cours de mois
  (il y figure pour ses jours sous contrat). L'horaire utilisé est l'horaire actuel du salarié, pas
  celui de chaque jour.
- Un salarié sans compte n'est pas prévenu de son bulletin (il est dans son dossier).
- Les pointages sans salarié n'ont pas de société : ils bloquent le verrou de chaque société.
