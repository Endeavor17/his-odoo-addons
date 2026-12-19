# Relais des tourniquets : ZKBioSecurity → Odoo

Spec : `docs/superpowers/specs/2026-12-19-hr-overtime-design.md` (§ 5.0).

Les tourniquets sont gérés par **ZKBioSecurity**, sur le réseau du campus ; Odoo est dans le nuage et ne
peut pas l'atteindre. Ce script tourne **sur le serveur ZKBioSecurity**, lit les passages des tourniquets
dans sa base (compte en lecture seule) et les envoie à Odoo par l'import qui existe déjà
(`his.hr.punch.his_import_rows`, celui de « Importer les pointages »). Le trafic ne fait que sortir du
campus : rien n'est ouvert sur Internet, et le relais ne peut rien changer aux portes.

- Toutes les 15 minutes, il renvoie les **3 derniers jours** : Odoo ignore les doublons, donc un passage
  manqué (serveur éteint, réseau coupé) se rattrape tout seul. Pas de fichier d'état.
- Une ligne de journal par passage (`zk_relay.log`, tournant) ; code de sortie 1 en cas d'erreur. Si rien
  n'arrive pendant une journée, Odoo prévient déjà l'agent de pointage (« Aucune donnée des tourniquets »).
- Python 3 seul (bibliothèque standard) + le client `psql` livré avec ZKBioSecurity.

## Avant la mise en service : à vérifier sur le serveur

L'API de ZKBioSecurity n'est pas disponible sur cette installation (pas de client « API » dans Client
Register) : on lit la base. Ce qui suit n'a pas encore pu être vu, faute d'accès administrateur au serveur :

1. Système (Windows ?) et moteur de base (PostgreSQL livré par défaut, port 5442 en local).
2. La table des passages et ses colonnes (attendu : `acc_transaction` avec `pin`, `event_time`,
   `reader_name` / `dev_alias`, `event_no`, un état entrée/sortie) : adapter `query` dans la config.
3. Les codes d'un passage **valide** (`event_no = 0` attendu) : pas les alarmes ni les badges refusés.
4. Ce que vaut `pin` et son lien avec le personnel HIS : c'est l'« identifiant ZK » à saisir sur chaque
   fiche salarié (onglet RH, « Tourniquets »).
5. Si la RH utilise le module Présence de ZKBioSecurity, ses enregistrements peuvent être une meilleure
   source.

## Installation

1. Sur le serveur, un rôle de base en lecture seule :
   `CREATE ROLE zk_relay LOGIN PASSWORD '…'; GRANT SELECT ON acc_transaction TO zk_relay;`
2. Dans Odoo, un compte de **service** avec le rôle « Flux des tourniquets » (il crée des pointages, rien
   d'autre) et une clé d'API.
3. Copier `zk_relay.py` et `zk_relay.example.ini` (renommé `zk_relay.ini`, rempli) dans un dossier lisible
   par le seul compte de la tâche.
4. `python zk_relay.py --config zk_relay.ini --dry-run` : affiche le nombre de passages et les 5 premiers,
   n'envoie rien. Vérifier badges, lecteurs et sens.
5. Tâche planifiée toutes les 15 minutes : `python zk_relay.py --config zk_relay.ini`.

**Cible :** la prod quand elle sera en ligne. Pas de vrais passages vers le staging sans l'accord de
l'utilisateur (le staging mélange de vrais noms et des comptes fictifs).

## Identifiants ZK des salariés

Avant d'allumer le relais, la RH remplit l'identifiant ZK de chaque salarié suivi. Aide ponctuelle : exporter
la liste des personnes de ZKBioSecurity (badge, nom), proposer les correspondances par nom, la RH vérifie et
charge. Un badge inconnu n'est pas perdu : le pointage est gardé (filtre « Sans salarié ») et rattaché dès que
l'identifiant est saisi.

## Tests

`python -m unittest discover -s tools/zk_relay -p "test_*.py"` (lancés par la CI, job lint).
