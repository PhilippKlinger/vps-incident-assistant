import json
from pathlib import Path

import pytest

from assistant.config import SettingsError, load_config, load_settings
from assistant.probe import probe_allowed

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.toml"

MANDATORY = {
    "WEBHOOK_SECRET": "w",
    "GITHUB_READ_TOKEN": "r",
    "GITHUB_ISSUE_TOKEN": "i",
    "ISSUE_REPO": "owner/repo",
    "TELEGRAM_BOT_TOKEN": "t",
    "TELEGRAM_CHAT_ID": "1",
    "BEDROCK_REGION": "eu-north-1",
    "BEDROCK_MODEL": "eu.vendor.model-v1:0",
    "AWS_BEARER_TOKEN_BEDROCK": "b",
}


def test_project_for_known_monitor():
    project = load_config(CONFIG_PATH).project_for("Videoflix · API")
    assert project.name == "videoflix"
    assert project.llm is True


def test_project_for_unknown_monitor():
    project = load_config(CONFIG_PATH).project_for("Neu")
    assert project.name == "unknown"
    assert project.llm is False


def test_load_config_reads_llm_switch():
    config = load_config(CONFIG_PATH)
    assert config.llm_enabled is True
    assert config.llm_max_runs_per_hour == 6
    assert config.merge_window_minutes == 10


def test_load_config_maps_all_monitors():
    config = load_config(CONFIG_PATH)
    assert config.project_for("Statusseite").name == "status"
    assert config.project_for("Portfolio").llm is False
    assert config.project_for("Neuro Check-in · Web").name == "neuro-check-in"
    assert config.project_for("Blog").repos == ()


def test_load_config_reads_probe_hosts():
    config = load_config(CONFIG_PATH)
    assert config.project_for("Videoflix · API").probe_hosts == ("videoflix.philipp-klinger.com",)
    assert config.project_for("Statusseite").probe_hosts == ("status.philipp-klinger.com",)
    assert config.project_for("Neu").probe_hosts == ()


def test_every_project_lists_probe_hosts_in_a_form_that_matches():
    for project in load_config(CONFIG_PATH).projects:
        assert project.probe_hosts, project.name
        # A scheme, a path or upper case in the entry would never match a URL.
        for host in project.probe_hosts:
            assert probe_allowed(f"https://{host}/", project.probe_hosts), host


def test_monitored_url_of_the_webhook_fixture_is_allowed():
    fixture = CONFIG_PATH.parent / "tests" / "fixtures" / "kuma_down.json"
    monitor = json.loads(fixture.read_text(encoding="utf-8"))["monitor"]
    project = load_config(CONFIG_PATH).project_for(monitor["name"])
    assert probe_allowed(monitor["url"], project.probe_hosts)


def test_monitor_urls_belong_to_a_monitor_and_are_allowed():
    projects = load_config(CONFIG_PATH).projects
    for project in projects:
        for name, url in project.monitor_urls:
            assert name in project.monitors
            assert probe_allowed(url, project.probe_hosts), url
    videoflix = next(p for p in projects if p.name == "videoflix")
    assert [name for name, _ in videoflix.monitor_urls] == list(videoflix.monitors)


def test_load_settings_lists_all_missing():
    with pytest.raises(SettingsError) as error:
        load_settings({})
    for name in MANDATORY:
        assert name in str(error.value)


def test_load_settings_treats_empty_as_missing():
    with pytest.raises(SettingsError, match="WEBHOOK_SECRET"):
        load_settings({**MANDATORY, "WEBHOOK_SECRET": ""})


def test_settings_reads_bedrock_values():
    settings = load_settings(MANDATORY)
    assert settings.bedrock_region == "eu-north-1"
    assert settings.bedrock_model == "eu.vendor.model-v1:0"
    assert settings.bedrock_token == "b"
    assert settings.issue_repo == "owner/repo"
