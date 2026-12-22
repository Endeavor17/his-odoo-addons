# his_hr_academic — RH académique (enseignants, du CV à l'attestation)

Spec : `docs/superpowers/specs/2026-12-11-hr-academic-design.md`. Plan :
`docs/superpowers/plans/2026-12-11-hr-academic.md`. Décisions :
`docs/decisions/2026-12-11-academic-hr-scope.md`.

## Ce que le socle (PR 2) apporte

- **Groupes** sous la rubrique « HIS » : Affaires professorales (`group_acad_hr`), Responsable
  pédagogique (`group_acad_pedagogy`), Directeur pédagogique (`group_acad_director`), Qualité
  (`group_acad_quality`, rapports de stage et remarques), Responsable PFE (`group_acad_pfe`, projets, mémoires et
  jurys), validation des offres (`group_acad_validator`, incompatible avec les Affaires professorales), équipe Campus+ (`group_acad_campus`), et le compte de service n8n
  (`group_acad_integration`, aucun écran). Indépendants : aucun n'implique un autre.
- **Rôles par poste** (`data/his_acad_roles.xml`), livrés par ce module et non par
  `his_role_catalogue` : le catalogue n'a pas à dépendre d'un module pas encore installé.
- **Menu** « Academic HR » : catalogue académique (semestres, spécialités, groupes, modules),
  modifiable par les Affaires professorales et les responsables pédagogiques.

Les cinq processus arrivent un par PR (spec section 16).

## Page de candidature

Le formulaire (lien personnel et `/jobs`) demande le rang, le diplôme le plus élevé et les
heures par semaine : ce sur quoi les Affaires professorales trient. La liste des modules vient
du catalogue, à jour à chaque import du Registrar. Design :
`docs/superpowers/specs/2026-12-13-teacher-application-intake-design.md`.

Depuis la v2 (formulaire Google des enseignants du printemps 2027, design
`docs/superpowers/specs/2026-12-20-acad-application-form-v2-design.md`) : nom en arabe,
université d'origine (108 établissements de `data/his_acad_university_data.xml`, ou « autre »),
spécialité exacte, années d'enseignement ; trois modules au plus, chacun avec quatre questions
(déjà enseigné, dans la spécialité, langue, années) ; « je ne peux pas encore le dire » pour
les heures et les jours ; partie Campus+ facultative, montrée seulement si un module du
catalogue a un cours digital ou inversé. Le sondage de renouvellement pose les mêmes questions
par module. L'import du vivier (W6) garde ses six vœux et laisse ces champs vides.

Photo de l'en-tête (`static/img/teaching_hero.jpg`) : Vitaly Gariev, sur Unsplash
(https://unsplash.com/photos/LscaHTQsmIY), licence Unsplash (usage commercial libre, sans
attribution obligatoire). Logo : copie de `his_theme/static/img/his_logo_white.png`, ce module
ne dépendant pas de `his_theme`.
