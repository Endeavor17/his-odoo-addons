# his_hr_gpec — GPEC (emplois et compétences)

Conception : `docs/superpowers/specs/2026-12-20-hr-gpec-design.md`.
Plan : `docs/superpowers/plans/2026-12-20-hr-gpec.md`.

## Fiches de poste (Δ1)

Une fiche par poste, **versionnée** : missions, indicateurs (KPI), périmètre, niveau
d'autonomie, perspectives d'évolution, parcours de développement. Talent écrit et valide
directement. Un responsable (de titulaires du poste, ou du département qui les accueille)
part de la version en vigueur, **propose un changement** avec sa raison ; Talent valide ou
refuse (motif). Chaque version validée reste dans l'historique. Tout le personnel lit la
version en vigueur (Mon espace > Fiches de poste).

## Le circuit annuel

1. **Campagne** (Dossiers RH > Talents > GPEC > Campagnes) : année, évaluation annuelle
   source, trois dates (calibrage, validation, décisions). « Préparer » crée une **revue**
   par salarié dont l'évaluation est validée (partagée ou signée) et une **fiche** par
   département. Placement :
   - l'équipe RH (Talent, Responsable RH) va dans « Équipe RH » ;
   - le responsable d'un département va dans la fiche du département parent, sinon dans
     « Direction » ;
   - sans département : « Sans département ».

   « Équipe RH » et « Direction » sont **conduites par le Directeur** : la RH ne les lit
   pas. Les motivations et le « ne pas renouveler » recommandés dans la partie
   confidentielle de l'évaluation deviennent des actions proposées. Le titulaire du rôle
   Directeur n'est pas dans la campagne. « Lancer » donne une tâche par fiche.
2. **Préparation** (Talent) : potentiel (faible, moyen, fort) ; la **grille performance ×
   potentiel** propose la catégorie (une autre catégorie demande un commentaire) ; écarts de
   compétences calculés (compétence exigée absente ou sous le niveau ; poste sans
   compétence exigée : « inconnu ») ; test de niveau facultatif (questionnaire envoyé, ou
   résultat d'un test en présentiel) ; avis de Talent ; actions proposées (formation,
   coaching, mentorat, mobilité, motivation financière ou morale, non-renouvellement).
3. **Calibrage** : réunion avec le responsable du département (tâche à la date de
   calibrage) ; date et compte rendu sur la fiche.
4. **Validation** (Responsable RH) : la fiche entière d'un clic, ou plusieurs depuis la
   liste ; renvoi au calibrage avec motif. Le tableau GPEC du département est calculé.
5. **Décision** (Directeur) : chaque action approuvée ou rejetée (« Approuver les
   actions restantes »), décisions du département (recrutement, formation, mobilité,
   coaching, réorganisation), puis « Décider ».

## Où vont les décisions

| Décision | Devient |
|---|---|
| Formation (personne) | action de développement (origine GPEC) → besoin de formation ; responsable : Formation RH |
| Coaching, mentorat, autre | action de développement ; responsable : le responsable de la personne |
| Mobilité | action de développement ; responsable : Talent |
| Motivation financière ou morale | tâche à la Responsable RH (au Directeur pour les fiches qu'il conduit) |
| Non-renouvellement | visible sur la revue de contrat (Responsable RH) |
| Recrutement (département) | plan d'effectifs N+1 (cible = max(prévu, titulaires) + N) et tâche au responsable : déposer la demande de poste à l'ouverture de la période |
| Formation (département) | besoin de formation du département (source GPEC) |
| Mobilité, coaching, réorganisation, autre | tâche à Talent (au Directeur pour ses fiches) |

## Qui lit quoi

| Qui | Fiches, tableau | Revues et actions |
|---|---|---|
| Salarié | rien | rien (jamais la sienne) |
| Responsable du département | sa fiche à partir du calibrage ; décisions une fois décidées ; pas le tableau | revues de sa fiche à partir du calibrage, sans l'avis de Talent, le test ni l'évaluation confidentielle ; actions de développement seulement |
| Talent, Responsable RH | tout sauf les fiches du Directeur | idem, jamais la sienne |
| Directeur | tout | tout |

## Tableau GPEC (Δ9)

Par fiche et par poste : effectif, effectif prévu l'an prochain, départs prévus sur
12 mois (départs enregistrés, non-renouvellements, âge de la retraite, réglable :
`his_hr.gpec_retirement_age`, 60 par défaut), écarts de compétences, nombre par catégorie,
demandes de poste ouvertes. Photo figée : recalculée à la validation et à la décision, ou
par « Actualiser le tableau » pour les fiches pas encore décidées.

## Réglages (à valider)

Catégories et grille (Responsable RH) : GPEC > Catégories, GPEC > Grille. Cinq catégories
livrées : Étoile, Haut potentiel, Contributeur solide, À développer, À risque.

## Limites

- Le score d'un test de niveau en ligne s'affiche à la personne en fin de questionnaire
  (comportement d'Odoo) ; il reste hors du CV interne.
- Rien de la GPEC ne va sur le CV interne (lu par tout le personnel).
- Pas de PDF : l'écran et l'export du tableau suffisent.
