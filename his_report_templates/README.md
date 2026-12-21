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
- **Édition dans le navigateur** (Collabora CODE, spec
  `docs/superpowers/specs/2026-12-15-template-editor-design.md`) : **Modifier** ouvre un
  **brouillon** (`his.template.draft`), que rien n'imprime. **Appliquer** repasse par l'assistant
  d'envoi : mêmes contrôles, plus un PDF d'essai sur un enregistrement, refait par le serveur au
  moment d'appliquer. **Abandonner le brouillon** le supprime.
- **Retour arrière** : le modèle remplacé est gardé (`his_template_previous_id`) ; « Rétablir le
  précédent » échange les deux. « Revenir au modèle livré » garde aussi le modèle envoyé.
- **Historique** (`his.template.log`) : envois, applications, retours ; qui, quand, et les champs
  retirés volontairement.
- **Page de contrôle** `report_template_check` (sur un contact, réservée aux designers) : champs
  remplis, arabe lié de droite à gauche, polices installées.

- **Papier à en-tête de la société** (spec `docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md`,
  9.1) : un rapport marqué `his_company_letterhead` remplace, à l'impression (`_convert_single_report`, avant
  LibreOffice), les images de fond des styles de page `lh_first` / `lh_next` du modèle par celles que donne
  `_his_letterhead(record)` (vide ici ; `his_hr_documents` donne celles de la société). Les images sont trouvées
  par le nom du style, pas par le nom du fichier (LibreOffice les renomme à l'enregistrement). L'envoi d'un
  modèle qui a perdu l'une des deux images est refusé pour un rapport marqué. Le brouillon et « Télécharger »
  montrent le modèle tel qu'il est enregistré.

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

- **L'éditeur n'ouvre pas de seconde porte** (`controllers/wopi.py`, trois appels : CheckFileInfo,
  GetFile, PutFile) : jeton signé par Odoo pour un brouillon et un utilisateur, une heure, groupe et
  compte revérifiés à chaque appel ; PutFile n'écrit que le brouillon, jamais `py3o.template`. Le
  jeton voyage dans l'adresse (norme WOPI) : un filtre le masque dans le journal d'Odoo, et le
  proxy ne doit pas journaliser `/his/wopi/` ni l'adresse de Collabora.
- L'essai d'un brouillon passe par `_his_check_print`, avec les droits du designer : qui ne peut pas
  imprimer un document ne peut pas appliquer son brouillon (l'envoi reste possible).

## Mettre en service l'éditeur (par serveur)

1. Un conteneur `collabora/code` **épinglé par digest**, sur son propre sous-domaine, avec
   `aliasgroup1` = l'adresse d'Odoo (le seul hôte accepté). Exemple : dépôt d'infrastructure, `staging/`.
2. Paramètre système `his_report_templates.collabora_url` = l'adresse publique de ce conteneur.
   Vide : pas de bouton Modifier, tout le reste marche. Odoo doit la joindre, et Collabora doit
   joindre `web.base.url`.
3. Mise à jour : changer le digest, redéployer, ouvrir HR-07, comparer l'écran au PDF d'essai. Les
   correctifs de sécurité de CODE n'arrivent que par là : à regarder chaque mois.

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
- Collabora CODE est l'édition de développement, gratuite et sans support ; s'il est arrêté,
  Télécharger / Envoyer continuent de marcher.
- Un brouillon par document, partagé : si un designer l'applique ou l'abandonne pendant qu'un collègue
  y écrit, ce que le collègue n'a pas enregistré est perdu.
- Le filtre du journal ne couvre pas un vidage de threads (`SIGQUIT`, délai dépassé) pris pendant un
  appel WOPI : il imprime l'adresse complète, donc un jeton valable une heure au plus.
- **Alignement en arabe** : le LibreOffice du serveur (24.2) lit « start / end » à l'envers des
  versions récentes dans un paragraphe de droite à gauche. Le brouillon est converti en « left /
  right », que toutes lisent pareil (`prepare_for_editor`). Un modèle **téléchargé** ne l'est pas :
  dans un LibreOffice récent, ses titres arabes paraissent à gauche alors qu'ils s'impriment à droite.
- Polices : Collabora a sa propre Carlito (même mise en page, mesuré le 2026-12-15 sur les six
  modèles académiques) et refuse les Carlito et Caladea d'Ubuntu. Un texte en Caladea ou en Noto
  Naskh peut se couper autrement à l'écran que sur le papier : le PDF d'essai fait foi.
