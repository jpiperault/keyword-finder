"""Moteur de détection : la logique de la macro HighlightKeywords, en plus robuste.

Règles (identiques à la macro, sauf mention) :
- une ligne est EXCLUE dès que son chemin contient un mot-clé négatif (l'exclusion l'emporte) ;
- sinon elle est DÉTECTÉE si elle contient au moins un mot-clé positif ;
- la couleur de la ligne est celle du premier mot-clé positif trouvé, dans l'ordre de la liste.
Améliorations : tous les mots-clés trouvés sont listés (la macro ne gardait que le premier),
toutes leurs occurrences sont repérées, et les séparateurs / \\ _ - . valent un espace
(« mot_de_passe » est trouvé par « mot de passe »).

Variantes (réglage de l'espace, désactivé par défaut dans « Mon espace ») :
- pluriels : « salaire » en mode « mot entier » trouve aussi « salaires » (s, x, es) ;
- mots collés : un mot qui commence après une majuscule (« BulletinPaie »), un chiffre
  (« 2024paie »), ou juste après un autre mot-clé (« bulletinpaie ») compte comme un début de mot ;
- abréviations courantes : « bulletin » trouve « bull. », « curriculum vitae » trouve « CV »…
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

MODES = ("debut", "mot", "contient")
MODE_LABELS = {
    "debut": "Début de mot",
    "mot": "Mot entier",
    "contient": "N'importe où",
}
_SEPARATORS = "/\\_-."


def _accent_table() -> dict[int, str]:
    """Table lettre accentuée -> lettre de base, pour toutes les lettres latines."""
    table = {}
    for cp in range(0xC0, 0x2FF):
        ch = chr(cp)
        base = unicodedata.normalize("NFD", ch)[0]
        if base != ch and base.isascii():
            table[cp] = base
    return table


_SEP_TABLE = str.maketrans({c: " " for c in _SEPARATORS})
_ACCENT_TABLE = {**_SEP_TABLE, **_accent_table()}
_ASCII_TABLE = bytes.maketrans(_SEPARATORS.encode(), b" " * len(_SEPARATORS))


def fold(text: str, ignore_accents: bool = True) -> str:
    """Met en minuscules, transforme les séparateurs en espaces et (option) retire les accents.

    La longueur est conservée : une position dans le texte replié est aussi
    une position dans le texte d'origine, ce qui sert au surlignage.
    Tout passe par str.lower/str.translate (code C), environ 30 fois plus rapide
    qu'une boucle caractère par caractère.
    """
    if text.isascii():  # cas le plus courant : traduction octet par octet, la plus rapide
        return text.lower().encode().translate(_ASCII_TABLE).decode()
    low = text.lower()
    if len(low) != len(text):  # rares caractères dont la minuscule change de longueur (İ…)
        low = "".join((c.lower() or c)[0] for c in text)
    return low.translate(_ACCENT_TABLE if ignore_accents else _SEP_TABLE)


# Abréviations courantes (forme repliée : minuscules, sans accents). Cherchées en mot entier,
# avec ou sans point final, quand les variantes sont activées.
ABBREVIATIONS: dict[str, tuple[str, ...]] = {
    "bulletin": ("bull", "bul"), "bulletin de paie": ("bdp",), "bulletin de salaire": ("bds",),
    "fiche de paie": ("fdp",), "attestation": ("attest", "att"), "certificat": ("certif",),
    "contrat a duree indeterminee": ("cdi",), "contrat a duree determinee": ("cdd",),
    "curriculum vitae": ("cv",), "ressources humaines": ("rh", "grh"), "mot de passe": ("mdp", "pwd"),
    "password": ("pwd", "passwd"), "note de frais": ("ndf",), "declaration": ("decl",),
    "facture": ("fact",), "confidentiel": ("confid",), "comptabilite": ("compta",),
    "releve d'identite bancaire": ("rib",), "arret de travail": ("adt",), "accident du travail": ("at",),
    "entretien annuel": ("eae",), "entretien professionnel": ("ep",), "proces verbal": ("pv",),
    "proces-verbal": ("pv",), "rupture conventionnelle": ("rc",), "carte nationale d'identite": ("cni",),
    "carte d'identite": ("cni",), "numero de securite sociale": ("nir", "nss"), "securite sociale": ("secu",),
    "medecine du travail": ("mdt",), "compte rendu": ("cr",), "administratif": ("admin",),
    "personnel": ("perso",), "salaire": ("sal",), "remuneration": ("remu",),
}


@dataclass
class Keyword:
    term: str
    mode: str = "debut"
    color: str = "#FFFF00"
    group: str = ""
    level: str = ""   # sensibilité : faible | moyen | eleve ('' = non classé)
    cat: str = ""     # catégorie RGPD

    def norm(self, ignore_accents: bool) -> str:
        return re.sub(r"\s+", " ", fold(self.term.strip(), ignore_accents)).strip()

    def pattern(self, ignore_accents: bool, variants: bool = False) -> tuple[str, re.Pattern] | None:
        norm = self.norm(ignore_accents)
        if not norm:
            return None
        body = re.escape(norm).replace(r"\ ", " ")
        if self.mode == "contient":
            rx = body
        elif self.mode == "mot":
            plural = "(?:s|x|es)?" if variants and norm[-1:].isalpha() else ""
            rx = r"(?<![^\W_])" + body + plural + r"(?![^\W_])"
        else:  # debut
            rx = r"(?<![^\W_])" + body
        return norm, re.compile(rx)

    def loose(self, ignore_accents: bool) -> re.Pattern | None:
        """Même mot sans exiger de début de mot (pour les mots collés) ; le début est vérifié à part."""
        norm = self.norm(ignore_accents)
        if not norm or self.mode == "contient":
            return None
        body = re.escape(norm).replace(r"\ ", " ")
        if self.mode == "mot":
            body += "(?:s|x|es)?" if norm[-1:].isalpha() else ""
        return re.compile(body)


def soft_bounds(path: str) -> set[int]:
    """Positions où un mot collé commence : minuscule→Majuscule (« bulletinPaie »), « RHPaie »,
    lettre↔chiffre (« paie2024 »)."""
    out = set()
    prev = ""
    for i, ch in enumerate(path):
        if i and prev.isalnum() and ch.isalnum():
            if ch.isupper() and prev.islower():
                out.add(i)
            elif ch.isdigit() != prev.isdigit():
                out.add(i)
            elif ch.islower() and prev.isupper() and i >= 2 and path[i - 2].isupper():
                out.add(i - 1)
        prev = ch
    return out


@dataclass
class RowResult:
    status: str  # "match", "exclu" ou "rien"
    keywords: list[str] = field(default_factory=list)  # positifs trouvés, ordre de la liste
    excluded_by: list[str] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)  # positions des mots positifs
    color: str | None = None
    group: str | None = None


def norm_dir(path: str, ignore_accents: bool = True) -> str:
    """Chemin de dossier normalisé pour la comparaison de préfixes (« /A/B/ » -> « a b »)."""
    return re.sub(r"\s+", " ", fold(path or "", ignore_accents)).strip()


class Matcher:
    def __init__(self, positives: list[Keyword], negatives: list[Keyword], ignore_accents: bool = True,
                 dirs: list[Keyword] | None = None, detectors: list[str] | None = None, variants: bool = False):
        from .detect import GROUP, Detector
        self.ignore_accents = ignore_accents
        self.variants = variants
        self.detector = Detector(detectors)  # numéros et noms de personnes (n° sécu, IBAN…)
        self._det_group = GROUP
        # Dossiers exclus en entier : tout chemin qui commence par ce dossier est exclu.
        self.dirs = [(k.term.strip(), n) for k in (dirs or []) if (n := norm_dir(k.term, ignore_accents))]
        self.pos = [(k, *p) for k in positives if (p := k.pattern(ignore_accents, variants))]
        self.neg = [(k, *p) for k in negatives if (p := k.pattern(ignore_accents, variants))]
        # mot normalisé -> règles qui l'utilisent : (négatif ?, rang dans la liste, mot, regex, regex souple)
        self._rules: dict[str, list] = {}
        for neg, lst in ((False, self.pos), (True, self.neg)):
            for i, (k, n, rx) in enumerate(lst):
                self._rules.setdefault(n, []).append((neg, i, k, rx, k.loose(ignore_accents) if variants else None))
        if variants:  # abréviations : règles en plus, rattachées au mot-clé d'origine
            for i, (k, n, _) in enumerate(self.pos):
                for ab in ABBREVIATIONS.get(fold(n, True), ()):
                    a = fold(ab, ignore_accents)
                    if a != n:
                        rx = re.compile(r"(?<![^\W_])" + re.escape(a) + r"(?![^\W_])")
                        self._rules.setdefault(a, []).append((False, i, k, rx, None))
        # Préfiltre : un test « mot in texte » par mot (code C, très rapide) ; les vraies
        # règles (début de mot, mot entier…) ne tournent que sur les mots présents.
        self._norms = sorted(self._rules)

    def _candidates(self, text: str) -> set[str]:
        return {n for n in self._norms if n in text}

    @staticmethod
    def _bounds(path: str, text: str, rules) -> tuple[set[int], dict[int, set], dict[int, set]]:
        """Débuts de mots collés : majuscules et chiffres (soft), plus les débuts et fins des mots-clés
        trouvés n'importe où (pour « bulletinpaie » : « paie » commence où « bulletin » finit)."""
        starts: dict[int, set] = {}
        ends: dict[int, set] = {}
        for neg, _, k, rx, loose in rules:
            for m in (loose or rx).finditer(text):
                starts.setdefault(m.start(), set()).add(id(k))
                ends.setdefault(m.end(), set()).add(id(k))
        return soft_bounds(path), starts, ends

    @staticmethod
    def _hits(text: str, rx, loose, bounds, k, want_all: bool) -> list[tuple[int, int]]:
        if not want_all:
            m = rx.search(text)
            if m:
                return [m.span()]
        out = [m.span() for m in rx.finditer(text)] if want_all else []
        if loose is not None and bounds and (want_all or not out):
            soft, starts, ends = bounds
            me = {id(k)}
            n = len(text)
            for m in loose.finditer(text):
                s, e = m.span()
                real_s = s == 0 or not text[s - 1].isalnum()
                real_e = k.mode != "mot" or e == n or not text[e].isalnum()
                if real_s and real_e:
                    continue  # déjà trouvé par la règle normale
                if not (real_s or s in soft or ends.get(s, me) - me):
                    continue
                if not (real_e or e in soft or starts.get(e, me) - me):
                    continue
                if (s, e) not in out:
                    out.append((s, e))
                if not want_all:
                    break
        return out

    def check(self, path: str, want_spans: bool = True) -> RowResult:
        """Analyse un chemin. want_spans=False (analyse de masse) évite de chercher toutes les occurrences."""
        in_dir = None
        if self.dirs:
            p = norm_dir(path, self.ignore_accents)
            for label, d in self.dirs:
                if p == d or p.startswith(d + " "):
                    in_dir = "dossier : " + label
                    break
        text = fold(path or "", self.ignore_accents)
        cand = self._candidates(text)
        det = self.detector.find(path or "", want_spans) if self.detector else []
        if not cand and not det:
            return RowResult("rien")
        rules = sorted((r for n in cand for r in self._rules[n]), key=lambda r: (r[0], r[1]))
        bounds = self._bounds(path or "", text, rules) if self.variants and rules else None
        neg_hits: list[str] = []
        found: list[Keyword] = []
        seen: set[int] = set()
        spans: list[tuple[int, int]] = []
        for neg, _, k, rx, loose in rules:
            if neg:
                if k.term.strip() not in neg_hits and self._hits(text, rx, loose, bounds, k, False):
                    neg_hits.append(k.term.strip())
                continue
            if id(k) in seen and not want_spans:
                continue
            hits = self._hits(text, rx, loose, bounds, k, want_spans)
            if hits:
                if id(k) not in seen:
                    seen.add(id(k))
                    found.append(k)
                spans.extend(hits)
        for label, color, sp in det:  # après les mots-clés : la couleur reste celle du premier mot-clé
            found.append(Keyword(label, "contient", color, self._det_group))
            spans.extend(sp)
        if in_dir and found:  # dossier exclu : compte seulement si la ligne aurait été détectée
            neg_hits.insert(0, in_dir)
        if neg_hits:
            return RowResult("exclu", [k.term.strip() for k in found], neg_hits, merge_spans(spans))
        if found:
            return RowResult("match", [k.term.strip() for k in found], [], merge_spans(spans),
                             found[0].color, found[0].group or "")
        return RowResult("rien")


def merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if len(spans) == 1:
        return spans
    out: list[list[int]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


# ---------------------------------------------------------------- lecture CSV

PATH_HEADERS = ("path (resource)",)


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def sniff_delimiter(text: str) -> str:
    sample = text[:20000]
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t|").delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        return max(";,\t|", key=first.count) if first else ","


def read_csv(raw: bytes) -> tuple[list[str], list[list[str]], str]:
    text = decode(raw)
    delim = sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("Le fichier est vide.")
    headers = [h.strip() for h in rows[0]]
    return headers, rows[1:], delim


class CsvSource:
    """Fichier CSV lu en flux : une ligne à la fois, sans tout garder en mémoire."""

    def __init__(self, path):
        self.text = decode(Path(path).read_bytes())
        self.delimiter = sniff_delimiter(self.text)
        self.estimate = max(1, self.text.count("\n"))

    def rows(self):
        """Renvoie (numéro de ligne, cellules), en sautant la ligne d'en-têtes et les lignes vides.

        Le numéro commence à 2 (ligne 1 = en-têtes, comme dans Excel).
        """
        reader = csv.reader(io.StringIO(self.text, newline=""), delimiter=self.delimiter)
        n = 1
        first = True
        for r in reader:
            if not any(c.strip() for c in r):
                continue
            if first:
                first = False
                continue
            n += 1
            yield n, r


def read_header(path, chunk: int = 256 * 1024) -> tuple[list[str], str]:
    """Lit seulement le début du fichier pour trouver les en-têtes et le séparateur."""
    with open(path, "rb") as f:
        raw = f.read(chunk)
        more = f.read(1)
    if more and b"\n" in raw:
        raw = raw[: raw.rindex(b"\n")]  # ne pas couper un caractère en deux
    text = decode(raw)
    delim = sniff_delimiter(text)
    for r in csv.reader(io.StringIO(text, newline=""), delimiter=delim):
        if any(c.strip() for c in r):
            return [h.strip() for h in r], delim
    raise ValueError("Le fichier est vide.")


def _guess(headers: list[str], words: tuple[str, ...]) -> str:
    for h in headers:
        low = h.lower()
        if any(w in low for w in words):
            return h
    return ""


def guess_extra_columns(headers: list[str], path_column: str) -> dict:
    """Colonnes facultatives pour le score de risque, devinées d'après leur nom."""
    others = [h for h in headers if h != path_column]
    return {
        "owner_column": _guess(others, ("owner", "propriétaire", "proprietaire", "auteur", "créateur")),
        "access_column": _guess(others, ("users with access", "access", "accès", "acces", "nb utilisateurs", "partag")),
        "date_column": _guess(others, ("modified", "modif", "last write", "date")),
    }


def parse_access(v: str) -> int | None:
    digits = re.sub(r"[\s\u00a0\u202f]", "", v or "")
    m = re.match(r"^\d+", digits)
    return int(m.group()) if m else None


_DATE_RX = (
    re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"),       # 2025-03-14
    re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})"),       # 14/03/2025
)


