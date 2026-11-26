"""Vérifie la syntaxe des fichiers JS de static/ dans Chromium (pas de node sur le serveur).
docker run --rm -v /root/motscles/app/static:/st:ro -v /root/motscles/tests/e2e:/e:ro mcr.microsoft.com/playwright/python:v1.49.1-noble sh -c "pip install -q playwright==1.49.1 && python -I /e/jscheck.py"
"""
import glob
from playwright.sync_api import sync_playwright

bad = 0
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page()
    for f in sorted(glob.glob("/st/*.js") + glob.glob("/st/i18n/*.js")):
        src = open(f, encoding="utf-8").read()
        err = pg.evaluate("(s) => { try { new Function(s); return ''; } catch (e) { return String(e); } }", src)
        print(("OK   " if not err else "ERREUR ") + f + (" : " + err if err else ""))
        bad += bool(err)
    br.close()
print("TOUT EST BON" if not bad else f"{bad} fichier(s) en erreur")
