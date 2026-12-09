"""The laptop install scripts: valid shell, Arch ones use pacman (never apt) and keep the firewall rule."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

LINUX = Path(__file__).resolve().parents[1] / "deploy" / "linux"
SCRIPTS = ["install.sh", "install-arch.sh", "tracker-arch.sh", "argus-update.sh", "auto-update.sh",
           "console-setup.sh", "lifehub-link.sh"]


@pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None,
                    reason="needs a real bash (Windows only has WSL, often with no distro); Linux CI checks these")
@pytest.mark.parametrize("name", SCRIPTS)
def test_scripts_parse(name):
    script = (LINUX / name).read_bytes().replace(b"\r\n", b"\n")
    r = subprocess.run(["bash", "-n"], input=script, capture_output=True)
    assert r.returncode == 0, r.stderr.decode(errors="replace")


def test_arch_install_uses_pacman_and_stays_lean():
    text = (LINUX / "install-arch.sh").read_text()
    assert "pacman" in text and "apt-get" not in text and "unattended" not in text   # you update Arch by hand
    assert "-Syu" in text and "pacman -Sy " not in text                              # no partial upgrades
    assert "ufw allow in on tailscale0" in text and "ufw allow 22/tcp" in text      # only Tailscale and SSH
    assert "HandleLidSwitch=ignore" in text
    assert 'cd "$DIR"' in text
    assert "sudo -u argus" not in text          # -H: otherwise uv and pip read the caller's home and fail


def test_tracker_script_binds_to_localhost_only():
    text = (LINUX / "tracker-arch.sh").read_text()
    assert "PORT=127.0.0.1:8282" in text and "--https=8443" in text


def test_the_laptop_updates_itself_and_rolls_back():
    timer = (LINUX / "argus-update.timer").read_text()
    unit = (LINUX / "argus-update.service").read_text()
    assert "OnUnitActiveSec=5min" in timer and "WantedBy=timers.target" in timer
    assert "User=argus" in unit and "ExecStart=/usr/bin/bash /opt/argus/deploy/linux/argus-update.sh" in unit
    assert "NoNewPrivileges=true" not in unit  # it restarts the services through the installer's one sudo rule
    upd = (LINUX / "argus-update.sh").read_text()
    assert "trap rollback ERR" in upd and 'exit 0   # nothing merged' in upd
    setup = (LINUX / "auto-update.sh").read_text()
    assert "deploy-key add" in setup and "enable --now argus-update.timer" in setup and "sudo -u argus" not in setup


def test_the_pc_never_runs_a_second_argus_and_ci_stays_small():
    root = LINUX.parents[1]
    dev = (root / "scripts" / "dev.ps1").read_text(encoding="utf-8")
    assert 'Get-ScheduledTask -TaskName "Argus PC worker"' in dev and "pc-worker.ps1\") restart" in dev
    assert '$env:ARGUS_MERGE_LOCAL -eq "1"' in dev and "--admin" in dev
    import yaml

    ci = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert "'[\"3.12\"]'" in ci["jobs"]["test"]["strategy"]["matrix"]["python"]  # PRs: one Python per OS


def test_the_console_opens_at_login_in_hyprland_and_can_be_turned_off(tmp_path):
    text = (LINUX / "console-setup.sh").read_text()
    assert "exec-once = [workspace" in text and "kitty" in text and "tmux" in text and "pacman -S --needed" in text
    assert "[console]" in text and "apt-get" not in text and "sudo -u argus" not in text

    if sys.platform == "win32" or shutil.which("bash") is None:
        return
    hypr = tmp_path / "hypr"
    hypr.mkdir()
    conf = hypr / "hyprland.conf"
    conf.write_text("monitor=,preferred,auto,1\n# argus console (console-setup.sh; remove with: off)\n"
                    "exec-once = [workspace 9 silent] /home/x/.local/bin/argus-console\nbind = SUPER, Q, killactive\n")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(LINUX / "console-setup.sh"), "off"], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert conf.read_text() == "monitor=,preferred,auto,1\nbind = SUPER, Q, killactive\n"  # only its own two lines


def test_every_waiting_step_of_the_update_has_a_time_limit():
    """A run systemd kills after the reset left new code checked out but not installed (2026-11-18 20:15)."""
    upd = (LINUX / "argus-update.sh").read_text()
    assert "timeout 120 git fetch" in upd and "timeout 360 .venv/bin/pip install" in upd
    assert "timeout 120 .venv/bin/python -m argus --check" in upd and "curl -fsS --max-time 180 -X POST" in upd
    assert 'curl -fsS --max-time 3 "$url/health"' in upd
    assert "trap on_term TERM" in upd and "reset_done=1" in upd
    unit = (LINUX / "argus-update.service").read_text()
    assert "TimeoutStartSec=15min" in unit  # 120 + 180 + 360 + 120 + restart + 30 s of health checks fit inside


def test_life_hub_link_keeps_argus_to_docker_and_never_prints_the_token():
    text = (LINUX / "lifehub-link.sh").read_text()
    assert "ufw allow from 172.16.0.0/12 to any port" in text  # only Docker's networks
    assert 'ufw deny "$PORT"/tcp' in text  # everything else from outside stays out
    stop = text.split("ufw isn't active")[1].splitlines()
    assert stop[1].strip() == "exit 1"  # never 0.0.0.0 without the firewall
    for line in text.splitlines():
        if line.lstrip().startswith(("echo", "printf")) and "$token" in line:
            assert "$env" in line or ">>" in line or "printf 'ARGUS_URL" in line  # only into the .env file
    assert "set -euo pipefail" in text
