"""Parcours navigateur complet de Repérage mots-clés (Playwright, 25 vérifications).

Mode d'emploi (depuis /root/motscles, dossier de travail W contenant ce script, mock_anthropic.py,
ex1.csv et ex2.csv - deux exports proches, par ex. docs/exemple/export-exemple.csv et une variante - et out/) :
  docker build -t motscles:dev .
  docker run -d --name motscles-e2e --network host -u 0 -e DATA_DIR=/tmp/d \
    -e ANTHROPIC_BASE_URL=http://127.0.0.1:8098 -v W:/s:ro motscles:dev \
    sh -c "python /s/mock_anthropic.py 8098 & uvicorn app.main:app --host 127.0.0.1 --port 8099"
  docker run --rm --network host -v W:/s mcr.microsoft.com/playwright/python:v1.49.1-noble \
    sh -c "pip install -q playwright==1.49.1 && python -I /s/e2e.py"
  docker rm -f motscles-e2e
La clé à saisir est « sk-ant-mock-1234 » (acceptée par le faux serveur uniquement).
"""
import time, re
from playwright.sync_api import sync_playwright
B="http://127.0.0.1:8099"
def login(page, email="admin@example.test", password="test-admin-password"):
    """1.8 : connexion obligatoire (compte administrateur du serveur de test)."""
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")
    return page

