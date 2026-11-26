"""Chaque texte passé à t() (navigateur) ou tr() (serveur) a sa traduction anglaise, avec les mêmes {repères}.

Lancer seul pour la liste détaillée : python tests/test_i18n.py [fichier…]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "app"
# t("…") / t('…') / t(`…`) en JS, tr("…") / tr('…') / tr("""…""") en Python : premier argument littéral.
JS_CALL = re.compile(r"""(?<![\w$.])t\(\s*("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)""")
PY_CALL = re.compile(r"""(?<![\w.])tr\(\s*((?:"(?:[^"\\\n]|\\.)*"\s*)+|(?:'(?:[^'\\\n]|\\.)*'\s*)+)""")
PH = re.compile(r"\{(\w+)\}")


def js_dict() -> dict:
    """static/i18n/en-*.js : « Object.assign(EN, {…JSON…}); » (clés et valeurs entre guillemets doubles)."""
    en = {}
    for f in sorted((ROOT / "static" / "i18n").glob("en-*.js")):
        body = f.read_text(encoding="utf-8").strip()
        assert body.startswith("Object.assign(EN, ") and body.endswith(");"), f"{f.name} : format attendu Object.assign(EN, {{…}});"
        en.update(json.loads(body[len("Object.assign(EN, "):-2]))
    return en


def js_dict_by_file() -> dict:
    out = {}
    for f in sorted((ROOT / "static" / "i18n").glob("en-*.js")):
        body = f.read_text(encoding="utf-8").strip()
        out[f.name] = json.loads(body[len("Object.assign(EN, "):-2])
    return out


def py_dict_by_file() -> dict:
    import importlib
    sys.path.insert(0, str(ROOT.parent))
    return {f.name: importlib.import_module(f"app.locales.{f.stem}").EN for f in sorted((ROOT / "locales").glob("en_*.py"))}


def py_dict() -> dict:
    sys.path.insert(0, str(ROOT.parent))
    from app import i18n
    i18n._load()
    return i18n.EN


def _js_str(lit: str) -> str:
    if lit[0] == "`":
        assert "${" not in lit, "t() avec ${…} interdit, utiliser {nom}"
        return lit[1:-1].replace("\\`", "`").replace("\\\\", "\\")
    assert lit[0] == '"', "t() : guillemets doubles ou accents graves seulement"
    return json.loads(lit)


def _py_str(lit: str) -> str:
    import ast
    return ast.literal_eval("(" + lit + ")")


def problems(only=None) -> list[str]:
    out = []
    checks = [("static/*.js", JS_CALL, _js_str, js_dict()), ("*.py", PY_CALL, _py_str, py_dict())]
    for pattern, rx, conv, en in checks:
        for f in sorted(ROOT.glob(pattern)):
            if f.name in ("i18n.js", "i18n.py") or (only and f.name not in only):
                continue
            for m in rx.finditer(f.read_text(encoding="utf-8")):
                try:
                    s = conv(m.group(1))
                except Exception as e:  # noqa: BLE001
                    out.append(f"{f.name}: illisible {m.group(1)[:60]!r} ({e})")
                    continue
                if s not in en:
                    out.append(f"{f.name}: sans traduction : {s[:100]!r}")
                elif set(PH.findall(s)) != set(PH.findall(en[s])):
                    out.append(f"{f.name}: repères différents : {s[:80]!r}")
    return out


def test_no_conflicting_translations():
    seen = {}
    for side, d in (("js", js_dict_by_file()), ("py", py_dict_by_file())):
        for f, entries in d.items():
            for k, v in entries.items():
                seen.setdefault((side, k), set()).add(v)
    bad = [k for k, v in seen.items() if len(v) > 1]
    assert not bad, bad[:20]


def test_all_texts_translated():
    p = problems()
    assert not p, "\n".join(p[:50])


if __name__ == "__main__":
    p = problems(set(sys.argv[1:]) or None)
    print("\n".join(p) or "OK")
    print(f"{len(p)} problème(s)")
