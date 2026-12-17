# his_hr_recruitment — recrutement du personnel et point d'entrée public du site

Spec : `docs/superpowers/specs/2026-11-29-hr-wave1-design.md` (§ 6.4). Plan et arbitrages :
`docs/superpowers/plans/2026-11-30-hr-wave1-pr3-recruitment.md`.

Recrutement du **personnel administratif**. Campus+ et InSite ont été retirés le 2026-12-11
(`docs/decisions/2026-12-11-academic-hr-scope.md`) ; le recrutement des enseignants sera une piste
de `his_hr_academic`.

## Le parcours

1. **Demande de poste** (Dossiers RH > Recrutement > Demandes de poste) : la responsable d'équipe
   décrit le besoin (fiche de poste issue du modèle versionné, logistique, motif). Hors de la
   **fenêtre annuelle** (Dossiers RH > Configuration > Réglages, bloc Recrutement du personnel ; vide = fermée), seules
   les demandes de remplacement ou urgentes passent.
2. Le Recrutement s'entretient avec la demandeuse (notes sur la demande). Le Recrutement et la
   Responsable RH donnent chacun un **avis privé** que seul le directeur lit.
3. **Confrontation au plan d'effectifs** par la Responsable RH : dans le plan, la demande est
   approuvée ; hors plan (ou sans ligne de plan), **le directeur décide par écrit** (recruter,
   formation, mobilité, réorganisation, refus) sous 30 jours, relancé à J-7, escalade à la
   Responsable RH à l'échéance. La décision est envoyée à la demandeuse.
4. Le poste approuvé devient « Recrutement du personnel » ; la demandeuse en devient interviewer.
   Le Recrutement coche « Vivier vérifié » puis **publie** : le poste apparaît dans l'API.
5. **Candidature** (par l'API) : accusé de réception, tâche de tri pour la demandeuse (relance J+2,
   escalade J+4). Un salarié qui postule est repéré (même e-mail) avec son ancienneté, et passe en
   tête de liste.
6. CV **retenu** : le candidat reçoit un lien personnel (`/his/hr/candidate/<jeton>`) pour choisir
   un **créneau d'entretien** publié par la demandeuse et remplir sa fiche. Confirmation, rendez-vous
   d'agenda aux interviewers, rappel la veille. Absence : nouveau lien. CV **rejeté** : refus
   motivé, avec demande d'accord pour garder le CV au vivier (loi 18-07).
7. **Évaluation** : une grille par évaluateur (recruteur, demandeuse) ; la grille du poste (champ
   « Survey » du poste) sinon la grille livrée. Chacun donne son avis après sa propre grille ; rappel
   quotidien dès le lendemain de l'entretien.
8. **Salaire** : le Recrutement saisit le salaire et les conditions, la demandeuse l'horaire. Dans la
   **grille de salaires**, la Responsable RH valide ; hors grille (ou sans grille), le directeur.
9. **Validation** : la personne est rapprochée du référentiel (`_find_or_flag_match`, confirmation
   humaine si doute). Un salarié retenu part en **mobilité interne** (tâche à l'Administration RH),
   jamais en seconde embauche.
10. **Offre** : PDF joint à un e-mail avec le lien personnel ; accepter ou refuser en ligne ; relance
    J+3 ; tâche au Recrutement quand le lien expire. **Accepter crée l'embauche**
    (`his_hr_lifecycle`, dépôt des pièces) et prévient la demandeuse et la Formation de la date
    d'arrivée. Refuser renvoie au candidat suivant.

**Conservation des CV** : un candidat refusé est signalé au Recrutement pour suppression après
6 mois (24 avec accord vivier) — durées **à confirmer par le juriste**, rien n'est supprimé
automatiquement.

Le plan d'effectifs et la grille de salaires sont **livrés vides** : sans eux, toute demande monte au
directeur et toute offre est une exception. C'est voulu (« rien d'approuvé par défaut »).

## Rôles

