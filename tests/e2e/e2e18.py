"""Parcours 1.8 : connexion, équipe (administrateur), membre sans droits d'administration.
Serveur lancé SANS DEFAULT_LANG (anglais), même mode d'emploi que e2e.py."""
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


with sync_playwright() as p:
    br = p.chromium.launch()
    pg = br.new_page(viewport={"width": 1280, "height": 800})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/#/mots-cles"); pg.wait_for_selector("#lg-email")
    ok("Sign in" in pg.inner_text("body"), "login screen in English")
    pg.screenshot(path="/s/out/v18-login.png")
    login(pg, "admin@example.test", "wrong-password"); pg.wait_for_timeout(600)
    ok("Incorrect" in pg.inner_text("#lg-err"), "wrong password refused : " + pg.inner_text("#lg-err"))
    login(pg, "admin@example.test", "test-admin-password"); pg.wait_for_selector("#user-pick:not([hidden])")
    ok(pg.is_visible("#nav-team"), "admin sees the Team menu")
    pg.goto(B + "/#/equipe"); pg.wait_for_selector("#u-add")
    pg.fill("#u-email", "member@example.test"); pg.fill("#u-name", "Test member"); pg.fill("#u-pw", "member-password-1")
    pg.click("#u-add button"); pg.wait_for_timeout(800)
    ok("member@example.test" in pg.inner_text("#view"), "member added")
    pg.screenshot(path="/s/out/v18-team.png", full_page=True)

    m = br.new_page(viewport={"width": 1280, "height": 800})
    m.on("pageerror", lambda e: errs.append(str(e)))
    login(m, "member@example.test", "member-password-1"); m.wait_for_selector("#user-pick:not([hidden])")
    ok(not m.is_visible("#nav-team"), "member does not see the Team menu")
    m.goto(B + "/#/config"); m.wait_for_selector("#lang-sel"); m.wait_for_timeout(300)
    ok(m.is_disabled("#lang-sel") and not m.query_selector("#model"), "settings: language read-only, no Claude for a member without access")
    m.goto(B + "/#/compte"); m.wait_for_selector("#pw-form")
    m.fill("#pw-cur", "member-password-1"); m.fill("#pw-new", "member-password-2"); m.click("#pw-form button"); m.wait_for_timeout(800)
    ok("changed" in m.inner_text("#toast"), "member changed own password")
    m.click("#logout"); m.wait_for_selector("#lg-email")
    ok(True, "signed out")
    ok(not errs, "no page error" + (f" : {errs}" if errs else ""))
    br.close()
print(f"\n{'TOUT EST BON' if not fails else str(len(fails)) + ' ÉCHEC(S)'}")
