# his_hr_academic — RH académique (enseignants, du CV à l'attestation)

Spec : `docs/superpowers/specs/2026-12-11-hr-academic-design.md`. Plan :
`docs/superpowers/plans/2026-12-11-hr-academic.md`. Décisions :
`docs/decisions/2026-12-11-academic-hr-scope.md`.

## Ce que le socle (PR 2) apporte

- **Groupes** sous la rubrique « HIS » : Affaires professorales (`group_acad_hr`), Responsable
  pédagogique (`group_acad_pedagogy`), Directeur pédagogique (`group_acad_director`), Qualité
  (`group_acad_quality`), équipe Campus+ (`group_acad_campus`), et le compte de service n8n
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

Photo de l'en-tête (`static/img/teaching_hero.jpg`) : Vitaly Gariev, sur Unsplash
(https://unsplash.com/photos/LscaHTQsmIY), licence Unsplash (usage commercial libre, sans
attribution obligatoire). Logo : copie de `his_theme/static/img/his_logo_white.png`, ce module
ne dépendant pas de `his_theme`.
