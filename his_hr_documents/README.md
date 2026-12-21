# his_hr_documents — documents administratifs RH

Spec : `docs/superpowers/specs/2026-12-21-hr-admin-documents-design.md` (la section 9 l'emporte). Plan PR 1 :
`docs/superpowers/plans/2026-12-21-hr-admin-documents-pr1.md`.

## PR 1 (socle)

- **Identité des sociétés pour les documents** (Paramètres ▸ Sociétés ▸ onglet « HR Documents », RH
  administrative et administrateurs) : code HIS / HTC / IRA (unique, imprimé dans les numéros), raison sociale
  et adresse en français, numéro employeur, mot arabe pour le salarié (HIS « العامل », HTC et IRA « الموظف »,
  modifiable), images du papier à en-tête (première page, pages suivantes). Le nom et l'adresse en arabe sont les
  champs `his_name_ar` / `his_address_ar` de `his_hr_base` (déjà remplis pour les contrats académiques).
- **Papier à en-tête par société** : un rapport py3o marqué `his_company_letterhead` (moteur dans
  `his_report_templates`) s'imprime sur le papier de la société de l'enregistrement : l'image envoyée sur la
  société, sinon celle livrée pour son code (`static/letterhead/{his,htc,ira}_{first,next}.jpg`), sinon celle du
  modèle. Société de l'enregistrement : `_his_doc_company()` s'il existe (modèles RH des PR suivantes), sinon
  `company_id`, sinon la société courante. Les rapports académiques HR-03 à HR-07 et le tableau de paie sont
  marqués : IRA et HTC impriment désormais sur leur propre papier.
- **HIS livre le papier des modèles académiques** (en-tête complet en première page, sceau seul ensuite) : les
  documents HIS s'impriment comme avant. HTC et IRA livrent une découpe des formulaires RH (bandeaux du haut et du
  bas, corps blanchi ; le filigrane du corps est perdu, voir « Limites »), identique sur toutes les pages.
- **Registre** : un par société, sans trou, repart chaque année : `N° 0001/RH/<CODE>/<ANNEE>`. Créé quand le code
  est choisi. `company._his_doc_next_ref(date)` prend le numéro suivant ; à appeler dans l'action métier
  (validation, génération), jamais à l'impression.
- **Écran des modèles** : Dossiers RH ▸ Configuration ▸ Document Templates (RH administrative en lecture ; seul le
  groupe Template Designer remplace un modèle).
- **Installation** : la société principale reçoit les valeurs HIS des formulaires si son code est vide.

## À faire par l'administrateur (HTC, IRA)

Le module ne devine pas quelle société est laquelle. Sur chaque société, onglet « HR Documents » :

| Code | Raison sociale | Adresse | Numéro employeur |
|---|---|---|---|
| HTC | SARL HIS TRAINING CENTER (nom complet : voir le formulaire RH) | voir le formulaire RH | 16 468 747 39 |
| IRA | SARL IRA | Hai Abila lot 02 RDC Bordj El Kiffan | 16 443 779 43 |

## Limites assumées

- Changer le code d'une société garde son registre (le suffixe suit le code) : donner à une société le code
  qu'une autre a quitté recommence ses numéros à 0001.
- Le papier IRA (et HTC) des formulaires porte un filigrane dans le corps que la découpe perd : la RH doit fournir
  des fichiers de papier à en-tête vierges par société (à envoyer sur la société).
- Un Template Designer qui n'est pas RH administrative ne voit pas ce menu : il passe par Paramètres ▸ Document
  Templates.
