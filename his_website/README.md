# HIS Website

Le site public d'Odoo devient l'espace carrières et enseignants de HIS University :
palette HIS (navy du sceau, angles vifs), police Figtree/Readex Pro servie par
`his_theme` (aucune requête vers Google Fonts), en-tête navy avec le logo blanc,
pied de page aux coordonnées officielles, page d'accueil « Teach at HIS ».

- Spécification : `docs/superpowers/specs/2026-12-15-his-website-design.md`.
- Faits repris de https://www.his.edu.dz (lu le 2026-12-14) : adresse, téléphones,
  agrément n° 1951 du 26 novembre 2019, campus de 6 500 m², système LMD, facultés,
  valeurs, réseaux sociaux. Aucune adresse e-mail (à demander au Directeur).
- Le nom et le logo du site sont posés à l'installation seulement (`noupdate`).
- Textes source en anglais, traductions dans `i18n/fr.po` et `i18n/ar.po`.

Photo d'accueil (`static/img/hero*.webp`, recadrage de
`his_hr_academic/static/img/teaching_hero.jpg`) : Vitaly Gariev, sur Unsplash
(https://unsplash.com/photos/LscaHTQsmIY), licence Unsplash.

## Style commun des pages

`static/src/scss/website.scss` s'applique à toutes les pages du site et du portail, sans liste à tenir :
bandeau de titre (`his_website.page_band`), fond clair, cartes blanches, angles vifs.
Une page du portail donne son titre avec `his_page_title` (et `his_page_text`) ; sinon « Mon compte ».
Classes pour les nouvelles pages : `his-card`, `his-row` (`his-row-main`, `his-row-title`, `his-row-sub`),
`his-status` avec `is-done`, `is-todo` ou `is-wait`. Les questionnaires ont leur propre feuille :
`his_hr_lifecycle/static/src/his_survey.scss`.