| Rôle (catalogue) | Ce qu'il fait ici |
|---|---|
| Team Manager | demandes de poste, tri des CV, créneaux, grille d'évaluation, horaire |
| Talent Acquisition | entretien de demande, avis, publication, salaire, offre |
| HR Manager | confrontation au plan, validation dans la grille, plan et grille |
| Executive Director (HR) | décisions hors plan, exceptions de salaire (rien d'autre) |
| HR Administration | mobilité interne, embauche qui suit l'offre |

`Executive Director (HR)` est un rôle **à poser en plus** de `Executive Director` sur le poste de
direction (ce dernier est `noupdate`, on ne peut pas l'étendre sur une base installée). Titulaires
des tâches : Dossiers RH > Configuration > Réglages > « Who receives HR tasks » (Recrutement, Directeur).

## Point d'entrée public `/his/hr/api/v1/`

Indépendant du site actuel (il sera refait). Pas de secret côté navigateur : les défenses sont côté
Odoo, sur le modèle de Campus+. **À régler avant la mise en ligne** : `his_hr.api_allowed_origins`
(vide = tout le monde est accepté).

### `GET /his/hr/api/v1/jobs`

```bash
curl -s https://odoo.example/his/hr/api/v1/jobs -H 'Origin: https://www.his.edu.dz'
```

```json
{"success": true, "jobs": [{"id": 12, "title": "Purchasing Officer", "department": "Finance",
  "description": "<p>...</p>", "location": "HIS Alger", "contract_type": "CDI",
  "closing_date": "2027-01-31",
  "questions": [{"name": "q_licence", "label": "Driving licence?", "type": "boolean"},
                {"name": "q_level", "label": "French level", "type": "selection",
                 "options": [["b2", "B2"], ["c1", "C1"]]}]}]}
```

Les questions sont les **propriétés de candidature** du poste (onglet du poste, types texte,
booléen, entier, décimal, sélection, date). Toutes sont obligatoires.

### `POST /his/hr/api/v1/applications`

```bash
curl -s https://odoo.example/his/hr/api/v1/applications \
  -H 'Origin: https://www.his.edu.dz' -H 'Content-Type: application/json' \
  -d '{"job_id": 12, "name": "Karima Benali", "email": "karima@example.com",
       "phone": "0770 12 34 56",
       "cv": {"filename": "cv.pdf", "content_base64": "JVBERi0xLjQK..."},
       "answers": {"q_licence": true, "q_level": "c1"},
       "pool_consent": false, "source": "his-website"}'
```

| Statut | `error_code` | Quand |
|---|---|---|
| 201 | — | `{"success": true, "message": "Application received."}` : candidature créée, ou déjà reçue (même e-mail, même poste, candidature en cours : rien n'est créé). La réponse est la même dans les deux cas. |
| 400 | `invalid_json` | le corps n'est pas un objet JSON |
| 403 | `origin_not_allowed` | origine hors liste |
| 404 | `job_not_open` | poste inconnu, non publié ou clos |
| 413 | `cv_too_large` | CV au-delà de `his_hr.api_max_cv_mb` (5 Mo) ; corps total limité à 8 Mo |
| 422 | `missing_field`, `invalid_email`, `invalid_answer`, `consent_required`, `invalid_cv` | validation (le CV doit être un vrai PDF, lu sur les octets ; `pool_consent` doit être présent et booléen) |
| 429 | `rate_limited` | plus de 20 appels par adresse ou 3 par e-mail par heure (réglages) |
| 500 | `processing_error` | erreur interne, message générique |

Chaque appel laisse une trace (`his.hr.api.request`, purgée après 30 jours) **avant** validation :
les appels rejetés comptent aussi. L'adresse comptée est `remote_addr` ; derrière un proxy, activer
`proxy_mode` et faire transmettre **`X-Forwarded-Host`** (sans lui Odoo ne résout pas l'adresse
réelle : la limite par adresse est alors suspendue avec un avertissement, celle par e-mail reste).
Le pré-vol CORS est répondu par le contrôleur, avec l'origine autorisée seule.

L'API crée une **candidature seulement** : jamais de fiche personne ni de contact. Le référentiel
n'est touché qu'à la validation du candidat et du salaire.
