# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Normalisation du texte pour la liste de mots et les reponses scriptees.

Aucun import d'Odoo : fonctions pures, testees seules.
"""

import re
import unicodedata

# Harakat U+064B..U+0652, alif suscrit U+0670, tatweel U+0640
_AR_MARKS = re.compile("[ً-ْٰـ]")
_AR_FORMS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})
_RUNS = re.compile(r"(.)\1+")
_WORDS = re.compile(r"[^\W_]+")


def _drop_latin_marks(text):
    out = []
    for char in unicodedata.normalize("NFKD", text):
        # seulement les accents latins : les marques arabes sont traitees a part
        if unicodedata.combining(char) and "̀" <= char <= "ͯ":
            continue
        out.append(char)
    return unicodedata.normalize("NFC", "".join(out))


def normalize(text, collapse_runs=False):
    text = _drop_latin_marks((text or "").lower())
    text = _AR_MARKS.sub("", text).translate(_AR_FORMS)
    if collapse_runs:
        text = _RUNS.sub(r"\1", text)
    return text


def tokens(text, collapse_runs=False):
    # les chiffres restent dans les mots : en arabizi 3, 7, 9 sont des lettres
    return _WORDS.findall(normalize(text, collapse_runs))


def ar_variants(token):
    """Le mot, sans le "و" initial, sans l'article "ال", sans les deux."""
    variants = {token}
    stem = token
    if stem.startswith("و") and len(stem) > 3:
        stem = stem[1:]
        variants.add(stem)
    if stem.startswith("ال") and len(stem) > 3:
        variants.add(stem[2:])
    return variants


def has_phrase(haystack, needle):
    size = len(needle)
    if not size:
        return False
    return any(haystack[i : i + size] == needle for i in range(len(haystack) - size + 1))
