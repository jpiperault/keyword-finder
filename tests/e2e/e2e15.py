"""Parcours 1.5 : termes masqués (Configuration, aperçu de l'envoi)."""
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
    pg.goto(B + "/#/config"); pg.wait_for_selector("#mask")
    pg.fill("#mask", "Partage\nBudget"); pg.check("#mask-perso"); pg.click("#save"); pg.wait_for_timeout(800)
    ok("Budget" in pg.input_value("#mask") and pg.is_checked("#mask-perso"), "termes masqués enregistrés")
    aid = pg.evaluate("async () => (await api('/api/analyses'))[0].id")
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector("#ai .go")
    pg.locator("#ai .go").first.click(); pg.wait_for_selector(".modal .sample")
    txt = pg.inner_text(".modal")
    ok("Masqué" in txt and "[[T" in pg.inner_text(".modal .sample") and "Partage" not in pg.inner_text(".modal .sample"), "aperçu de l'envoi masqué")
    pg.screenshot(path="/s/out/v15-apercu.png")
    pg.goto(B + "/#/espaces"); pg.wait_for_selector("[data-f=mask_terms]")
    ok(pg.locator("[data-f=mask_terms]").count() >= 1, "termes par espace dans la page Espaces")
    ok(not errs, "aucune erreur dans la console" + (f" : {errs}" if errs else ""))
    br.close()
print("TOUT EST BON" if not fails else f"{len(fails)} ÉCHEC(S)")
