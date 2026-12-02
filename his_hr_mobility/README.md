# his_hr_mobility — mobilité interne (promotion, mutation, changement de poste) et Smart Matching

Spec : `docs/superpowers/specs/2026-12-02-hr-wave2-part2-talent-design.md` (§ 6.2, 6.4, 6.6). Plan :
`docs/superpowers/plans/2026-12-02-hr-wave2-part2-pr2-mobility.md` (décisions numérotées).

Une demande de mobilité suit un seul circuit, de la demande à l'application le jour d'effet
(W2-09). Le statut ne change que par les boutons.

- **Demande** (Dossiers RH > Mobility Requests) : promotion, mutation (autre département) ou
  changement de poste. Le salarié la fait pour lui-même, son responsable pour un membre de son
  équipe, Talent pour n'importe qui et à tout moment. Poste visé exigé pour une promotion ou un
  changement de poste (le département suit le poste) ; département exigé pour une mutation (le
  responsable d'accueil suit le département, Talent peut le changer). En dehors de la fenêtre
  de demandes (réglage, vide = toute l'année), le salarié et le responsable sont refusés avec les
  dates de la fenêtre.
- **Étude** : à la soumission, la demande garde une photo du poste, du département et du
  responsable actuels ; Talent a une tâche à 5 jours. L'onglet « Study » donne l'ancienneté
  (depuis le premier contrat) et le score de correspondance avec le poste visé. Sous l'ancienneté
  minimale, Talent ne continue qu'avec un motif écrit.
- **Avis** : « Ask the Managers » demande l'avis du responsable actuel et du responsable
  d'accueil (un seul avis si c'est la même personne ; sans responsable, on passe directement à la
  proposition). Chacun donne un avis favorable ou défavorable, commenté, sous 3 jours ; relance à
  l'échéance, Talent est prévenu le lendemain. Un avis qui ne viendra pas (absence, départ) ne
  bloque pas : « Go On Without the Missing Opinions », avec un motif écrit sur l'avis manquant.
  Un responsable ne voit que la demande et **son** avis. Une fois les avis demandés, le poste,
  le département et le responsable d'accueil sont figés.
- **Proposition** : Talent propose au directeur la date d'effet (après aujourd'hui), le salaire
  (dans la grille du poste, sinon un motif) et une période d'essai éventuelle ; ou refuse.
- **Refus motivé** (Talent à l'étude, ou le directeur à la décision) : le salarié reçoit la
  réponse dans sa langue et une **action de développement** est créée (formation, mentorat,
  coaching, autre ; propriétaire Talent ; une action de formation devient un besoin).
- **Décision** : le directeur approuve sous le délai des demandes de poste (relance avant
  l'échéance, la Responsable RH est prévenue à l'échéance). Une date d'effet déjà passée
  bloque l'approbation : Talent en fixe d'abord une nouvelle.
- **Avenant** : à l'approbation, l'avenant « Contract Amendment: Internal Mobility » part en
  signature (lien ou scan papier, comme la vague 1) et expire la veille de la date d'effet.
  Pas signé à la date d'effet : **rien ne change** ; Talent et la Responsable RH reçoivent une
  tâche (une seule fois) et choisissent une nouvelle date (un nouvel avenant part) ou annulent.
- **Jour d'effet** (tâche planifiée quotidienne), avenant signé : une version du contrat datée
  du jour (poste, département, salaire), le nouveau responsable dans l'organigramme (sans
  responsable d'accueil, ou promu à sa tête : celui du département parent ; jamais l'ancien
  responsable), **les rôles
  du nouveau poste à la place de ceux de l'ancien**, une ligne « Promotion / Transfer / Job
  Change : A → B » au CV, l'avenant signé au dossier (type « Contract Amendment: Internal
  Mobility », RH restreint, visible par le salarié), et un **brouillon de demande de poste**
  (motif « remplacement ») pour l'ancien responsable : à soumettre ou annuler. Si le salarié a
  déjà une version de contrat datée après le jour d'effet, rien n'est appliqué et Talent reçoit
  une tâche (une fois) : corriger les versions, la tâche planifiée réessaie chaque jour.
- **Smart Matching** (Mobility > Internal Suggestions, Talent et Responsable RH seulement) :
  quand une demande de poste est approuvée (ou tranchée « mobilité ») et chaque nuit pour les
  postes du personnel encore ouverts, chaque salarié actif est noté contre les compétences
  exigées du poste (formule de `hr_recruitment_skills` sans le diplôme : chaque niveau compte
  jusqu'au double de l'exigence). Au-dessus du seuil : une suggestion (score, compétences
  présentes et manquantes, ancienneté) et une tâche pour Talent. Jamais pour qui occupe déjà le
  poste ou a déjà une demande ouverte dessus ; une suggestion écartée le reste, une suggestion
  non traitée qui repasse sous le seuil est retirée. Un poste sans
  compétences exigées affiche « Define the position's skills to get suggestions ».
  « Propose » demande d'abord au salarié s'il est intéressé (5 jours) : son responsable n'en
  sait rien tant qu'il n'a pas accepté ; sans réponse, la proposition est annulée.

## Rôles

| Rôle | Droits |
|---|---|
| Talents | Tout le circuit : étude, avis demandés, proposition, refus, nouvelle date, suggestions. |
| Responsable RH | Idem (le rôle implique Talents) ; prévenue des retards. |
| Directeur exécutif (RH) | Lit toutes les demandes et les avis ; approuve ou refuse. |
| Responsable d'équipe | Les demandes qu'il a faites et celles où son avis est demandé (résumé et son avis seulement). |
| Salarié | Ses demandes et la réponse ; jamais les avis, le salaire proposé ni l'étude. |

## Valeurs à valider (Dossiers RH > Configuration > Réglages, bloc « Internal mobility (to validate) »)

| Paramètre | Défaut | Source |
|---|---|---|
| Fenêtre des demandes | vide = toute l'année | Rec. 33 |
| Ancienneté minimale | 12 mois | W2-09 Δ3 |
| Seuil du Smart Matching | 60 % | Rec. 34 « seuil à fixer » ; choix de conception |
| Étude par Talent | 5 jours | choix de conception |
| Avis des responsables | 3 jours | choix de conception |
| Réponse du salarié à une proposition | 5 jours | choix de conception |
| Décision du directeur, relance | paramètres des demandes de poste | `his_hr_recruitment` |

Les délais sont en jours calendaires (la spec parlait de jours ouvrés).

## Mise en route

1. Saisir les compétences exigées des postes (onglet « Skills » du poste) : sans elles, pas de
   suggestion.
2. Vérifier les rôles portés par chaque poste (le changement de poste les applique).
3. Fixer la fenêtre des demandes si la RH la limite à la période d'évaluation.

## Limites connues

- Le texte de l'avenant est provisoire : la RH et le juridique fournissent le leur.
- Une demande à l'état « signé » dont la date est passée sans application (signature papier
  tardive, après l'alerte) attend une nouvelle date de Talent, et le salarié signe le nouvel
  avenant.
- Le fil de discussion de la demande n'est affiché qu'à Talent et au directeur ; les notes
  restent lisibles par appel direct au serveur pour qui lit la demande : n'y écrivez rien de
  confidentiel pour le salarié.
- La période d'essai est indiquée sur l'avenant ; elle n'ouvre pas de revue de fin d'essai.
