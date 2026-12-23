import plistlib
import re
import sys

import pytest

from reader import cli, devices


def test_code_prints_working_code(con, capsys):
    cli.main(["code"])
    code = re.search(r"\d{3} ?\d{3}", capsys.readouterr().out).group()
    assert devices.login(con, code, "iPhone", 0)


def test_addresses(monkeypatch):
    monkeypatch.setattr(cli, "_ip_towards", {"192.0.2.1": "192.168.1.20", "100.100.100.100": "100.71.2.3"}.get)
    assert cli.addresses() == [("Дома", "http://192.168.1.20:8780"), ("Через Tailscale", "http://100.71.2.3:8780")]


def test_addresses_without_tailscale(monkeypatch):
    monkeypatch.setattr(cli, "_ip_towards", lambda target: "192.168.1.20")
    assert cli.addresses() == [("Дома", "http://192.168.1.20:8780")]


def test_addresses_without_network(monkeypatch):
    monkeypatch.setattr(cli, "_ip_towards", lambda target: None)
    assert cli.addresses() == [("На этом компьютере", "http://127.0.0.1:8780")]


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """launchctl, который только записывает команды."""
    calls = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(cli, "AGENT", tmp_path / "LaunchAgents" / "com.deutsch-reader.server.plist")
    monkeypatch.setattr(cli, "_launchctl", lambda *a: calls.append(a) or 0)
    return calls


def test_autostart_writes_agent(mac, data, capsys):
    cli.main(["autostart"])
    agent = plistlib.loads(cli.AGENT.read_bytes())
    assert agent["Label"] == "com.deutsch-reader.server"
    assert agent["ProgramArguments"] == [sys.executable, "-m", "reader.cli", "serve"]
    assert agent["RunAtLoad"] and agent["KeepAlive"]
    assert agent["EnvironmentVariables"]["READER_DATA"] == str(data)
    assert [c[0] for c in mac] == ["bootout", "bootstrap"]


def test_autostart_off_removes_agent(mac, data, capsys):
    cli.main(["autostart"])
    cli.main(["autostart", "off"])
    assert not cli.AGENT.exists() and mac[-1][0] == "bootout"


def test_autostart_needs_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit, match="Mac"):
        cli.main(["autostart"])


def test_status_when_stopped(monkeypatch, data, capsys):
    monkeypatch.setattr(cli, "PORT", 1)
    cli.main(["status"])
    assert "не работает" in capsys.readouterr().out


def test_serve_refuses_busy_port(monkeypatch, data):
    monkeypatch.setattr(cli, "_answers", lambda: True)
    with pytest.raises(SystemExit, match="уже работает"):
        cli.main(["serve"])
