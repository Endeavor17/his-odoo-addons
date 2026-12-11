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
