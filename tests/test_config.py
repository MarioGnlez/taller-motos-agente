from taller_agent.config import ROOT, Settings, get_settings


def test_root_contains_pyproject():
    assert (ROOT / "pyproject.toml").is_file()


def test_settings_load_without_env_values():
    settings = get_settings()
    assert isinstance(settings.openrouter_model, str)


def test_paid_key_takes_priority_over_the_free_one():
    s = Settings(_env_file=None, openrouter_api_key="gratis", openrouter_paid_api_key="pago")
    assert s.openrouter_api_key == "pago"
    assert Settings(_env_file=None, openrouter_api_key="gratis").openrouter_api_key == "gratis"
