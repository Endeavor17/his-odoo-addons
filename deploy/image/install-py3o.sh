#!/bin/bash
# Environnement des documents LibreOffice (report_py3o) : LibreOffice sans
# interface, polices libres (Latin : Carlito/Caladea/Liberation = clones
# metriques de Calibri/Cambria/Arial ; arabe : Amiri, Noto Naskh Arabic) et les
# bibliotheques py3o, versions figees. python3-packaging : sans lui, Odoo ne
# sait pas lire la dependance « py3o.template » du manifeste (nom avec un point).
# Lance en root par le Dockerfile ET par le job de tests de la CI (meme image
# de base), pour que les tests tournent sur l'environnement deploye.
# Les polices commerciales (Hacen Liner, Sakkal Majalla) n'entrent jamais dans
# le depot : si HIS en a la licence, elles s'ajoutent sur le serveur.
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    libreoffice-writer-nogui \
    fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation2 \
    fonts-noto-core fonts-hosny-amiri \
    python3-packaging
rm -rf /var/lib/apt/lists/*

# --no-deps + liste complete : pip ne doit jamais remplacer une bibliotheque
# Python installee par apt pour Odoo (lxml, babel, six...).
pip install --no-cache-dir --no-deps --break-system-packages \
    py3o.template==0.10.0 py3o.formats==0.3 Genshi==0.7.12 pyjon.utils==0.7

soffice --version
python3 -c "import py3o.template, py3o.formats"
