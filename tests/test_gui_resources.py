import os
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QPixmap, QTextDocument
from PySide6.QtWidgets import QApplication, QTextBrowser

import useorlose
from useorlose_gui import main_window
from useorlose_gui.resources import asset_file, help_base_url, help_file, window_icon

UPDATE_CHECK_DISCLOSURE = (
    "By default, while Use or Lose Calendar is open, it checks GitHub for updates at most once "
    "every 24 hours; to turn off automatic checks, go to File → Preferences, clear the "
    "“Check for updates automatically” box, and select Save."
)


def test_gui_resource_helpers_find_packaged_files():
    assert help_file("about-useorlose-calendar.html").is_file()
    assert asset_file("useorlose-logo.png").is_file()
    assert asset_file("use-or-lose-icon.ico").is_file()


def test_about_template_identifies_author_and_official_website_without_email():
    about = help_file("about-useorlose-calendar.html").read_text(encoding="utf-8")

    assert "Joshua Guthrie" in about
    assert "{{VERSION}}" in about
    assert "{{OFFICIAL_PROJECT_URL}}" in about
    assert "useorloseapp.com" not in about  # the URL is bound at runtime, not stored
    assert "@" not in about


def test_rendered_about_binds_runtime_version_and_official_url(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    monkeypatch.setattr(useorlose, "__version__", "9.9.9-testbuild")
    path = help_file("about-useorlose-calendar.html")

    rendered = main_window.render_about_html(path)
    assert "Version 9.9.9-testbuild" in rendered
    assert "https://useorloseapp.com/" in rendered
    assert "{{" not in rendered
    assert "0.2.1" not in rendered
    assert "westmouthbay" not in rendered
    assert '<a href="https://useorloseapp.com/">https://useorloseapp.com/</a>' in rendered

    # The real About browser population registers the logo resource and the
    # local base URL, then renders the bound template.
    about_browser = QTextBrowser()
    main_window.populate_help_browser(about_browser, "about-useorlose-calendar.html", path)
    assert "Version 9.9.9-testbuild" in about_browser.toPlainText()
    assert "https://useorloseapp.com/" in about_browser.toPlainText()
    logo_resource = about_browser.document().resource(
        QTextDocument.ImageResource, QUrl("qrc:/about-useorlose-calendar-logo")
    )
    assert isinstance(logo_resource, QPixmap)
    assert logo_resource.isNull() is False
    assert about_browser.document().baseUrl() == help_base_url("about-useorlose-calendar.html")


def test_rendered_about_discloses_update_checks_before_the_license(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None

    monkeypatch.setattr(useorlose, "__version__", "9.9.9-testbuild")
    path = help_file("about-useorlose-calendar.html")
    rendered = main_window.render_about_html(path)

    # The exact update-check disclosure appears before the license line,
    # and the existing version and project link still render.
    assert UPDATE_CHECK_DISCLOSURE in rendered
    assert rendered.index(UPDATE_CHECK_DISCLOSURE) < rendered.index("License: MIT")
    assert "{{" not in rendered
    assert "Version 9.9.9-testbuild" in rendered
    assert '<a href="https://useorloseapp.com/">https://useorloseapp.com/</a>' in rendered

    # The populated browser shows the same sentence as visible text.
    about_browser = QTextBrowser()
    main_window.populate_help_browser(about_browser, "about-useorlose-calendar.html", path)
    assert UPDATE_CHECK_DISCLOSURE in about_browser.toPlainText()


def test_rendered_about_escapes_version_and_url_values(monkeypatch, tmp_path: Path):
    template = help_file("about-useorlose-calendar.html").read_text(encoding="utf-8")
    tampered = tmp_path / "about.html"
    tampered.write_text(template, encoding="utf-8")

    monkeypatch.setattr(useorlose, "__version__", "<script>alert('x')</script>")
    monkeypatch.setattr(
        main_window,
        "OFFICIAL_PROJECT_URL",
        'https://evil.example/" onmouseover="alert(1)&x=1',
    )
    rendered = main_window.render_about_html(tampered)

    # The version lands in a text node; angle brackets must not survive.
    assert "&lt;script&gt;" in rendered
    assert "<script>alert" not in rendered

    # The URL lands in both the href attribute and the link text. Quotes,
    # angle brackets, and the ampersand must be escaped in each position.
    assert '" onmouseover="alert' not in rendered
    assert "&quot; onmouseover=&quot;alert" in rendered
    assert "&amp;" in rendered
    assert rendered.count("&quot; onmouseover=&quot;alert(1)&amp;x=1") == 2


def test_gui_window_icon_loads_from_asset():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert app is not None
    assert window_icon().isNull() is False


def test_gui_resource_helpers_use_pyinstaller_meipass(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("useorlose_gui.resources.sys._MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "assets").mkdir()
    (tmp_path / "help").mkdir()
    (tmp_path / "assets" / "useorlose-logo.png").write_bytes(b"logo")
    (tmp_path / "assets" / "use-or-lose-icon.ico").write_bytes(b"icon")
    (tmp_path / "help" / "about-useorlose-calendar.html").write_text("about", encoding="utf-8")

    assert help_file("about-useorlose-calendar.html") == tmp_path / "help" / "about-useorlose-calendar.html"
    assert asset_file("useorlose-logo.png") == tmp_path / "assets" / "useorlose-logo.png"
    assert asset_file("use-or-lose-icon.ico") == tmp_path / "assets" / "use-or-lose-icon.ico"
