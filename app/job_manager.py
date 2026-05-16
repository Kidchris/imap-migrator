import json
import os
import threading
from datetime import datetime

DATA_DIR = os.environ.get("DATA_DIR", "/app/data")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
JOBS_FILE = os.path.join(DATA_DIR, "jobs.json")

_lock = threading.RLock()


def _ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(LOGS_DIR, exist_ok=True)


def _read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _write_json(path, data):
    _ensure_dirs()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def default_config():
    return {
        "source": {"host": "", "port": 993, "ssl": True, "authmech": "LOGIN"},
        "destination": {"host": "", "port": 993, "ssl": True, "authmech": "LOGIN"},
        "max_parallel": 3,
    }


def load_config():
    with _lock:
        cfg = _read_json(CONFIG_FILE, default_config())
        base = default_config()
        base.update(cfg or {})
        return base


def save_config(cfg):
    with _lock:
        _write_json(CONFIG_FILE, cfg)


def load_accounts():
    with _lock:
        return _read_json(ACCOUNTS_FILE, [])


def save_accounts(accounts):
    with _lock:
        _write_json(ACCOUNTS_FILE, accounts)


def load_jobs():
    with _lock:
        return _read_json(JOBS_FILE, {})


def save_jobs(jobs):
    with _lock:
        _write_json(JOBS_FILE, jobs)


def reset_job(user1, user2):
    with _lock:
        jobs = load_jobs()
        jobs[user1] = {
            "user1": user1,
            "user2": user2,
            "status": "waiting",
            "msgs_done": 0,
            "msgs_total": 0,
            "error_msg": "",
            "started_at": None,
            "ended_at": None,
            "exit_code": None,
            "dry_run": False,
        }
        save_jobs(jobs)
        return jobs[user1]


def update_job(user1, **fields):
    with _lock:
        jobs = load_jobs()
        job = jobs.get(user1, {
            "user1": user1,
            "user2": "",
            "status": "waiting",
            "msgs_done": 0,
            "msgs_total": 0,
            "error_msg": "",
            "started_at": None,
            "ended_at": None,
            "exit_code": None,
            "dry_run": False,
        })
        job.update(fields)
        jobs[user1] = job
        save_jobs(jobs)
        return job


def mark_started(user1):
    return update_job(user1, status="running", started_at=datetime.utcnow().isoformat(), ended_at=None)


def mark_ended(user1, exit_code, error_msg=""):
    status = "done" if exit_code == 0 else "error"
    return update_job(
        user1,
        status=status,
        exit_code=exit_code,
        error_msg=error_msg,
        ended_at=datetime.utcnow().isoformat(),
    )


def get_log_path(user1):
    _ensure_dirs()
    safe = "".join(c if c.isalnum() or c in "._-@" else "_" for c in user1)
    return os.path.join(LOGS_DIR, f"{safe}.log")


def read_log(user1):
    path = get_log_path(user1)
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


_ensure_dirs()
