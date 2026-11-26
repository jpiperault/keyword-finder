"""Stockage SQLite (un seul fichier dans DATA_DIR).

Pas de verrou global : SQLite en mode WAL laisse lire pendant qu'une analyse écrit,
et le délai d'attente (timeout) gère les écritures simultanées.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA_DIR / "motscles.db"
UPLOADS = DATA_DIR / "fichiers"
SCHEMA_VERSION = "6"

SCHEMA = """
-- Espaces : un par client (mots-clés, analyses, suivi et réglages séparés).
CREATE TABLE IF NOT EXISTS spaces (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  context TEXT NOT NULL DEFAULT '',          -- contexte envoyé à Claude, en plus du contexte commun
  ignore_accents INTEGER NOT NULL DEFAULT 1,
  detectors TEXT NOT NULL DEFAULT '[]',      -- détecteurs de données personnelles activés (JSON)
  retention_years INTEGER NOT NULL DEFAULT 5, -- au-delà : fichier « ancien »
  variants INTEGER NOT NULL DEFAULT 0,       -- pluriels, mots collés, abréviations
  det_classes TEXT NOT NULL DEFAULT '{}',    -- niveau et catégorie choisis pour chaque détecteur (JSON)
  weights TEXT NOT NULL DEFAULT '{}',        -- poids du score de risque (JSON, vide = valeurs par défaut)
  mask_terms TEXT NOT NULL DEFAULT '[]',     -- termes masqués avant tout envoi à Claude (JSON)
  created TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS keywords (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL DEFAULT 1,
  list TEXT NOT NULL CHECK (list IN ('pos','neg','dir')),  -- dir = dossier exclu en entier
  term TEXT NOT NULL,
  mode TEXT NOT NULL DEFAULT 'debut',
  color TEXT NOT NULL DEFAULT '#FFFF00',
  grp TEXT NOT NULL DEFAULT '',
  position INTEGER NOT NULL DEFAULT 0,
  level TEXT NOT NULL DEFAULT '',            -- sensibilité : faible | moyen | eleve ('' = non classé)
  cat TEXT NOT NULL DEFAULT ''               -- catégorie RGPD (voir classify.CATEGORIES)
);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS keywords_space ON keywords(space_id, list, position);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL DEFAULT 1,
  filename TEXT NOT NULL,
  created TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  path_column TEXT NOT NULL,
  delimiter TEXT NOT NULL,
  headers TEXT NOT NULL,
  total INTEGER NOT NULL DEFAULT 0,
  matched INTEGER NOT NULL DEFAULT 0,
  excluded INTEGER NOT NULL DEFAULT 0,
  options TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running',   -- running | done | error
  progress REAL NOT NULL DEFAULT 0,          -- 0 à 1
  error TEXT NOT NULL DEFAULT '',
  stats TEXT NOT NULL DEFAULT '{}',          -- statistiques du tableau de bord, calculées une fois
  xlsx TEXT NOT NULL DEFAULT '',             -- '' | running | ready | error
  owner_column TEXT NOT NULL DEFAULT '',     -- colonnes facultatives pour le score de risque
  access_column TEXT NOT NULL DEFAULT '',
  date_column TEXT NOT NULL DEFAULT '',
  insights TEXT NOT NULL DEFAULT '',          -- cache des agrégats « Risque » (vidé à chaque changement)
  risk_info TEXT NOT NULL DEFAULT ''          -- classement appliqué (empreinte des réglages, accès maximum)
);
-- Une ligne par ligne détectée ou exclue (les autres ne sont pas gardées).
-- Le contenu complet de la ligne n'est pas recopié : il est relu dans le fichier d'origine.
-- Les positions à surligner ne sont pas stockées : recalculées pour les seules lignes affichées.
CREATE TABLE IF NOT EXISTS hits (
  analysis_id INTEGER NOT NULL,
  rownum INTEGER NOT NULL,
  status TEXT NOT NULL,
  path TEXT NOT NULL,
  folder TEXT NOT NULL,
  ext TEXT NOT NULL,
  grp TEXT,
  color TEXT,
  keywords TEXT NOT NULL,     -- liste JSON, ex. ["budget","facture"]
  excluded_by TEXT NOT NULL,  -- liste JSON
  owner TEXT,                 -- propriétaire (colonne facultative)
  access INTEGER,             -- nombre de personnes ayant accès (colonne facultative)
  modified TEXT,              -- AAAA-MM (colonne facultative)
  level TEXT,                 -- sensibilité retenue : celle du dossier si elle est fixée, sinon klevel
  risk INTEGER,               -- score de risque 0-100
  klevel TEXT,                -- sensibilité déduite des mots-clés et numéros trouvés
  cats TEXT,                  -- catégories RGPD, ex. ",financiere,identite,"
  perso INTEGER,              -- 1 = un numéro ou un nom de personne dans le chemin
  PRIMARY KEY (analysis_id, rownum)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS hits_status ON hits(analysis_id, status, rownum);
CREATE INDEX IF NOT EXISTS hits_spath ON hits(analysis_id, status, path);
-- Suivi des lignes, par espace et par chemin : il reste valable d'une analyse à l'autre.
CREATE TABLE IF NOT EXISTS reviews (
  space_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  state TEXT NOT NULL,        -- a_traiter | vu | faux_positif
  note TEXT NOT NULL DEFAULT '',
  updated TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  PRIMARY KEY (space_id, path)
) WITHOUT ROWID;
-- Classement d'une ligne validé par l'utilisateur (proposé par Claude) : par espace et par chemin,
-- il compte avant le niveau du dossier et celui des mots-clés, et reste valable d'une analyse à l'autre.
CREATE TABLE IF NOT EXISTS line_levels (
  space_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  level TEXT NOT NULL DEFAULT '',
  cat TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL DEFAULT '',
  updated TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  PRIMARY KEY (space_id, path)
) WITHOUT ROWID;
-- Sensibilité par dossier (Claude).
CREATE TABLE IF NOT EXISTS folder_levels (
  analysis_id INTEGER NOT NULL,
  folder TEXT NOT NULL,
  level TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (analysis_id, folder)
) WITHOUT ROWID;
-- Journal des appels à Claude (coût, résultat).
CREATE TABLE IF NOT EXISTS ai_runs (
  id INTEGER PRIMARY KEY,
  analysis_id INTEGER,
  kind TEXT NOT NULL,         -- keywords | false_pos | levels | summary | test
  status TEXT NOT NULL DEFAULT 'running',
  created TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  model TEXT NOT NULL DEFAULT '',
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  cost REAL NOT NULL DEFAULT 0,
  result TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  progress TEXT NOT NULL DEFAULT ''
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=60, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


@contextmanager
def tx():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _columns(c, table: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


def _migrate(c) -> None:
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    version = get_setting(c, "schema") if "settings" in tables else ""
    if version == SCHEMA_VERSION:
        return
    if version == "3":
        # 3 -> 4 : ajouts seulement, les analyses sont gardées (à relancer pour le score de risque).
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name='keywords'").fetchone()[0]
        if "'dir'" not in sql:  # la contrainte CHECK doit accepter la liste des dossiers exclus
            c.executescript("""
                ALTER TABLE keywords RENAME TO keywords_old;
                CREATE TABLE keywords (
                  id INTEGER PRIMARY KEY,
                  list TEXT NOT NULL CHECK (list IN ('pos','neg','dir')),
                  term TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'debut',
                  color TEXT NOT NULL DEFAULT '#FFFF00', grp TEXT NOT NULL DEFAULT '',
                  position INTEGER NOT NULL DEFAULT 0);
                INSERT INTO keywords SELECT * FROM keywords_old;
                DROP TABLE keywords_old;
            """)
        for col in ("owner_column", "access_column", "date_column"):
            if col not in _columns(c, "analyses"):
                c.execute(f"ALTER TABLE analyses ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        for col, typ in (("owner", "TEXT"), ("access", "INTEGER"), ("modified", "TEXT"), ("level", "TEXT"), ("risk", "INTEGER")):
            if col not in _columns(c, "hits"):
                c.execute(f"ALTER TABLE hits ADD COLUMN {col} {typ}")
        c.commit()
        version = "4"
    if version == "4":
        # 4 -> 5 : espaces. Tout l'existant va dans l'espace n° 1 ; rien n'est perdu.
        c.execute("CREATE TABLE IF NOT EXISTS spaces (id INTEGER PRIMARY KEY, name TEXT NOT NULL,"
                  " context TEXT NOT NULL DEFAULT '', ignore_accents INTEGER NOT NULL DEFAULT 1,"
                  " detectors TEXT NOT NULL DEFAULT '[]', retention_years INTEGER NOT NULL DEFAULT 5,"
                  " created TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
        acc = 0 if get_setting(c, "ignore_accents", "1") == "0" else 1
        c.execute("INSERT OR IGNORE INTO spaces (id, name, ignore_accents) VALUES (1, 'Mon espace', ?)", (acc,))
        for table in ("keywords", "analyses"):
            if "space_id" not in _columns(c, table):
                c.execute(f"ALTER TABLE {table} ADD COLUMN space_id INTEGER NOT NULL DEFAULT 1")
        if "space_id" not in _columns(c, "reviews"):
            c.executescript("""
                ALTER TABLE reviews RENAME TO reviews_old;
                CREATE TABLE reviews (
                  space_id INTEGER NOT NULL, path TEXT NOT NULL, state TEXT NOT NULL,
                  note TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                  PRIMARY KEY (space_id, path)) WITHOUT ROWID;
                INSERT INTO reviews SELECT 1, path, state, note, updated FROM reviews_old;
                DROP TABLE reviews_old;
            """)
        c.commit()
        version = "5"
    if version == "5":
        # 5 -> 6 : classement (niveau et catégorie par mot-clé), variantes, poids du score. Ajouts seulement.
        for table, cols in (
                ("spaces", (("variants", "INTEGER NOT NULL DEFAULT 0"), ("det_classes", "TEXT NOT NULL DEFAULT '{}'"),
                            ("weights", "TEXT NOT NULL DEFAULT '{}'"))),
                ("keywords", (("level", "TEXT NOT NULL DEFAULT ''"), ("cat", "TEXT NOT NULL DEFAULT ''"))),
                ("analyses", (("risk_info", "TEXT NOT NULL DEFAULT ''"),)),
                ("hits", (("klevel", "TEXT"), ("cats", "TEXT"), ("perso", "INTEGER")))):
            have = _columns(c, table)
            for col, typ in cols:
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        c.commit()
        return
    # Schéma plus ancien : les analyses sont effacées (les mots-clés sont gardés).
    if "hits" in tables:
        c.execute("DROP TABLE IF EXISTS hits")
        c.execute("DROP TABLE IF EXISTS hit_terms")
        c.execute("DROP TABLE IF EXISTS analyses")
        for f in UPLOADS.glob("*"):
            f.unlink(missing_ok=True)
    if "keywords" in tables and "space_id" not in _columns(c, "keywords"):
        c.execute("ALTER TABLE keywords ADD COLUMN space_id INTEGER NOT NULL DEFAULT 1")
    c.execute("DROP TABLE IF EXISTS reviews")
    c.commit()
    # La place libérée par les suppressions sera rendue au fil de l'eau (incremental_vacuum).
    c.execute("PRAGMA auto_vacuum = INCREMENTAL")
    c.execute("VACUUM")


def init() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        _migrate(conn)
        conn.executescript(SCHEMA)
        # ajouts faits après la création du schéma 4 (sans changer de version)
        if "insights" not in _columns(conn, "analyses"):
            conn.execute("ALTER TABLE analyses ADD COLUMN insights TEXT NOT NULL DEFAULT ''")
        if "mask_terms" not in _columns(conn, "spaces"):  # ajout 1.5, sans changer de version
            conn.execute("ALTER TABLE spaces ADD COLUMN mask_terms TEXT NOT NULL DEFAULT '[]'")
        if "batch" not in _columns(conn, "ai_runs"):  # ajout 1.6 : n° du lot différé chez Anthropic
            conn.execute("ALTER TABLE ai_runs ADD COLUMN batch TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE ai_runs ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")
        conn.execute("DROP INDEX IF EXISTS hits_path")
        set_setting(conn, "schema", SCHEMA_VERSION)
        if not conn.execute("SELECT 1 FROM spaces LIMIT 1").fetchone():
            from .i18n import DEFAULT, tr
            name = tr("Mon espace", get_setting(conn, "lang", DEFAULT))  # nom de départ dans la langue choisie
            conn.execute("INSERT INTO spaces (id, name) VALUES (1, ?)", (name,))
        if get_setting(conn, "seeded") != "1":
            from .seed import DEFAULT_NEG, DEFAULT_POS
            save_keywords(conn, 1, DEFAULT_POS, DEFAULT_NEG)
            set_setting(conn, "seeded", "1")
        conn.commit()
    finally:
        conn.close()


def get_setting(c, key: str, default: str = "") -> str:
    try:
        row = c.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return default
    return row["v"] if row else default


def set_setting(c, key: str, value: str) -> None:
    c.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))


def load_keywords(c, space: int) -> dict:
    out = {"pos": [], "neg": [], "dir": []}
    for r in c.execute("SELECT * FROM keywords WHERE space_id=? ORDER BY list, position, id", (space,)):
        k = {"term": r["term"], "mode": r["mode"], "color": r["color"], "group": r["grp"]}
        if r["list"] == "pos":
            k["level"], k["cat"] = r["level"], r["cat"]
        out[r["list"]].append(k)
    return out


def save_keywords(c, space: int, pos: list[dict], neg: list[dict], dirs: list[dict] | None = None) -> None:
    c.execute("DELETE FROM keywords WHERE space_id=?", (space,))
    for lst, items in (("pos", pos), ("neg", neg), ("dir", dirs or [])):
        for i, k in enumerate(items):
            c.execute(
                "INSERT INTO keywords (space_id, list, term, mode, color, grp, position, level, cat)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (space, lst, k["term"], k.get("mode", "debut"), k.get("color", "#FFFF00"), k.get("group", ""), i,
                 k.get("level", "") if lst == "pos" else "", k.get("cat", "") if lst == "pos" else ""),
            )


def get_space(c, space: int) -> dict | None:
    r = c.execute("SELECT * FROM spaces WHERE id=?", (space,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["ignore_accents"] = bool(d["ignore_accents"])
    d["detectors"] = json.loads(d["detectors"] or "[]")
    d["variants"] = bool(d.get("variants"))
    d["det_classes"] = json.loads(d.get("det_classes") or "{}")
    d["weights"] = json.loads(d.get("weights") or "{}")
    d["mask_terms"] = json.loads(d.get("mask_terms") or "[]")
    return d


def space_of(c, aid: int) -> int:
    r = c.execute("SELECT space_id FROM analyses WHERE id=?", (aid,)).fetchone()
    return r[0] if r else 1


def delete_analysis_rows(c, aid: int) -> None:
    c.execute("DELETE FROM hits WHERE analysis_id=?", (aid,))
    # folder_levels est gardé : une analyse relancée retrouve les niveaux déjà évalués.


def dumps(v) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
