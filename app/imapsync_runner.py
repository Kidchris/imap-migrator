import os
import re
import shutil
import signal
import subprocess
import threading
from datetime import datetime

import job_manager as jm

RE_TRANSFERRED = re.compile(r"Transferred\s+(\d+)\s*/\s*(\d+)\s+messages", re.IGNORECASE)
RE_HOST1_MSGS = re.compile(r"Host1\s+messages\s+count\s+after\s*:\s*(\d+)", re.IGNORECASE)
RE_HOST2_MSGS = re.compile(r"Host2\s+messages\s+count\s+after\s*:\s*(\d+)", re.IGNORECASE)
RE_TOTAL_HINT = re.compile(r"messages?\s+in\s+all\s+folders?\s+for\s+Host1\s*:\s*(\d+)", re.IGNORECASE)
RE_EXIT = re.compile(r"Exiting\s+with\s+return\s+value\s+(\d+)", re.IGNORECASE)
RE_AUTHFAIL = re.compile(r"AUTHENTICATIONFAILED|Authentication failed|LOGIN failed", re.IGNORECASE)


class JobRegistry:
    def __init__(self):
        self._lock = threading.RLock()
        self._procs = {}
        self._threads = {}
        self._sem = None
        self._max_parallel = 3

    def set_max_parallel(self, n):
        with self._lock:
            self._max_parallel = max(1, min(5, int(n)))
            self._sem = threading.Semaphore(self._max_parallel)

    def _ensure_sem(self):
        if self._sem is None:
            self.set_max_parallel(self._max_parallel)

    def register_proc(self, user1, proc):
        with self._lock:
            self._procs[user1] = proc

    def unregister_proc(self, user1):
        with self._lock:
            self._procs.pop(user1, None)

    def get_proc(self, user1):
        with self._lock:
            return self._procs.get(user1)

    def running_users(self):
        with self._lock:
            return list(self._procs.keys())

    def stop(self, user1):
        proc = self.get_proc(user1)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return True
            except Exception:
                return False
        return False

    def stop_all(self):
        for user in list(self.running_users()):
            self.stop(user)


registry = JobRegistry()


def imapsync_available():
    return shutil.which("imapsync") is not None


def build_command(config, account, options):
    src = config.get("source", {})
    dst = config.get("destination", {})
    user1 = account["user1"]
    user2 = account["user2"]
    pwd1 = account.get("pwd1", "")
    pwd2 = account.get("pwd2") or pwd1

    cmd = [
        "imapsync",
        "--host1", src.get("host", ""),
        "--port1", str(src.get("port", 993)),
        "--user1", user1,
        "--password1", pwd1,
        "--host2", dst.get("host", ""),
        "--port2", str(dst.get("port", 993)),
        "--user2", user2,
        "--password2", pwd2,
        "--useheader", "Message-Id",
        "--no-modulesversion",
        "--nofoldersizes",
    ]

    if src.get("ssl", True):
        cmd.append("--ssl1")
    if dst.get("ssl", True):
        cmd.append("--ssl2")

    authmech1 = src.get("authmech")
    authmech2 = dst.get("authmech")
    if authmech1 and authmech1 != "AUTO":
        cmd += ["--authmech1", authmech1]
    if authmech2 and authmech2 != "AUTO":
        cmd += ["--authmech2", authmech2]

    if options.get("dry"):
        cmd.append("--dry")
    if options.get("automap", True):
        cmd.append("--automap")
    if options.get("skipcrossduplicates", True):
        cmd.append("--skipcrossduplicates")
    if options.get("delete2"):
        cmd.append("--delete2")

    exclude = (options.get("exclude") or "").strip()
    if exclude:
        cmd += ["--exclude", exclude]

    bwlimit = options.get("bwlimit")
    try:
        bw = int(bwlimit) if bwlimit not in (None, "", False) else 0
    except (TypeError, ValueError):
        bw = 0
    if bw > 0:
        cmd += ["--bwlimit", str(bw)]

    return cmd


def _scrub(cmd):
    out = []
    skip_next = False
    for i, tok in enumerate(cmd):
        if skip_next:
            out.append("***")
            skip_next = False
            continue
        if tok in ("--password1", "--password2"):
            out.append(tok)
            skip_next = True
        else:
            out.append(tok)
    return " ".join(out)


def _run_account(config, account, options):
    user1 = account["user1"]
    user2 = account["user2"]

    if not imapsync_available():
        jm.mark_ended(user1, exit_code=127, error_msg="imapsync not found in the container")
        log_path = jm.get_log_path(user1)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("ERROR: imapsync not found (binary missing from PATH).\n")
        return

    registry._ensure_sem()
    sem = registry._sem
    with sem:
        cmd = build_command(config, account, options)
        log_path = jm.get_log_path(user1)
        jm.mark_started(user1)
        jm.update_job(user1, dry_run=bool(options.get("dry")), msgs_done=0, msgs_total=0, error_msg="")

        last_error = ""
        try:
            with open(log_path, "w", encoding="utf-8") as logf:
                logf.write(f"# {datetime.utcnow().isoformat()} starting migration {user1} -> {user2}\n")
                logf.write(f"# command: {_scrub(cmd)}\n\n")
                logf.flush()

                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=1,
                    universal_newlines=True,
                    preexec_fn=os.setsid if os.name != "nt" else None,
                )
                registry.register_proc(user1, proc)

                msgs_done = 0
                msgs_total = 0
                for line in proc.stdout:
                    logf.write(line)
                    logf.flush()

                    m = RE_TRANSFERRED.search(line)
                    if m:
                        msgs_done = int(m.group(1))
                        msgs_total = int(m.group(2))
                        jm.update_job(user1, msgs_done=msgs_done, msgs_total=msgs_total)
                        continue

                    m = RE_TOTAL_HINT.search(line)
                    if m and msgs_total == 0:
                        msgs_total = int(m.group(1))
                        jm.update_job(user1, msgs_total=msgs_total)

                    m = RE_HOST1_MSGS.search(line)
                    if m and msgs_total == 0:
                        msgs_total = int(m.group(1))
                        jm.update_job(user1, msgs_total=msgs_total)

                    m = RE_HOST2_MSGS.search(line)
                    if m:
                        msgs_done = max(msgs_done, int(m.group(1)))
                        jm.update_job(user1, msgs_done=msgs_done)

                    if RE_AUTHFAIL.search(line):
                        last_error = "Authentication refused"

                    m = RE_EXIT.search(line)
                    if m and m.group(1) != "0" and not last_error:
                        last_error = line.strip()

                proc.wait()
                exit_code = proc.returncode
        except FileNotFoundError:
            exit_code = 127
            last_error = "imapsync not found"
        except Exception as e:
            exit_code = 1
            last_error = f"Runner exception: {e}"
        finally:
            registry.unregister_proc(user1)

        if exit_code != 0 and not last_error:
            last_error = f"Exit code {exit_code}"

        jm.mark_ended(user1, exit_code=exit_code, error_msg=last_error if exit_code != 0 else "")


def start_migration(config, accounts, options, max_parallel=3):
    registry.set_max_parallel(max_parallel)
    started = []
    for acc in accounts:
        user1 = acc["user1"]
        if registry.get_proc(user1):
            continue
        jm.reset_job(user1, acc.get("user2", ""))
        t = threading.Thread(target=_run_account, args=(config, acc, options), daemon=True)
        t.start()
        registry._threads[user1] = t
        started.append(user1)
    return started


def stop_user(user1):
    return registry.stop(user1)


def stop_all():
    registry.stop_all()
