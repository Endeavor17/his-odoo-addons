# his_report_templates — modèles LibreOffice des documents imprimés

Spec : `docs/superpowers/specs/2026-12-11-hr-academic-design.md`, section 11. Plan :
`docs/superpowers/plans/2026-12-11-hr-academic.md`, PR 3. Moteur : `report_py3o` (OCA, vendu).

## Ce que le module apporte

- **Écran « Document Templates »** (Paramètres) : une ligne par rapport `py3o`, source du modèle
  (fichier livré / envoyé), qui l'a changé et quand ; boutons Télécharger, Envoyer, Revenir au
  modèle livré. Les PR des processus ajoutent leur propre menu, filtré sur leurs rapports, avec la
  même vue (`his_template_view_list`) et un droit de lecture sur `ir.actions.report` pour leurs
  groupes (Odoo 19 ne le donne qu'aux administrateurs).
- **Groupe de confiance « Template Designer »** (`group_template_designer`) : seul à envoyer ou
  retirer un modèle, et seulement par l'assistant `his.template.upload`. **Groupe sensible** (il
  exécute du code) : jamais par un poste ni par un rôle métier, comme l'administration ; un
  administrateur le donne à la main dans Réglages ▸ Utilisateurs et la revue d'accès le montre en
  dérogation (`hr.job._his_groupes_sensibles`).
- **Contrôles d'envoi** : ODT seulement (zip dont l'entrée `mimetype` vaut
  `application/vnd.oasis.opendocument.text`, avec `content.xml`), 10 Mo au plus ; un .docx est
  refusé avec un message qui explique quoi faire. Un champ `py3o.*` ou une boucle `py3o://` du
  modèle en cours (corps, en-têtes, pieds de page) absent du nouveau fichier est listé dans
  l'assistant, et l'envoi est refusé tant que « Retirer ces champs volontairement » n'est pas coché.
- **Page de contrôle** `report_template_check` (sur un contact, réservée aux designers) : champs
  remplis, arabe lié de droite à gauche, polices installées.

## Sécurité (à ne pas défaire)

- Un modèle py3o exécute ses expressions en **Python non sandboxé**. La ligne d'accès OCA donne
  l'écriture sur `py3o.template` à `base.group_no_one`, **qu'Odoo 19 accorde à tout utilisateur
  interne**. La règle globale `rule_py3o_template_upload_only` interdit toute création,
  modification ou suppression hors de l'assistant (qui écrit en sudo après le contrôle du groupe).
  Elle couvre aussi l'écriture directe de la pièce jointe du modèle. Une règle de ce module
  survit à un `-u report_py3o`, une ACL surchargée non.
- La route OCA `/report/py3o/...` rend en sudo, et **les expressions du modèle lisent donc en
  sudo** (`objects.contract_id.wage` passe outre les règles). `_render_py3o` vérifie que
  l'utilisateur réel est dans les **groupes du rapport** (`group_ids`, sinon tout employé) et lit
  les enregistrements imprimés. Tout rapport qui montre des données sensibles (paie, contrats)
  DOIT porter ses groupes. Un traitement qui imprime pour le compte d'un utilisateur sans ces
  droits (cron, robot) passe par `SUPERUSER_ID`.

## Écrire un modèle

- LibreOffice Writer, fichier **.odt**. Les variables sont des **champs utilisateur**
  (Insertion > Champ > Autres champs > Variables > Champ utilisateur) nommés `py3o.<expression>`,
  par exemple `py3o.objects.name` (`objects` = l'enregistrement imprimé). Un champ de saisie
  portant `py3o.x` s'imprime tel quel. Boucles et conditions : liens `py3o://for="x in y"` dont le
  texte visible égale la cible.
- Un fichier Word (.docx) ne porte aucun champ py3o : l'ouvrir dans Writer, ajouter les champs,
  enregistrer en .odt.
- Polices libres seulement dans le dépôt : Carlito / Caladea / Liberation (clones métriques de
  Calibri / Cambria / Arial), Amiri et Noto Naskh Arabic pour l'arabe. Hacen Liner et Sakkal
  Majalla sont commerciales : sur le serveur seulement, si HIS en a la licence.
- Un champ faux (`py3o.objects.champ_inconnu`) fait échouer l'impression avec un message qui
  nomme le document ; aucune pièce jointe n'est écrite.

## Limites assumées

- Le menu est sous Paramètres (droits d'administration requis) : un designer sans ces droits
  passe par le menu de son processus.
- Le rapport de démonstration OCA « Py3o Demo Report » (utilisateurs) reste, pour garder le code
  vendu intact.
- Pas d'édition dans le navigateur (étudiée le 2026-12-15) : Collabora CODE se déclare « non
  recommandé en production », le seul connecteur Odoo 19 (`CollaboraOnline/collabora_odoo`) n'a
  pas eu de revue de sécurité et écrit les pièces jointes sans les contrôles ci-dessus, OnlyOffice
  convertit l'ODT en OOXML (risque pour les champs py3o), et le staging sert ~16-70 Ko/s vers
  l'extérieur. À revoir si les designers se multiplient : CODE épinglé par digest et un contrôleur
  WOPI à trois points d'entrée dont l'écriture repasse par l'assistant.