def parse_month(v: str) -> str | None:
    """Ramène une date à « AAAA-MM » (None si illisible)."""
    v = (v or "").strip()
    m = _DATE_RX[0].match(v)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        m = _DATE_RX[1].match(v)
        if not m:
            return None
        y, mo = int(m.group(3)), int(m.group(2))
    if 1900 <= y <= 2100 and 1 <= mo <= 12:
        return f"{y:04d}-{mo:02d}"
    return None


def guess_path_column(headers: list[str]) -> int | None:
    low = [h.lower() for h in headers]
    for name in PATH_HEADERS:
        if name in low:
            return low.index(name)
    for i, h in enumerate(low):
        if "path" in h or "chemin" in h:
            return i
    return None


# ---------------------------------------------------------------- statistiques

def segments(path: str) -> list[str]:
    return [s for s in re.split(r"[\\/]+", path or "") if s]


def folder_and_ext(path: str, depth: int = 3) -> tuple[str, str]:
    """Dossier (3 premiers niveaux) et extension, en un seul découpage du chemin."""
    segs = [s for s in _SPLIT(path or "") if s]
    if not segs:
        return "(racine)", "(aucune)"
    name = segs[-1]
    ext = "(aucune)"
    if "." in name:
        e = name.rsplit(".", 1)[1].lower()
        if 0 < len(e) <= 6 and e.isalnum():
            ext = "." + e
    dirs = segs[:-1] if len(segs) > 1 else segs
    return "/".join(dirs[:depth]), ext


_SPLIT = re.compile(r"[\\/]+").split


def folder_of(path: str, depth: int = 3) -> str:
    segs = segments(path)
    if len(segs) > 1:
        segs = segs[:-1]  # retirer le nom de fichier
    return "/".join(segs[:depth]) or "(racine)"


def extension_of(path: str) -> str:
    segs = segments(path)
    if not segs:
        return "(aucune)"
    name = segs[-1]
    if "." in name:
        ext = name.rsplit(".", 1)[1].lower()
        if 0 < len(ext) <= 6 and ext.isalnum():
            return "." + ext
    return "(aucune)"
