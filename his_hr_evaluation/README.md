# his_hr_evaluation — évaluation annuelle

Conception : `docs/superpowers/specs/2026-12-19-hr-annual-evaluation-design.md`.
Plan : `docs/superpowers/plans/2026-12-19-hr-annual-evaluation.md`.

## Le circuit

1. **Campagne** (Dossiers RH > Talents > Évaluations annuelles > Campagnes, rôle Talent) :
   année, période, trois dates limites. « Préparer la liste » crée une évaluation au
   brouillon par salarié actif, ancien d'au moins 3 mois à la fin de la période (date de
   contrat inconnue : retenu), hors période d'essai. La RH annule les personnes à ne pas
   évaluer (comptes de fonction) : une liste re-préparée ne les reprend pas. « Lancer ».
2. **Auto-évaluation** (la salariée) : notes par critère et sur les objectifs de l'an
   dernier, réalisations, difficultés, souhait d'évolution, formations souhaitées.
   Sans compte Odoo, ou date limite passée : l'évaluation passe au responsable.
3. **Évaluation du responsable** : entretien (date), notes, appréciation globale, points
   forts, axes de progrès, objectifs de l'an prochain, recommandations (formation,
   coaching, mentorat, mobilité, autre) et **partie confidentielle** (motivation,
   renouvellement du contrat) que la salariée ne lit jamais.
4. **Avis RH** (Talent) : chaque recommandation retenue ou non, avis dans l'**avis RH**
   (lu par la RH seule). Renvoi possible au responsable, motif dans la partie confidentielle.
5. **Validation** (Responsable RH, ou le Directeur pour l'évaluation de la Responsable
   RH), une par une ou depuis la liste. Chaque recommandation retenue devient une **action
   de développement** (origine « Évaluation annuelle », échéance à 3 mois) : formation →
   Formation RH (et un besoin de formation), mobilité → Talent, le reste → l'évaluateur.
6. **Lecture et signature** : la salariée indique si elle est d'accord, commente et signe
   dans Odoo (PDF gardé sur la fiche). Sans compte, ou sans signature après 10 jours :
   l'administration RH imprime, fait signer, dépose le scan et « Signée sur papier ».
   « Pas d'accord » donne une tâche de suivi à la Responsable RH. Le CV interne reçoit une
   ligne neutre « Évaluation annuelle <année> », **sans note** (il est lu par tout le personnel).

## Qui lit quoi

| Qui | Évaluation | Partie confidentielle | Avis RH |
|---|---|---|---|
| Salariée | la sienne, en auto-évaluation puis une fois partagée | jamais | jamais |
| Évaluateur | à partir de son étape | oui | jamais |
| Talent, Responsable RH, Directeur | toutes sauf la leur | oui, sauf la leur | oui, sauf la leur |
| Administration RH | partagées et terminées, sauf la sienne | jamais | jamais |
| Paie, Formation RH, autres | rien | jamais | jamais |

Les règles portent sur l'évaluation et, à l'identique, sur chacune de ses lignes. Chaque
champ ne s'écrit qu'à son étape et par son acteur (contrôle serveur). L'historique (chatter)
ne porte que des messages neutres : il est lu par la salariée une fois partagée.

## Ailleurs

- La demande de mobilité montre la dernière évaluation (Talent, Directeur) ; la revue de
  contrat aussi, avec la recommandation de renouvellement (Responsable RH seule).
- Les tâches vont dans « À traiter » de Mon espace ; « Mes évaluations » y est au menu.
- Les vues « Par département » et « Par évaluateur » de la campagne comparent les notes
  côte à côte (un évaluateur trop sévère ou trop large se voit).

## Réglages (à valider)

Ancienneté minimale (3 mois) et délai de signature avant de prévenir la RH (10 jours) :
Paramètres > Dossiers RH. Les critères se tiennent dans Évaluations annuelles > Critères.

## Limites

- La GPEC (catégories, calibrage, décisions du Directeur sur la motivation et le
  renouvellement) est le module suivant : elle lira la partie confidentielle.
- Pas d'évaluation à 360°, ni de revue à mi-année.
