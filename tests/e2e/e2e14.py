"""Parcours navigateur de la version 1.4 (Playwright) : variantes, noms de personnes, classement
(sensibilité, catégories RGPD), poids du score, détail du score, propositions locales.

À lancer après e2e.py et e2e13.py, sur le même serveur (même mode d'emploi), avec ex3.csv.
"""
from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
def login(page, email="admin@example.test", password="test-admin-password"):
    """1.8 : connexion obligatoire (compte administrateur du serveur de test)."""
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")
    return page

errs = []; fails = []
SPACE = "Client 14"


def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
    if not cond:
        fails.append(msg)


with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000})
    login(pg)
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.accept())

    # 1. « Mon espace » : rien ne change sans accord (variantes désactivées), classement automatique
    pg.goto(B + "/#/mots-cles"); pg.wait_for_selector("#cls-groups")
    ok(not pg.is_checked("#variants"), "Mon espace : variantes désactivées")
    ok(pg.locator("#weights input[type=range]").count() == 5, "5 poids du score réglables")
    n_lvl0 = pg.evaluate("() => [...document.querySelectorAll('#pos select.lvl')].filter(s => s.value).length")
    pg.click("#auto-cls"); pg.wait_for_timeout(700)
    n_lvl1 = pg.evaluate("() => [...document.querySelectorAll('#pos select.lvl')].filter(s => s.value).length")
    ok(n_lvl1 > n_lvl0, f"classement automatique : {n_lvl0} -> {n_lvl1} mots classés")
    pg.click("#cancel"); pg.wait_for_timeout(300)

    # 2. nouvel espace : variantes et noms de personnes activés, classement des jeux
    sid = pg.evaluate("""async (n) => (await api('/api/spaces', jsonOpts('POST', {name: n, start: 'vide',
        packs: ['rh', 'sante', 'finance'], detectors: ['nir', 'iban', 'nom']}))).id""", SPACE)
    pg.evaluate("(id) => setSpace(id)", sid)
    pg.goto(B + "/#/historique"); pg.wait_for_timeout(300)
    pg.goto(B + "/#/mots-cles"); pg.wait_for_selector("#cls-groups tr[data-g]")
    ok(pg.is_checked("#variants"), "nouvel espace : variantes activées")
    ok(pg.locator("#cls-groups tr[data-g]").count() == 3, "classement par groupe : RH, Santé, Finance")
    ok(pg.input_value("#cls-groups tr[data-g='Finance'] .cat") == "financiere", "Finance : catégorie « Financières »")
    pg.fill("#t-path", "/RH/Jean DUPONT/BulletinPaie 2024.pdf"); pg.wait_for_timeout(800)
    res = pg.inner_text("#t-res")
    ok("Nom de personne" in res and "paie" in res, "test d'un chemin : nom de personne et mot collé : " + res.replace("\n", " "))
    pg.select_option("#cls-groups tr[data-g='Finance'] .lvl", "eleve"); pg.wait_for_timeout(200)
    ok(pg.locator("#pos tr:has(input.group[value='Finance']) select.lvl").first.input_value() == "eleve",
       "niveau du groupe appliqué à ses mots")
    pg.locator("#weights [data-w=acces]").fill("50"); pg.wait_for_timeout(100)
    pg.click("#save"); pg.wait_for_timeout(600)
    ok(pg.is_disabled("#save"), "classement et poids enregistrés")
    pg.screenshot(path="/s/out/v14-motscles.png", full_page=True)

    # 3. analyse : catégories RGPD, détail du score
    pg.goto(B + "/#/analyser"); pg.wait_for_selector("#file", state="attached")
    pg.set_input_files("#file", "/s/ex3.csv"); pg.wait_for_selector(".kpi", timeout=60000)
    aid = int(pg.url.split("/")[-1])
    ok(pg.locator("#b-cat .bar").count() >= 1, f"carte Catégories RGPD ({pg.locator('#b-cat .bar').count()} barres)")
    t = pg.locator("#rows .risk").first.get_attribute("title") or ""
    ok(t.startswith("Détail du score") and "+" in t, "détail du score au survol : " + t)
    pg.locator("#b-cat .bar").first.click(); pg.wait_for_timeout(700)
    ok("Catégorie" in pg.inner_text("#f-chips"), "clic sur une catégorie : lignes filtrées")
    ok(pg.locator("#rows .tag.cat").count() >= 1, "catégories affichées sur les lignes")
    pg.screenshot(path="/s/out/v14-dash.png", full_page=True)

    # 4. poids changés : score recalculé sans relancer
    before = pg.evaluate(f"async () => (await api('/api/analyses/{aid}')).risk_info.weights.acces")
    pg.evaluate("""async () => { const kw = await api('/api/keywords'); kw.weights = {...kw.weights, acces: 0};
        await api('/api/keywords', jsonOpts('PUT', kw)); }""")
    a2 = pg.evaluate(f"async () => await api('/api/analyses/{aid}')")
    ok(before == 50 and a2["risk_info"]["weights"]["acces"] == 0 and not a2["stale"], "poids appliqués sans relancer l'analyse")

    # 5. propositions locales
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector("#sg-terms")
    pg.click("#sg-terms"); pg.wait_for_selector("#sg-body table, #sg-body p:not(:has(.spinner))", timeout=30000)
    body = pg.inner_text("#sg-body")
    ok("examinés" in body or "Aucune proposition" in body, "mots à ajouter : " + body[:90].replace("\n", " "))
    if pg.locator("#sg-body [data-add]").count():
        pg.locator("#sg-body [data-add]").first.click(); pg.wait_for_timeout(500)
        ok("Ajouté" in pg.locator("#sg-body [data-add]").first.inner_text(), "mot ajouté en un clic")
    pg.click(".acts [data-close]"); pg.wait_for_timeout(1500)   # fermer : relance proposée (acceptée) si ajout
    paths = pg.evaluate(f"async () => (await api('/api/analyses/{aid}/rows?q=Budget')).items.map(h => h.path)")
    if paths:
        pg.evaluate(f"async (p) => api('/api/reviews', jsonOpts('PUT', {{paths: p, state: 'faux_positif', aid: {aid}}}))", paths)
    pg.goto(B + "/#/historique"); pg.wait_for_timeout(200)
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector("#sg-excl", timeout=60000)
    if paths:
        pg.click("#sg-excl"); pg.wait_for_selector("#sg-body table, #sg-body p:not(:has(.spinner))", timeout=30000)
        body = pg.inner_text("#sg-body")
        ok("Faux positif" in body or "Aucune proposition" in body, f"exclusions proposées ({len(paths)} faux positifs) : " + body[:90].replace("\n", " "))
        pg.screenshot(path="/s/out/v14-exclusions.png")
    else:
        ok(False, "aucune ligne « Budget » à marquer")

    # 6. ménage
    pg.evaluate(f"async () => api('/api/spaces/{sid}', {{method: 'DELETE'}})")
    ok(not errs, "aucune erreur dans la console" + (f" : {errs}" if errs else ""))
    br.close()
print(f"\n{'TOUT EST BON' if not fails else str(len(fails)) + ' ÉCHEC(S)'}")
