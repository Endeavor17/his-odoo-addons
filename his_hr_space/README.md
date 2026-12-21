# his_hr_space : Mon espace et « À traiter »

Première étape de la refonte RH (audit UX du 3 décembre 2026, direction A « Registre » +
l'entrée « à faire » de B). Conception : `docs/superpowers/specs/2026-12-06-hr-redesign-step1-my-space-design.md`.

## Ce que voit chacun

- **Mon espace** (tout salarié), la page de chaque jour (spec
  `docs/superpowers/specs/2026-12-21-my-space-daily-design.md`) : salut et démarches en boutons
  dans le bandeau, puis Aujourd'hui (horaire, congé, jour férié), À traiter, Mes soldes (annuel,
  récupération), Qui est absent dans mon équipe, À venir (30 jours), Annonces RH, Mes documents,
  Mes demandes, Bienvenue (premier contrat de moins de 30 jours) et, pour une responsable, Mon
  équipe (absents du jour, ce qui attend sa décision par genre de tâche).
- **À traiter** : toutes les tâches RH confiées à la personne (congé à approuver, anomalie à
  justifier, avis de mobilité, formation à confirmer, note d'équipe...), échéance la plus
  proche d'abord ; un clic ouvre l'écran où la tâche se fait.

## Comment

- « À traiter » lit les activités (`mail.activity`) de la personne sur les modèles RH listés
  dans `HR_KINDS` (`models/mail_activity.py`), avec un libellé par modèle. Aucune nouvelle
  tâche n'est créée : chaque module RH pose déjà les siennes.
- La note d'équipe vit sur la campagne QVP, que la responsable ne lit pas : le clic ouvre sa
  liste de notes.
- Un salarié ne lit pas `hr.employee` : « Mon espace » est un enregistrement temporaire
  calculé pour la personne connectée, gardé 7 jours (un onglet ouvert le week-end répond encore).
- Une carte, un calcul : la mascotte lit le solde sans payer les autres cartes.
- Ses propres enregistrements (tâches, demandes, documents) sont des listes, cherchées avec ses
  droits. Ce qui concerne d'autres personnes (absents, bienvenue, jours fériés, annonces) est du
  texte échappé construit côté serveur : nom, photo publique, date de retour, jamais le type ni
  le motif d'un congé. Un test lit la page comme le client web (`test_privacy.py`).
- Points d'extension : `_his_upcoming(employee, start, end)` (dates de « À venir », l'évaluation
  annuelle y ajoute ses échéances), les boutons du bandeau par héritage de la vue
  (`div.o_his_space_actions`), les genres de « Mon équipe » = `HR_KINDS`.
- Les annonces RH : les commentaires de personnes RH (ou OdooBot) du canal réglé dans la société
  (« HR Announcements Channel »), lus avec les droits de la personne.

## Style

Direction « Registre » : lignes à filets fins, libellés discrets, un seul bouton plein
(`static/src/his_space.scss`, jetons `--his-*` de his_theme seulement). Pas de capitales ni
d'espacement des lettres (illisibles en arabe). Vérifié rendu en français et en arabe, sur
ordinateur (1440×900) et téléphone (390×844) ; page quotidienne vérifiée à 1840, 1366 et 390 px.

## Limites

- L'icône de l'application est provisoire, en attendant le jeu d'icônes HIS (point de marque
  pour Abdo).
- L'application porte la séquence 1 : un compte sans action d'accueil arrive sur « Mon
  espace » après connexion.
- Les résumés de tâches et les noms de demandes restent dans la langue de leur création
  (texte enregistré par chaque module RH).
- Un nouveau modèle RH qui pose des tâches doit être ajouté à `HR_KINDS`.
