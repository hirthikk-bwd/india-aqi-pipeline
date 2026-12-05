from pathlib import Path


def test_dashboard_assets_exist_and_include_responsive_styles():
    web_dir = Path(__file__).resolve().parents[1] / "aqi" / "web"

    assert (web_dir / "index.html").is_file()
    assert (web_dir / "app.js").is_file()
    stylesheet = (web_dir / "styles.css").read_text(encoding="utf-8")
    assert "@media (max-width: 780px)" in stylesheet
    assert "prefers-reduced-motion" in stylesheet
