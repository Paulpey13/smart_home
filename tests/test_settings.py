from assistant.settings import Settings


def test_settings_load_and_reload():
    settings = Settings()
    assert isinstance(settings.devices, dict)
    assert isinstance(settings.scenes, dict)
    assert isinstance(settings.claps, dict)
    assert hasattr(settings, "mistral_api_key")
    assert settings.db_path.name.endswith(".db")
    settings.reload_home()
    assert isinstance(settings.devices, dict)


def test_clap_actions_have_at_least_two_claps():
    settings = Settings()
    for count in (settings.claps.get("actions") or {}):
        assert int(count) >= 2, "single-clap actions are not supported"
