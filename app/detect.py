"""Repérage de numéros et de noms de personnes dans les chemins.

Contrairement aux mots-clés, ce sont des formes : n° de sécurité sociale, IBAN, carte bancaire,
SIREN/SIRET, passeport, plaque, date de naissance, e-mail, téléphone, nom de personne.
Les numéros sont vérifiés par leur clé de contrôle quand ils en ont une (clé NIR, modulo 97 de
l'IBAN, formule de Luhn), ce qui écarte la plupart des suites de chiffres prises par hasard.

Le nom de personne s'appuie sur la liste officielle des prénoms (Insee, prénoms donnés au moins
2 000 fois depuis 1900, fichier app/prenoms.txt) : un prénom suivi d'un NOM en majuscules
(« Jean DUPONT »), un NOM suivi d'un prénom (« DUPONT Jean »), un prénom suivi d'un nom
(« Jean Dupont »), ou « M. / Mme / Monsieur / Madame » suivi d'un nom.

Chaque repérage a un niveau de sensibilité et une catégorie RGPD par défaut, modifiables par espace.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

GROUP = "Données personnelles"

_NA = r"(?<![0-9A-Za-z])"   # pas collé à une lettre ou un chiffre
_NZ = r"(?![0-9A-Za-z])"
_ND = r"(?<![0-9])"
_NDZ = r"(?![0-9])"
_L = "A-Za-zÀ-ÖØ-öø-ÿŒœ"    # lettres (latin courant)
_U = "A-ZÀ-ÖØ-ÞŒ"           # majuscules


def _mod97(digits: str) -> int:
    r = 0
    for i in range(0, len(digits), 7):  # par morceaux, sans grands entiers
        r = int(str(r) + digits[i:i + 7]) % 97
    return r


def _nir_ok(s: str) -> bool:
    d = re.sub(r"[ ._-]", "", s).upper()
    if len(d) != 15:
        return False
    body = d[:5] + d[5:7].replace("2A", "19").replace("2B", "18") + d[7:13]
    if not body.isdigit() or not d[13:].isdigit():
        return False
    return 97 - _mod97(body) == int(d[13:])


def _iban_ok(s: str) -> bool:
    d = s.replace(" ", "").upper()
    if not 15 <= len(d) <= 34:
        return False
    moved = d[4:] + d[:4]
    digits = "".join(str(int(ch, 36)) for ch in moved)
    return _mod97(digits) == 1


def _luhn(d: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _card_ok(s: str) -> bool:
    d = re.sub(r"[ .-]", "", s)
    return len(d) == 16 and d[0] in "3456" and _luhn(d)


def _looks_like_date(d: str) -> bool:
    """« 20240314… » : horodatage, pas un numéro d'entreprise."""
    if len(d) < 8 or d[:2] not in ("19", "20"):
        return False
    m, j = int(d[4:6]), int(d[6:8])
    return 1 <= m <= 12 and 1 <= j <= 31


def _siren_ok(s: str) -> bool:
    d = re.sub(r"[^0-9]", "", s)
    if len(d) == 9:
        return _luhn(d) and len(set(d)) > 1
    if len(d) == 14:
        if _looks_like_date(d):
            return False
        return _luhn(d) or (d.startswith("356000000") and sum(map(int, d)) % 5 == 0)  # La Poste
    return False


def _birth_ok(s: str) -> bool:
    m = re.search(r"([0-9]{1,4})[-._ ]([0-9]{1,2})[-._ ]([0-9]{2,4})$", s)
    if not m:
        return False
    a, b, c = m.groups()
    j, mo, y = (int(c), int(b), int(a)) if len(a) == 4 else (int(a), int(b), int(c))
    if y < 100:
        y += 1900
    return 1 <= j <= 31 and 1 <= mo <= 12 and 1900 <= y <= 2030


# ---------------------------------------------------------------- noms de personnes

