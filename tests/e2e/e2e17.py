"""Parcours navigateur de la version 1.7 (anglais par défaut, choix de la langue).

Serveur lancé SANS DEFAULT_LANG (donc en anglais), base vide, même mode d'emploi que e2e.py, avec ex1.csv.
Affiche aussi les restes de texte français repérés sur chaque page (à relire), hors chemins de fichiers.
"""
import re
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:8099"
def login(page, email="admin@example.test", password="test-admin-password"):
    """1.8 : connexion obligatoire (compte administrateur du serveur de test)."""
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")
    return page

errs = []; fails = []
FRENCH = re.compile(r"[éèêàçùâîô]|\b(les|des|une|dans|avec|pour|sur|aucun|aucune|ligne|lignes|dossier|dossiers|fichier|fichiers)\b", re.I)


def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
    if not cond:
        fails.append(msg)


def leftovers(pg, name):
    txt = pg.evaluate("""() => { const c = document.body.cloneNode(true);
        c.querySelectorAll('td.path, .path, mark, code, #rows, select#space-sel, .ex, .examples').forEach(e => e.remove());
        return c.innerText; }""")
    left = sorted({l.strip() for l in txt.split("\n") if l.strip() and FRENCH.search(l)})
    print(f"  [{name}] {len(left)} ligne(s) en français possible :")
    for l in left[:40]:
        print("     · " + l[:140])
    return left


with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000})
    login(pg)
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.accept())

    pg.goto(B + "/"); pg.wait_for_timeout(800)
    ok(pg.evaluate("document.documentElement.lang") == "en", "page in English by default")
    nav = pg.inner_text("header nav")
    ok("Dashboard" in nav and "Keywords" in nav and "Help" in nav, "menu in English : " + nav.replace("\n", " | "))
    total = {}
    for route, name in [("#/analyser", "new analysis"), ("#/mots-cles", "keywords"), ("#/historique", "history"),
                        ("#/comparer", "compare"), ("#/config", "settings"), ("#/aide", "help"), ("#/espaces", "workspaces")]:
        pg.goto(B + "/" + route); pg.wait_for_timeout(900)
        total[name] = leftovers(pg, name)
        pg.screenshot(path=f"/s/out/v17-{name.replace(' ', '-')}.png", full_page=True)

    # analyse en anglais
    pg.goto(B + "/#/analyser"); pg.wait_for_selector("#file", state="attached")
    pg.set_input_files("#file", "/s/ex1.csv"); pg.wait_for_selector(".kpi", timeout=60000)
    pg.wait_for_timeout(1500)
    total["dashboard"] = leftovers(pg, "dashboard")
    pg.screenshot(path="/s/out/v17-dashboard.png", full_page=True)
    aid = int(pg.url.split("/")[-1])
    ok(len(total["dashboard"]) < 15, f"dashboard mostly English ({len(total['dashboard'])} suspicious lines)")
    err = pg.evaluate("async () => { try { await api('/api/analyses/999999'); } catch (e) { return e.message; } }")
    ok(err and "introuvable" not in err, "server error in English : " + str(err))
    errs[:] = [e for e in errs if "404" not in e]   # erreur voulue juste au-dessus
    hdr = pg.evaluate(f"async () => {{ const r = await fetch('/api/analyses/{aid}/export.csv'); return r.ok ? (await r.text()).split('\\n')[0] : 'HTTP ' + r.status; }}")
    print("  CSV export header : " + hdr[:200])

    # changement de langue dans la configuration
    pg.goto(B + "/#/config"); pg.wait_for_selector("#lang-sel")
    pg.select_option("#lang-sel", "fr"); pg.wait_for_load_state(); pg.wait_for_timeout(1000)
    ok("Tableau de bord" in pg.inner_text("header nav") and pg.evaluate("document.documentElement.lang") == "fr",
       "switch to French : menu in French")
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector(".kpi"); pg.wait_for_timeout(800)
    ok("Lignes" in pg.inner_text("#view") or "lignes" in pg.inner_text("#view"), "dashboard in French after switch")
    pg.goto(B + "/#/config"); pg.wait_for_selector("#lang-sel")
    pg.select_option("#lang-sel", "en"); pg.wait_for_load_state(); pg.wait_for_timeout(1000)
    ok("Dashboard" in pg.inner_text("header nav"), "back to English")

    ok(not errs, "no console error" + (f" : {errs}" if errs else ""))
    br.close()
print(f"\nSuspicious French lines per page : { {k: len(v) for k, v in total.items()} }")
print(f"\n{'TOUT EST BON' if not fails else str(len(fails)) + ' ÉCHEC(S)'}")
