from taller_agent.config import ROOT, get_settings


def test_root_contains_pyproject():
    assert (ROOT / "pyproject.toml").is_file()


def test_settings_load_without_env_values():
    settings = get_settings()
    assert isinstance(settings.openrouter_model, str)
