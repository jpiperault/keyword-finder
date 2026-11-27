"""Parcours 1.9 : accès à Claude activé compte par compte (serveur en anglais, base vide, ex1.csv)."""
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:8099"
errs = []; fails = []


def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
    if not cond:
        fails.append(msg)


def login(page, email, password):
    page.goto(B + "/"); page.wait_for_selector("#lg-email")
    page.fill("#lg-email", email); page.fill("#lg-pw", password); page.click("#login-form button")
    page.wait_for_selector("#user-pick:not([hidden])")


def claude_bits(page):
    """Éléments Claude visibles sur la page."""
    return [s for s in ("#ai", "#ask", "#ai-cls", "#sg-ai", "#rp-sum", "[data-f=context]", "#model") if page.is_visible(s)]


with sync_playwright() as p:
    br = p.chromium.launch()
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "admin@example.test", "test-admin-password")
    pg.goto(B + "/#/analyser"); pg.wait_for_selector("#file", state="attached")
    pg.set_input_files("#file", "/s/ex1.csv"); pg.wait_for_selector(".kpi", timeout=60000); pg.wait_for_timeout(1200)
    aid = int(pg.url.split("/")[-1])
    ok(pg.is_visible("#ai") and pg.is_visible("#ask"), "admin (existing account) still has the Claude assistant")

    pg.goto(B + "/#/equipe"); pg.wait_for_selector("#u-add")
    ok(not pg.is_checked("#u-claude"), "new account: Claude unchecked by default")
    pg.fill("#u-email", "nc@example.test"); pg.fill("#u-pw", "member-password-1")
    pg.click("#u-add button"); pg.wait_for_timeout(800)
    row = pg.locator("tr", has_text="nc@example.test")
    ok(not row.locator("[data-claude]").is_checked(), "team table: Claude off for the new member")
    pg.screenshot(path="/s/out/v19-team.png", full_page=True)

    m = br.new_page(viewport={"width": 1280, "height": 900})
    m.on("pageerror", lambda e: errs.append(str(e)))
    msgs = []
    m.on("console", lambda c: msgs.append(c.text) if c.type == "error" else None)
    login(m, "nc@example.test", "member-password-1")
    m.goto(B + f"/#/a/{aid}"); m.wait_for_selector(".kpi"); m.wait_for_timeout(1200)
    ok(claude_bits(m) == [] and "Claude assistant" not in m.inner_text("#view"), f"dashboard without Claude : {claude_bits(m)}")
    m.screenshot(path="/s/out/v19-dash-noclaude.png", full_page=True)
    m.click("#report"); m.wait_for_selector("#rp-go")
    ok(not m.is_visible("#rp-sum"), "report: no Claude summary option"); m.click("[data-close]")
    m.click("#sg-terms"); m.wait_for_timeout(2500)
    ok(not m.is_visible("#sg-ai"), "words to add: no « Sort with Claude »"); m.keyboard.press("Escape"); m.wait_for_timeout(300)
    for route in ("#/mots-cles", "#/espaces", "#/config"):
        m.goto(B + "/" + route); m.wait_for_timeout(900)
        ok(claude_bits(m) == [], f"{route} without Claude : {claude_bits(m)}")
    ok("not enabled for your account" in m.inner_text("#view"), "settings: explains Claude is not enabled")
    m.screenshot(path="/s/out/v19-config-noclaude.png", full_page=True)
    ok(not [x for x in msgs if "403" in x], f"no 403 call from the interface : {msgs}")

    # l'administrateur active Claude pour ce compte
    pg.goto(B + "/#/equipe"); pg.wait_for_selector("#u-add")
    pg.locator("tr", has_text="nc@example.test").locator("[data-claude]").check(); pg.wait_for_timeout(800)
    ok(pg.locator("tr", has_text="nc@example.test").locator("[data-claude]").is_checked(), "admin enabled Claude")
    m.goto(B + f"/#/a/{aid}"); m.reload(); m.wait_for_selector(".kpi"); m.wait_for_timeout(1200)
    ok(m.is_visible("#ai") and m.is_visible("#ask"), "member now sees the Claude assistant")
    m.goto(B + "/#/config"); m.wait_for_selector("#model")
    ok(m.is_disabled("#model"), "member sees Claude settings read-only")
    ok(not errs, "no page error" + (f" : {errs}" if errs else ""))
    br.close()
print(f"\n{'TOUT EST BON' if not fails else str(len(fails)) + ' ÉCHEC(S)'}")
