from app.core.config import get_settings


def test_settings_loads():
    s = get_settings()
    assert s.app_name == "AI Dev Hub"
