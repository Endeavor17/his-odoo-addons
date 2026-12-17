# Module tiers vendu (OCA)

- Source : https://github.com/OCA/helpdesk, branche `19.0`
- Commit : `5f7f54c167e3fb3b2bf6c19271ab9519643e75f0` (2026-10-06)
- Licence : AGPL-3
- Modifications locales (a garder lors d'une mise a jour) ; tout le reste est d'origine, le
  specifique HIS vit dans `his_helpdesk_identity_bridge` :
  - `i18n/ar.po` ajoute (pages du portail en arabe, 2026-12-15) ;
  - 2026-12-17, renforcement des droits : `/ticket/close` en POST, ticket lu avec les droits de
    l'appelant, etape prise parmi celles de son equipe (`controllers/main.py`, formulaire du
    portail dans `views/helpdesk_ticket_templates.xml`) ; plus d'ecriture publique sur les
    etapes (`security/ir.model.access.csv`).

Pourquoi vendu : le deploiement n'a pas d'etape de build (image `odoo:19.0`
stock, depot monte) ; rien ne peut etre installe par pip.

Mettre a jour : recopier le dossier depuis le nouveau commit OCA, changer le
commit ci-dessus, relancer la suite `his_helpdesk_identity_bridge`.