errs=[]; dialogs=[]
def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
with sync_playwright() as p:
    br=p.chromium.launch(); pg=br.new_page(viewport={"width":1440,"height":1000})
    login(pg)
    pg.on("console", lambda m: m.type=="error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    def on_dialog(d):
        dialogs.append(d.message[:60]); d.accept("à vérifier avec la DRH" if d.type=="prompt" else None)
    pg.on("dialog", on_dialog)
    # 1. configuration
    pg.goto(B+"/#/config"); pg.wait_for_selector("#key")
    pg.fill("#key","sk-ant-mock-1234"); pg.fill("#ctx","Mairie de 40 agents"); pg.click("#save"); pg.wait_for_timeout(700)
    ok("…1234" in pg.inner_text("main"), "clé enregistrée et masquée")
    pg.click("#test"); pg.wait_for_selector("#test-res >> text=Connexion réussie", timeout=15000); ok(True, "test de connexion : " + pg.inner_text("#test-res"))
    # 2. deux analyses
    for f in ("/s/ex1.csv","/s/ex2.csv"):
        pg.goto(B+"/#/analyser"); pg.set_input_files("#file", f); pg.wait_for_selector(".kpi", timeout=60000)
    aid = pg.url.split("/")[-1]
    pg.wait_for_selector("#xlsx a", timeout=60000)
    n_cards = pg.locator(".card.chart").count(); ok(n_cards >= 9, f"graphiques affichés : {n_cards}")
    ok(pg.locator("#b-owner .bar").count() > 0 and pg.locator(".cols").count() >= 2, "propriétaires + colonnes (accès/dates/risque)")
    pg.hover("#b-kw .bar >> nth=0"); pg.wait_for_timeout(150); ok(pg.locator(".tip.on").count()==1, "infobulle : " + pg.inner_text(".tip").replace("\n"," "))
    pg.click(".card.chart >> nth=0 >> button.link"); ok(pg.locator(".ctable:visible").count()==1, "vue tableau d'un graphique")
    pg.screenshot(path="/s/out/v12-dash-full.png", full_page=True)
    # 3. Claude : mots-clés
    def wait_rerun(n_before):
        for _ in range(100):
            if len(dialogs) > n_before: break
            pg.wait_for_timeout(100)
        pg.wait_for_timeout(1500); pg.wait_for_selector("#xlsx a", timeout=90000); pg.wait_for_timeout(300)
    def run_ai(kind):
        pg.click(f".ai-card[data-kind={kind}] .go"); pg.wait_for_selector(".modal #send"); txt=pg.inner_text(".modal")
        pg.click(".modal #send"); return txt
    pv = run_ai("keywords"); ok("Pas envoyé" in pv and "Coût estimé" in pv, "aperçu avant envoi (mots-clés)")
    pg.wait_for_selector(".modal >> text=Mots-clés suggérés", timeout=60000)
    rows = pg.locator(".modal tbody tr").count(); ok(rows == 2, f"suggestions affichées (doublon écarté) : {rows}")
    det = pg.inner_text(".modal tbody tr >> nth=0 >> td >> nth=4"); ok(int(det.replace("\u202f","").replace(" ",""))>0, f"lignes en plus calculées : {det}")
    pg.screenshot(path="/s/out/v12-ai-keywords.png")
    nd=len(dialogs); pg.click(".modal #apply"); wait_rerun(nd)
    ok(any("Relancer" in d for d in dialogs), "proposition de relance après ajout")
    # 4. faux positifs
    run_ai("false_pos"); pg.wait_for_selector(".modal >> text=Faux positifs", timeout=60000)
    ok(pg.locator(".modal .verdict.problematique").count()==1, "verdicts par mot-clé")
    pg.screenshot(path="/s/out/v12-ai-fp.png")
    nd=len(dialogs); pg.click(".modal #apply"); wait_rerun(nd)
    # 5. sensibilité
    run_ai("levels"); pg.wait_for_selector("text=Sensibilité évaluée", timeout=60000); pg.wait_for_selector("#see-levels", timeout=30000)
    el = pg.inner_text(".kpi >> nth=3"); ok(not el.startswith("0"), "lignes de sensibilité élevée : " + el.replace("\n"," "))
    pg.click("#see-levels"); pg.wait_for_selector(".modal select"); pg.select_option(".modal select >> nth=0", "faible"); pg.wait_for_timeout(400)
    pg.click(".modal [data-close]"); pg.wait_for_timeout(1500)
    # 6. synthèse
    run_ai("summary"); pg.wait_for_selector(".modal .md h3", timeout=60000); ok("Recommandations" in pg.inner_text(".modal .md"), "synthèse rendue")
    pg.click(".modal [data-close]")
    # 7. lignes : suivi, note, tri, exclusion de dossier
    pg.select_option("#f-sort","risque"); pg.wait_for_timeout(500)
    r1 = pg.inner_text("#rows tbody tr >> nth=0 >> .risk"); r2 = pg.inner_text("#rows tbody tr >> nth=5 >> .risk"); ok(int(r1)>=int(r2), f"tri par risque {r1} ≥ {r2}")
    pg.select_option("#rows select.review >> nth=0", "faux_positif"); pg.wait_for_timeout(300)
    pg.click("#rows [data-note] >> nth=1"); pg.wait_for_timeout(500); ok("à vérifier" in pg.inner_text("#rows"), "note enregistrée")
    pg.select_option("#f-review","faux_positif"); pg.wait_for_timeout(500); ok(pg.locator("#rows tbody tr").count() >= 1 and len(set(pg.locator("#rows div.path").all_inner_texts())) == 1, "filtre suivi (même chemin) : " + pg.inner_text(".pager").split("\n")[0])
    pg.select_option("#f-review",""); pg.wait_for_timeout(400)
    pg.click("#bulk [data-bulk=vu]"); pg.wait_for_timeout(800)
    pg.click("#rows [data-dir] >> nth=0"); pg.wait_for_selector(".modal input[name=dir]")
    chosen = pg.locator(".modal input[name=dir]").nth(1).get_attribute("value"); pg.locator(".modal input[name=dir]").nth(1).check()
    nd=len(dialogs); pg.click(".modal #go"); wait_rerun(nd)
    ok(any(n.startswith("dossier") for n in pg.locator("#b-neg .bar .txt").all_inner_texts()), "exclusion de dossier appliquée : " + chosen)
    pg.screenshot(path="/s/out/v12-dash-after.png", full_page=True)
    for name, sel in (("top", "h1"), ("mots", ".section-title >> nth=0"), ("risque", ".section-title >> nth=1"), ("claude", ".section-title >> nth=2"), ("lignes", "#lines")):
        pg.locator(sel).scroll_into_view_if_needed(); pg.evaluate("s => document.querySelector(s) && 0", "x")
        pg.locator(sel).evaluate("e => e.scrollIntoView({block:'start'})"); pg.wait_for_timeout(200)
        pg.screenshot(path=f"/s/out/v12-{name}.png")
    # 8. page mots-clés
    pg.goto(B+"/#/mots-cles"); pg.wait_for_selector("#dir tbody tr")
    ok(pg.locator("#dir tbody tr").count()==1, "dossier exclu listé dans Mots-clés")
    pg.fill("#t-path", chosen + "/facture.pdf")
    try: pg.wait_for_function("() => document.querySelector('#t-res').innerText.includes('Exclu')", timeout=5000)
    except Exception: pass
    ok("Exclu" in pg.inner_text("#t-res"), "test de chemin dans un dossier exclu : " + pg.inner_text("#t-res").replace("\n", " ")[:120])
    ok("Visuels" in [pg.locator("#pos .term").nth(i).input_value() for i in range(pg.locator("#pos .term").count())], "suggestion Claude ajoutée aux mots-clés")
    ok([pg.locator("#neg .term").nth(i).input_value().lower() for i in range(pg.locator("#neg .term").count())].count("synchro")==1, "« Synchro » déjà présent : pas de doublon")
    # 9. comparaison
    pg.goto(B+"/#/comparer"); pg.wait_for_selector(".kpi")
    ok("+" in pg.inner_text(".kpi >> nth=1"), "comparaison : " + " | ".join(t.replace("\n"," ") for t in pg.locator(".kpi").all_inner_texts()))
    pg.select_option("#kind","gone"); pg.wait_for_timeout(500); ok(pg.locator("#crows tbody tr").count()>0, "lignes disparues listées")
    pg.screenshot(path="/s/out/v12-compare.png", full_page=True)
    pg.goto(B+"/#/config"); pg.wait_for_selector("table"); ok(pg.locator("tbody tr").count()>=5, f"journal des appels : {pg.locator('tbody tr').count()} lignes")
    pg.screenshot(path="/s/out/v12-config.png", full_page=True)
    m = login(br.new_page(viewport={"width":390,"height":844})); m.goto(B+"/#/a/"+aid); m.wait_for_selector("#rows tbody tr", timeout=30000)
    ok(not m.evaluate("document.documentElement.scrollWidth > innerWidth"), "pas de défilement horizontal sur mobile")
    m.screenshot(path="/s/out/v12-mobile.png", full_page=False)
    br.close()
print("erreurs console:", errs)
