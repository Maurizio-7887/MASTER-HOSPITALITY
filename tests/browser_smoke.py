"""Chromium smoke test against an isolated local application."""
from threading import Thread
from tempfile import TemporaryDirectory
from pathlib import Path
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

def main():
    from app import create_app
    with TemporaryDirectory() as tmp:
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(Path(tmp)/"browser.db"),
                          "ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "browser-ci-password",
                          "SESSION_COOKIE_SECURE": False})
        server = make_server("127.0.0.1", 0, app)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for width, height in [(1366,768),(390,844)]:
                    page = browser.new_page(viewport={"width":width,"height":height})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    response = page.goto(base + "/login")
                    assert response.status == 200
                    page.locator('input[name="username"]').fill("admin")
                    page.locator('input[name="password"]').fill("browser-ci-password")
                    page.locator('form').filter(has=page.locator('input[name="password"]')).locator('button[type="submit"],button:not([type]),input[type="submit"]').first.click()
                    page.wait_for_load_state("networkidle")
                    assert "/login" not in page.url, page.url
                    for path in ["/docente","/oggi","/housekeeping"]:
                        response = page.goto(base + path)
                        assert response.status == 200, path
                        assert "/login" not in page.url
                        assert page.locator("body").inner_text().strip()
                        page.screenshot(path=f"browser-{width}-{path.strip('/').replace('/','-')}.png", full_page=True)
                    assert not errors, errors
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=10)

if __name__ == "__main__":
    main()
