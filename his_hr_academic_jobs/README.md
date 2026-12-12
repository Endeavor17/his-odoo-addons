# his_hr_academic_jobs — appels d'enseignants sur le site (/jobs)

Plan : `docs/superpowers/plans/2026-12-11-hr-academic.md`, Task 4.7 et ruling R4-1.

- Un appel académique (`hr.job.his_academic`) publié sur `/jobs` montre, au lieu du formulaire
  standard, le formulaire académique de `his_hr_academic` (département, modules souhaités,
  disponibilités, langues, consentement) avec nom, e-mail et CV (PDF ou .docx, 5 Mo au plus,
  vérifiés par leur signature). Les offres du personnel gardent la page standard.
- L'envoi crée une candidature « Dans la base des CV » sans lien par e-mail (le formulaire est
  déjà rempli) et joint le CV. Rien n'est créé si une réponse manque.
- reCAPTCHA v3 : formulaire `data-captcha="his_acad_apply"`, vérifié côté serveur. Sans clé
  configurée (Paramètres > reCAPTCHA), la vérification est inactive, comme partout dans Odoo.
- Module à part pour que `his_hr_academic` ne tire jamais `website` : l'installer sur le staging
  demande l'accord du Directeur (`odoo-upgrade his_hr_academic_jobs --install`).