def _fold(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", w.lower()) if unicodedata.category(c) != "Mn")


# Prénoms qui sont aussi des mots courants dans des noms de fichiers.
_NOT_NAMES = set("""france rose marine olive ange noel victoire iris violette capucine jade perle ambre fleur celeste
constance clemence grace mark max blanche claire desire aime honore harmonie melodie eden lilas reine marin joy
gloria loan sandy prince lune mai avril bill will chance summer sky alpha dolores oceane lou eve""".split())
PRENOMS = frozenset(w for w in (Path(__file__).with_name("prenoms.txt").read_text(encoding="utf-8").split())
                    if w not in _NOT_NAMES)
# Sigles et mots en majuscules qui ne sont pas des noms de famille.
_NOT_SURNAMES = set("""rh cv cdi cdd pdf doc docx xls xlsx ppt pptx txt csv jpg png zip sas sarl sa pv fr drh daf pdg dg
rib tva caf cpam urssaf iban bic mdp ok vf ndf cr ca ce cse chsct ag codir comex it si dsi nb id cni scan copie final
def prov bis ter maj new old todo urgent confidentiel draft brouillon rgpd cnil eu ue usa uk tns pme eti rse dpo
annexe annexes avenant contrat facture devis bilan budget dossier note notes rapport projet version modele fiche
paie salaire test tests demo the and les des une pour avec sans""".split())
_STOP_AFTER = set("""le la les de du des et en au aux un une pour par sur avec sans dans rapport note notes dossier
fiche modele projet version annexe copie scan final document documents fichier fichiers photo photos liste
tableau""".split())
_W = f"[{_U}][{_L}'’]*"
_PAIR = re.compile(f"(?<![{_L}])(?=({_W})[ _.\\-]+({_W}))")
_CIV = re.compile(f"(?<![{_L}])(?:M\\.|Mr\\.?|Mme|Mlle|Monsieur|Madame)[ _.\\-]+({_W})")
_HAS_UP = re.compile(f"[{_U}]").search


def _up(w: str) -> bool:
    letters = re.sub(r"['’]", "", w)
    return len(letters) >= 2 and letters.isupper()


def _cap(w: str) -> bool:
    return len(w) >= 2 and w[0].isupper() and w[1:].replace("'", "").replace("’", "").islower()


def _first(w: str) -> bool:
    return _fold(w) in PRENOMS


def _surname_up(w: str) -> bool:
    return _up(w) and _fold(w) not in _NOT_SURNAMES and not _first(w)


def find_names(path: str, want_spans: bool = True) -> list[tuple[int, int]]:
    if not _HAS_UP(path):
        return []
    spans = []
    for m in _PAIR.finditer(path):
        w1, w2 = m.group(1), m.group(2)
        s, e = m.start(1), m.end(2)
        ok = ((_first(w1) and (_cap(w1) or _up(w1)) and _surname_up(w2))                 # Jean DUPONT
              or (_surname_up(w1) and _cap(w2) and _first(w2))                           # DUPONT Jean
              or (_cap(w1) and _first(w1) and _cap(w2) and len(w2) >= 3                  # Jean Dupont
                  and _fold(w2) not in _STOP_AFTER and _fold(w2) not in _NOT_SURNAMES))
        if ok:
            spans.append((s, e))
            if not want_spans:
                return spans
    for m in _CIV.finditer(path):
        w = m.group(1)
        if (_cap(w) or _up(w)) and len(w) >= 3 and _fold(w) not in _STOP_AFTER | _NOT_SURNAMES:
            spans.append(m.span())
            if not want_spans:
                return spans
    return spans


# ---------------------------------------------------------------- catalogue

# id : libellé, couleur Excel, expression (ou fonction de recherche), vérification, données personnelles ?,
#      niveau et catégorie par défaut, description
DETECTORS: dict[str, dict] = {
    "nir": dict(label="N° sécurité sociale", color="#FFC7CE", level="eleve", cat="identite",
                pattern=_NA + r"[12][ ._-]?[0-9]{2}[ ._-]?(?:0[1-9]|1[0-2]|[2-9][0-9])[ ._-]?(?:[0-9]{2}|2[ABab])[ ._-]?[0-9]{3}[ ._-]?[0-9]{3}[ ._-]?[0-9]{2}" + _NZ,
                check=_nir_ok, description="15 chiffres dont la clé de contrôle est juste, par ex. 1 85 05 78 006 084 91."),
    "iban": dict(label="N° IBAN", color="#FFC7CE", level="eleve", cat="financiere",
                 pattern=_NA + r"[A-Za-z]{2}[0-9]{2}(?: ?[0-9A-Za-z]{4}){2,7}(?: ?[0-9A-Za-z]{1,3})?" + _NZ, check=_iban_ok,
                 description="IBAN dont le contrôle modulo 97 est juste, par ex. FR76 3000 6000 0112 3456 7890 189."),
    "carte": dict(label="N° carte bancaire", color="#FFC7CE", level="eleve", cat="financiere",
                  pattern=_ND + r"(?:[0-9]{4}[ .-]?){3}[0-9]{4}" + _NDZ, check=_card_ok,
                  description="16 chiffres commençant par 3 à 6, validés par la formule de Luhn."),
    "passeport": dict(label="N° passeport", color="#FFC7CE", level="eleve", cat="identite",
                      pattern=r"(?<![0-9A-Za-z])[0-9]{2}[A-Z]{2}[0-9]{5}(?![0-9A-Za-z])", check=None,
                      description="Format français : 2 chiffres, 2 lettres majuscules, 5 chiffres (ex. 12AB34567)."),
    "naissance": dict(label="Date de naissance", color="#FCE4D6", level="moyen", cat="identite",
                      pattern=r"(?i:(?<![a-z])(?:n[ée]e?|naissance|ddn|dob)[ _.:-]*(?:le[ _.-]*)?)"
                              r"(?:[0-9]{1,2}[-._ ][0-9]{1,2}[-._ ](?:19|20)?[0-9]{2}|(?:19|20)[0-9]{2}[-._ ][0-9]{1,2}[-._ ][0-9]{1,2})" + _NDZ,
                      check=_birth_ok, description="Une date précédée de « né le », « née », « naissance » ou « DDN »."),
    "nom": dict(label="Nom de personne", color="#FCE4D6", level="moyen", cat="ordinaire", finder=find_names,
                description="Prénom de la liste Insee suivi d'un nom (« Jean DUPONT », « DUPONT Jean », "
                            "« Jean Dupont ») ou « M. / Mme » suivi d'un nom."),
    "email": dict(label="Adresse e-mail", color="#FCE4D6", level="faible", cat="ordinaire",
                  pattern=r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", check=None,
                  description="Forme nom@domaine.fr."),
    "tel": dict(label="N° téléphone", color="#FCE4D6", level="faible", cat="ordinaire",
                pattern=_ND + r"(?:(?:\+|00)33[ .-]?[1-9]|0[1-9])(?:[ .-]?[0-9]{2}){4}" + _NDZ, check=None,
                description="Numéro français à 10 chiffres (01 à 09) ou +33."),
    "plaque": dict(label="Plaque d'immatriculation", color="#FCE4D6", level="faible", cat="ordinaire",
                   pattern=r"(?<![0-9A-Za-z])[A-HJ-NP-TV-Z]{2}[- ][0-9]{3}[- ][A-HJ-NP-TV-Z]{2}(?![0-9A-Za-z])", check=None,
                   description="Format actuel AB-123-CD (tirets ou espaces)."),
    "siren": dict(label="N° SIREN / SIRET", color="#DDEBF7", level="", cat="", personal=False,
                  pattern=r"(?i:(?:siren|siret|rcs)[ _.:-]*)[0-9]{3} ?[0-9]{3} ?[0-9]{3}(?: ?[0-9]{5})?" + _NDZ
                          + r"|" + _ND + r"[0-9]{3} [0-9]{3} [0-9]{3}(?: [0-9]{5})?" + _NDZ
                          + r"|" + _ND + r"[0-9]{14}" + _NDZ,
                  check=_siren_ok, description="Numéro d'entreprise (9 ou 14 chiffres, formule de Luhn), précédé de "
                                               "« SIREN » ou écrit par groupes de 3. Ce n'est pas une donnée personnelle."),
}
for _d in DETECTORS.values():
    _d.setdefault("personal", True)
    _d.setdefault("check", None)
    _d.setdefault("pattern", "")

DEFAULT_ON = ["nir", "iban", "carte", "passeport", "nom"]  # e-mail, téléphone… : souvent légitimes dans un nom
LABELS = {k: v["label"] for k, v in DETECTORS.items()}
PERSONAL_LABELS = [v["label"] for v in DETECTORS.values() if v["personal"]]
_DIGIT = re.compile(r"[0-9]").search
_COMPILED = {k: (v["label"], v["color"], re.compile(v["pattern"]) if v["pattern"] else None, v["check"],
                 v.get("finder"), k) for k, v in DETECTORS.items()}


def catalog() -> list[dict]:
    from .i18n import tr
    return [{"id": k, "label": tr(v["label"]), "fr": v["label"], "color": v["color"], "description": tr(v["description"]),
             "default": k in DEFAULT_ON, "level": v["level"], "cat": v["cat"], "personal": v["personal"]}
            for k, v in DETECTORS.items()]


class Detector:
    def __init__(self, ids: list[str] | None):
        self.rules = [_COMPILED[i] for i in DETECTORS if i in (ids or [])]

    def __bool__(self) -> bool:
        return bool(self.rules)

    def find(self, path: str, want_spans: bool = True) -> list[tuple[str, str, list[tuple[int, int]]]]:
        """[(libellé, couleur, positions)] pour chaque repérage qui trouve quelque chose."""
        out = []
        has_digit = _DIGIT(path) is not None
        has_at = "@" in path
        for label, color, rx, check, finder, did in self.rules:
            if finder is not None:
                spans = finder(path, want_spans)
            else:
                if did == "email":
                    if not has_at:
                        continue
                elif not has_digit:
                    continue
                spans = []
                for m in rx.finditer(path):
                    if check is None or check(m.group()):
                        spans.append(m.span())
                        if not want_spans:
                            break
            if spans:
                out.append((label, color, spans))
        return out
