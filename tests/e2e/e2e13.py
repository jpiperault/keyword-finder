"""Parcours navigateur de la version 1.3 (Playwright) : espaces, jeux de mots-clés, numéros personnels,
fichiers anciens, question en français, rapport Word/PDF, export par propriétaire.

À lancer après e2e.py, sur le même serveur (même mode d'emploi), avec ex3.csv dans le dossier de travail :
un export qui contient des numéros personnels et des fichiers anciens.
"""
import io, json, zipfile
from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
def login(page, email="admin@example.test", password="test-admin-password"):
    """1.8 : connexion obligatoire (compte administrateur du serveur de test)."""
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")
    return page

errs = []; fails = []
SPACE = "Client Test"


def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
    if not cond:
        fails.append(msg)


with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    login(pg)
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    answers = {"prompt": SPACE}
    pg.on("dialog", lambda d: d.accept(answers["prompt"] if d.type == "prompt" else None))

    # 1. espace par défaut (données d'avant)
    pg.goto(B + "/#/historique"); pg.wait_for_selector("#space-sel option", state="attached")
    ok(pg.locator("#space-sel option:checked").inner_text() == "Mon espace", "espace par défaut : Mon espace")
    n_hist = pg.locator("main tbody tr").count(); ok(n_hist >= 2, f"historique de Mon espace : {n_hist} analyses")

    # 2. création d'un espace avec deux jeux
    pg.select_option("#space-sel", "manage"); pg.wait_for_selector("#new"); pg.click("#new")
    pg.fill("#ns-name", SPACE); pg.check("input[name=ns-start][value=vide]")
    pg.check("[data-np=rh]"); pg.check("[data-np=finance]"); pg.click("#ns-go")
    pg.wait_for_selector("#packs .pack"); pg.wait_for_timeout(300)
    ok(SPACE in pg.inner_text("h1"), "nouvel espace ouvert sur Mots-clés")
    ok(pg.locator("#packs button[disabled]:has-text('Déjà ajouté')").count() == 2, "jeux RH et Finance déjà ajoutés")
    n0 = pg.locator("#pos tbody tr").count()
    pg.click("#packs .pack:has-text('Santé') [data-pack]"); n1 = pg.locator("#pos tbody tr").count()
    ok(n1 > n0, f"jeu Santé ajouté : {n0} -> {n1} mots")
    pg.check("[data-det=email]")
    pg.fill("#t-path", "/RH/Dupont 1 85 05 78 006 084 91.pdf"); pg.wait_for_timeout(250)
    ok("N° sécurité sociale" in pg.inner_text("#t-res"), "test d'un chemin : n° de sécu repéré")
    pg.click("#save"); pg.wait_for_timeout(500)
    ok(pg.is_disabled("#save"), "mots-clés enregistrés")
    # le test d'un chemin passe par le serveur (1.4) : mêmes règles que l'analyse
    pg.fill("#t-path", "/F/RIB FR76 3000 6000 0112 3456 7890 189 paie.pdf"); pg.wait_for_timeout(600)
    ok("N° IBAN" in pg.inner_text("#t-res"), "test d'un chemin : IBAN repéré")

    # 3. analyse avec un thème décoché
    pg.goto(B + "/#/analyser"); pg.wait_for_selector("[data-grp]")
    pg.uncheck("[data-grp=Finance]"); pg.set_input_files("#file", "/s/ex3.csv"); pg.wait_for_selector(".kpi", timeout=60000)
    aid = int(pg.url.split("/")[-1])
    ok("Finance" in pg.inner_text(".sub + .kpis + p, main"), "thème Finance non cherché (indiqué)")
    perso = int(pg.inner_text("#k-perso .v").replace(" ", "").replace(" ", ""))
    ok(perso >= 4, f"indicateur numéros personnels : {perso}")
    ok(pg.locator("#b-det .bar").count() >= 3, "graphique des numéros personnels")
    old = pg.inner_text("#k-old .v"); ok(pg.locator("#old-years").count() == 1, f"carte fichiers anciens ({old})")
    pg.select_option("#old-years", "10"); pg.wait_for_selector("#k-old"); pg.wait_for_timeout(800)
    ok("10 ans" in pg.inner_text("#k-old"), "durée « ancien » changée sur la carte : " + pg.inner_text("#k-old .v"))
    pg.click("#k-perso"); pg.wait_for_timeout(700)
    ok(f"{perso} ligne(s)" in pg.inner_text(".pager"), "clic sur l'indicateur : lignes avec numéro filtrées")
    ok("Numéro personnel" in pg.inner_text("#f-chips"), "filtre affiché en étiquette")
    pg.screenshot(path="/s/out/v13-dash.png", full_page=True)

    # 4. question en français
    pg.goto(B + "/#/config"); pg.wait_for_selector("#key")
    if "…1234" not in pg.inner_text("main"):
        pg.fill("#key", "sk-ant-mock-1234"); pg.click("#save"); pg.wait_for_timeout(600)
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector("#ask-q")
    pg.fill("#ask-q", "les fichiers RH de plus de 10 ans ouverts à plus de 50 personnes"); pg.click("#ask button")
    pg.wait_for_selector("#ask-res .notice:has-text('✦')", timeout=15000); pg.wait_for_timeout(500)
    chips = pg.inner_text("#f-chips")
    ok("Groupe : RH" in chips and "Ancien" in chips and "51 personnes" in chips, "question traduite en filtres : " + chips.replace("\n", " | "))
    ok(pg.input_value("#f-sort") == "risque", "tri par risque appliqué")
    pg.screenshot(path="/s/out/v13-ask.png")

    # 5. rapport Word et PDF
    for fmt in ("docx", "pdf"):
        pg.click("#report"); pg.wait_for_selector("#rp-go"); pg.check(f"input[name=rp-f][value={fmt}]")
        pg.fill("#rp-author", "Cabinet Test")
        with pg.expect_download(timeout=60000) as dl:
            pg.click("#rp-go")
        d = dl.value; data = open(d.path(), "rb").read()
        ok(d.suggested_filename.endswith("." + fmt) and len(data) > 20000, f"rapport {fmt} : {d.suggested_filename} ({len(data)//1024} Ko)")
        open(f"/s/out/rapport.{fmt}", "wb").write(data)

    # 6. un fichier par propriétaire
    pg.click("#owners"); pg.wait_for_selector("#ow-go")
    with pg.expect_download(timeout=60000) as dl:
        pg.click("#ow-go")
    z = zipfile.ZipFile(io.BytesIO(open(dl.value.path(), "rb").read()))
    names = z.namelist()
    ok("_Sommaire.xlsx" in names and "alice.xlsx" in names and len(names) >= 5, f"zip par propriétaire : {len(names)} fichiers")

    # 7. espaces séparés
    pg.goto(B + "/#/historique"); pg.wait_for_selector("main h1")
    ok(pg.locator("main tbody tr").count() == 1, "historique de Client Test : 1 analyse")
    pg.select_option("#space-sel", label="Mon espace"); pg.wait_for_timeout(600)
    pg.goto(B + "/#/historique"); pg.wait_for_selector("main h1")
    ok(pg.locator("main tbody tr").count() == n_hist, "Mon espace : historique inchangé")
    pg.goto(B + f"/#/a/{aid}"); pg.wait_for_selector(".kpi"); pg.wait_for_timeout(300)
    ok(pg.locator("#space-sel option:checked").inner_text() == SPACE, "ouvrir une analyse bascule sur son espace")

    # 8. suppression de l'espace (le nom est demandé)
    pg.goto(B + "/#/espaces"); pg.wait_for_selector(".space")
    pg.screenshot(path="/s/out/v13-espaces.png", full_page=True)
    pg.click(f".space:has-text('{SPACE}') [data-del]"); pg.wait_for_timeout(800)
    ok(pg.locator(f".space:has-text('{SPACE}')").count() == 0, "espace supprimé")
    ok(pg.locator("#space-sel option:checked").inner_text() != SPACE, "sélecteur revenu sur un espace existant")

    ok(not errs, "aucune erreur dans la console" + (f" : {errs}" if errs else ""))
    br.close()
print(f"\n{'TOUT EST BON' if not fails else str(len(fails)) + ' ÉCHEC(S)'}")
