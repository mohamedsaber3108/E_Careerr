"""The AI runner subprocess gets no worker secrets and is killed with its whole process tree."""
import os
import sys
import textwrap
import time

import pytest

from apps.scraper import ai_runners

ENV_RUNNER = textwrap.dedent('''
    import json, os, sys
    sys.stdin.readline()
    print(json.dumps({"result": {"env": sorted(os.environ)}}), flush=True)
''')

TREE_RUNNER = textwrap.dedent('''
    import subprocess, sys, time
    child = subprocess.Popen(["sleep", "60"])
    open(sys.argv[1], "w").write(str(child.pid))
    sys.stdin.readline()
    time.sleep(60)
''')


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_runner_environment_holds_only_path(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pw@db/x")
    monkeypatch.setenv("SECRET_KEY", "worker-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    script = tmp_path / "r.py"
    script.write_text(ENV_RUNNER)
    out = ai_runners.run_brokered([sys.executable, str(script)], {}, lambda c: "", max_llm_calls=1, timeout=20)
    assert set(out["env"]) <= {"PATH", "LC_CTYPE"}  # the interpreter may add LC_CTYPE; nothing else
    assert "PATH" in out["env"]


def test_timeout_kills_the_grandchild_too(tmp_path):
    script, pidfile = tmp_path / "t.py", tmp_path / "pid"
    script.write_text(TREE_RUNNER)
    with pytest.raises(RuntimeError, match="timed out"):
        ai_runners.run_brokered([sys.executable, str(script), str(pidfile)], {}, lambda c: "",
                                max_llm_calls=1, timeout=2)
    pid = int(pidfile.read_text())
    for _ in range(20):
        if not _alive(pid):
            break
        time.sleep(0.1)
    assert not _alive(pid)


def test_docker_run_gets_rm_and_a_name_to_kill_by():
    cmd, name = ai_runners._prepare_cmd(["/usr/bin/docker", "run", "-i", "--network", "none", "img"])
    assert name and cmd[:4] == ["/usr/bin/docker", "run", "--rm", "--name"] and cmd[4] == name
    assert cmd[-1] == "img"


def test_docker_keeps_an_existing_name_and_other_commands_are_untouched():
    cmd, name = ai_runners._prepare_cmd(["docker", "run", "--rm", "--name", "mine", "img"])
    assert name == "mine" and cmd.count("--rm") == 1 and cmd.count("--name") == 1
    assert ai_runners._prepare_cmd(["/venv/bin/python", "r.py"]) == (["/venv/bin/python", "r.py"], None)


def test_docker_container_is_killed_by_name(monkeypatch):
    calls = []
    monkeypatch.setattr(ai_runners.subprocess, "run", lambda argv, **kw: calls.append(argv))
    p = ai_runners.subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    ai_runners._kill_tree(p, "usam-runner-abc")
    assert calls == [["docker", "kill", "usam-runner-abc"]] and p.poll() is not None
