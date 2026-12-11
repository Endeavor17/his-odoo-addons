# Module tiers vendu (OCA)

- Source : https://github.com/OCA/reporting-engine, branche `19.0`, dossier `report_py3o`
- Commit : `8f62a3d52835a88cdb0256660dcd916a7662fe99` (2026-12-10), version 19.0.1.0.1
- Licence : AGPL-3
- Modifications locales : **aucune**. Tout le specifique HIS vit dans
  `his_report_templates` (groupe de confiance, ecran des modeles, controles d'envoi).

Pourquoi vendu : `report_py3o` n'est pas dans l'image Odoo officielle. Son
environnement (LibreOffice, polices libres, `py3o.template`, `py3o.formats`)
est installe dans l'image par `deploy/image/install-py3o.sh`, que le job de
tests de la CI rejoue.

Securite : un modele py3o execute ses expressions en Python NON sandboxe
(Genshi). La ligne OCA `access_py3o_template_admin` donne l'ecriture sur
`py3o.template` a `base.group_no_one`, qu'Odoo 19 accorde a TOUT utilisateur
interne (implique par `base.group_user`). `his_report_templates` referme ce
trou par une regle globale (aucune creation/modification/suppression hors de
l'assistant d'envoi, reserve au groupe « Template Designer ») : ne jamais
installer `report_py3o` sans `his_report_templates`.

Mettre a jour : recopier le dossier depuis le nouveau commit OCA, changer le
commit ci-dessus, relancer les suites `report_py3o` et `his_report_templates`.
