# his_hr_space : Mon espace et « À traiter »

Première étape de la refonte RH (audit UX du 3 décembre 2026, direction A « Registre » +
l'entrée « à faire » de B). Conception : `docs/superpowers/specs/2026-12-06-hr-redesign-step1-my-space-design.md`.

## Ce que voit chacun

- **Mon espace** (tout salarié) : solde de congé annuel, ce qu'il a à faire, ses demandes en
  cours, et les démarches qu'il lance (congé, formation, mobilité, documents).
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
  calculé pour la personne connectée, gardé 24 h.

## Style

Direction « Registre » : lignes à filets fins, libellés discrets, un seul bouton plein
(`static/src/his_space.scss`, jetons `--his-*` de his_theme seulement). Pas de capitales ni
d'espacement des lettres (illisibles en arabe). Vérifié rendu en français et en arabe, sur
ordinateur (1440×900) et téléphone (390×844).

## Limites

- L'icône de l'application est provisoire, en attendant le jeu d'icônes HIS (point de marque
  pour Abdo).
- L'application porte la séquence 1 : un compte sans action d'accueil arrive sur « Mon
  espace » après connexion.
- Les résumés de tâches et les noms de demandes restent dans la langue de leur création
  (texte enregistré par chaque module RH).
- Un nouveau modèle RH qui pose des tâches doit être ajouté à `HR_KINDS`.
