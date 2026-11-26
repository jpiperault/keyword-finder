"""Parcours 1.6 : Claude classe les mots-clés et les lignes ambiguës, trie les mots à ajouter (faux serveur
Anthropic, même mode d'emploi que e2e.py). À lancer après e2e.py (clé simulée déjà enregistrée)."""
from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"; errs = []; fails = []
def login(page, email="admin@example.test", password="test-admin-password"):
    """1.8 : connexion obligatoire (compte administrateur du serveur de test)."""
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")
    return page

def ok(c, m):
    print(("OK   " if c else "ÉCHEC ") + m)
    if not c: fails.append(m)
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000})
    login(pg)
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
    pg.on("dialog", lambda d: d.accept())
    # A2 : classement des mots-clés par Claude
    pg.goto(B + "/#/mots-cles"); pg.wait_for_selector("#ai-cls")
    n0 = pg.evaluate("() => [...document.querySelectorAll('#pos select.lvl')].filter(s => s.value).length")
    pg.click("#ai-cls"); pg.wait_for_function("() => !document.querySelector('#ai-cls').disabled", timeout=20000)
    n1 = pg.evaluate("() => [...document.querySelectorAll('#pos select.lvl')].filter(s => s.value).length")
    ok(n1 > n0 and not pg.is_disabled("#save"), f"mots classés par Claude : {n0} -> {n1} (à enregistrer)")
    pg.click("#cancel")
    # A1 : lignes ambiguës, avec mode économique proposé
    pg.goto(B + "/#/analyser"); pg.wait_for_selector("#file", state="attached")   # analyse neuve : dossiers non évalués
    pg.set_input_files("#file", "/s/ex3.csv"); pg.wait_for_selector(".kpi", timeout=60000)
    aid = int(pg.url.split("/")[-1])
    pg.wait_for_selector(".ai-card[data-kind=lines] .go")
    pg.click(".ai-card[data-kind=lines] .go"); pg.wait_for_selector("#pv-batch")
    c1 = pg.inner_text("#pv-cost"); pg.check("#pv-batch"); c2 = pg.inner_text("#pv-cost")
    ok(pg.locator("#pv-limit").count() == 1 and pg.locator("#pv-batch").count() == 1, f"aperçu : nombre de lignes et mode économique ({c1} -> {c2})")
    pg.uncheck("#pv-batch"); pg.click("#send")
    pg.wait_for_selector("#ln-go", timeout=30000)
    n = pg.locator(".modal tbody tr").count()
    ok(n >= 1, f"propositions de Claude pour {n} ligne(s)")
    pg.screenshot(path="/s/out/v16-lignes.png")
    pg.click("#ln-go"); pg.wait_for_timeout(1500)
    lc = pg.evaluate(f"async () => (await api('/api/analyses/{aid}/line-classes')).length")
    ok(lc == n, f"{lc} ligne(s) validée(s)")
    # A3 : tri des mots à ajouter
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector("#sg-terms"); pg.click("#sg-terms")
    pg.wait_for_selector("#sg-body table, #sg-body p:not(:has(.spinner))", timeout=30000)
    if pg.locator("#sg-ai").count():
        pg.click("#sg-ai"); pg.wait_for_selector("#sg-ai:has-text('Trié')", timeout=20000)
        ok("Claude garde" in pg.inner_text("#sg-ai-res") and pg.locator("tr.dim").count() >= 1, "mots triés par Claude : " + pg.inner_text("#sg-ai-res"))
    else:
        ok(True, "aucun mot à trier dans ce fichier (rien à envoyer)")
    ok(not errs, "aucune erreur dans la console" + (f" : {errs}" if errs else ""))
    br.close()
print("TOUT EST BON" if not fails else f"{len(fails)} ÉCHEC(S)")
