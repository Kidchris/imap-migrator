import csv
import imaplib
import io
import os
import socket
import ssl as ssl_lib
from flask import Flask, jsonify, render_template, request, Response

import job_manager as jm
import imapsync_runner as runner

app = Flask(__name__, template_folder="templates", static_folder="static", static_url_path="/static")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health")
def health():
    return jsonify({
        "ok": True,
        "imapsync_available": runner.imapsync_available(),
    })


@app.route("/api/config", methods=["GET", "POST"])
def api_config():
    if request.method == "GET":
        return jsonify(jm.load_config())
    cfg = request.get_json(force=True, silent=True) or {}
    current = jm.load_config()
    for key in ("source", "destination"):
        if key in cfg and isinstance(cfg[key], dict):
            current[key].update(cfg[key])
    if "max_parallel" in cfg:
        try:
            current["max_parallel"] = max(1, min(5, int(cfg["max_parallel"])))
        except (TypeError, ValueError):
            pass
    jm.save_config(current)
    return jsonify(current)


def _test_imap(host, port, use_ssl, user=None, password=None, timeout=8):
    if not host:
        return {"ok": False, "error": "Empty host"}
    try:
        socket.setdefaulttimeout(timeout)
        if use_ssl:
            ctx = ssl_lib.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl_lib.CERT_NONE
            conn = imaplib.IMAP4_SSL(host, int(port), ssl_context=ctx)
        else:
            conn = imaplib.IMAP4(host, int(port))
        caps = conn.capabilities if hasattr(conn, "capabilities") else ()
        auth_ok = None
        if user and password:
            try:
                conn.login(user, password)
                auth_ok = True
                conn.logout()
            except imaplib.IMAP4.error as e:
                auth_ok = False
                return {"ok": True, "auth_ok": False, "error": f"Auth failed: {e}"}
        else:
            try:
                conn.logout()
            except Exception:
                pass
        return {"ok": True, "auth_ok": auth_ok, "capabilities": list(caps)}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        socket.setdefaulttimeout(None)


@app.route("/api/config/test", methods=["POST"])
def api_config_test():
    payload = request.get_json(force=True, silent=True) or {}
    cfg = jm.load_config()
    src = {**cfg.get("source", {}), **(payload.get("source") or {})}
    dst = {**cfg.get("destination", {}), **(payload.get("destination") or {})}
    creds = payload.get("credentials") or {}

    src_res = _test_imap(src.get("host"), src.get("port", 993), src.get("ssl", True),
                         creds.get("user1"), creds.get("pwd1"))
    dst_res = _test_imap(dst.get("host"), dst.get("port", 993), dst.get("ssl", True),
                         creds.get("user2"), creds.get("pwd2"))
    return jsonify({"source": src_res, "destination": dst_res})


@app.route("/api/accounts", methods=["GET", "POST", "DELETE"])
def api_accounts():
    if request.method == "GET":
        return jsonify(jm.load_accounts())

    if request.method == "DELETE":
        user1 = request.args.get("user1")
        if not user1:
            return jsonify({"error": "user1 required"}), 400
        accounts = [a for a in jm.load_accounts() if a.get("user1") != user1]
        jm.save_accounts(accounts)
        return jsonify({"ok": True, "count": len(accounts)})

    payload = request.get_json(force=True, silent=True) or {}
    accounts = jm.load_accounts()

    if "accounts" in payload and isinstance(payload["accounts"], list):
        accounts = _dedupe_accounts(payload["accounts"])
        jm.save_accounts(accounts)
        return jsonify(accounts)

    acc = {
        "user1": (payload.get("user1") or "").strip(),
        "user2": (payload.get("user2") or "").strip(),
        "pwd1": payload.get("pwd1") or "",
        "pwd2": payload.get("pwd2") or "",
    }
    if not acc["user1"] or not acc["user2"]:
        return jsonify({"error": "user1 and user2 required"}), 400

    found = False
    for i, a in enumerate(accounts):
        if a.get("user1") == acc["user1"]:
            accounts[i] = acc
            found = True
            break
    if not found:
        accounts.append(acc)
    jm.save_accounts(accounts)
    return jsonify(accounts)


def _dedupe_accounts(items):
    seen = {}
    for a in items:
        u = (a.get("user1") or "").strip()
        if not u:
            continue
        seen[u] = {
            "user1": u,
            "user2": (a.get("user2") or "").strip(),
            "pwd1": a.get("pwd1") or "",
            "pwd2": a.get("pwd2") or "",
        }
    return list(seen.values())


@app.route("/api/accounts/import", methods=["POST"])
def api_accounts_import():
    text = ""
    replace = request.args.get("replace", "0") == "1"
    if request.files.get("file"):
        text = request.files["file"].read().decode("utf-8", errors="replace")
    else:
        body = request.get_json(force=True, silent=True) or {}
        text = body.get("csv", "")
        replace = body.get("replace", replace)

    new_accounts = []
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if not row or all(not c.strip() for c in row):
            continue
        if row[0].strip().lower().startswith("user1") or row[0].strip().startswith("#"):
            continue
        if len(row) < 3:
            continue
        acc = {
            "user1": row[0].strip(),
            "user2": row[1].strip(),
            "pwd1": row[2],
            "pwd2": row[3] if len(row) >= 4 else "",
        }
        new_accounts.append(acc)

    if replace:
        accounts = new_accounts
    else:
        existing = jm.load_accounts()
        by_user = {a["user1"]: a for a in existing}
        for a in new_accounts:
            by_user[a["user1"]] = a
        accounts = list(by_user.values())

    accounts = _dedupe_accounts(accounts)
    jm.save_accounts(accounts)
    return jsonify({"ok": True, "imported": len(new_accounts), "total": len(accounts), "accounts": accounts})


@app.route("/api/migration/start", methods=["POST"])
def api_migration_start():
    if not runner.imapsync_available():
        return jsonify({"error": "imapsync not found in the container. Check the Docker image."}), 500

    payload = request.get_json(force=True, silent=True) or {}
    options = {
        "dry": bool(payload.get("dry", False)),
        "automap": bool(payload.get("automap", True)),
        "skipcrossduplicates": bool(payload.get("skipcrossduplicates", True)),
        "delete2": bool(payload.get("delete2", False)),
        "exclude": payload.get("exclude", ""),
        "bwlimit": payload.get("bwlimit", 0),
    }
    max_parallel = payload.get("max_parallel")
    cfg = jm.load_config()
    if max_parallel is None:
        max_parallel = cfg.get("max_parallel", 3)

    accounts = jm.load_accounts()
    selected = payload.get("users")
    if isinstance(selected, list) and selected:
        sel = set(selected)
        accounts = [a for a in accounts if a["user1"] in sel]

    if not accounts:
        return jsonify({"error": "No account to migrate"}), 400

    started = runner.start_migration(cfg, accounts, options, max_parallel=max_parallel)
    return jsonify({"ok": True, "started": started, "options": options, "max_parallel": max_parallel})


@app.route("/api/migration/stop", methods=["POST"])
def api_migration_stop():
    payload = request.get_json(force=True, silent=True) or {}
    user1 = payload.get("user1")
    if user1:
        ok = runner.stop_user(user1)
        return jsonify({"ok": ok, "user1": user1})
    runner.stop_all()
    return jsonify({"ok": True, "stopped_all": True})


@app.route("/api/status")
def api_status():
    jobs = jm.load_jobs()
    accounts = jm.load_accounts()
    running = set(runner.registry.running_users())

    by_user = {a["user1"]: a for a in accounts}
    items = []
    for user1, acc in by_user.items():
        job = jobs.get(user1) or {
            "user1": user1,
            "user2": acc.get("user2", ""),
            "status": "waiting",
            "msgs_done": 0,
            "msgs_total": 0,
            "error_msg": "",
            "started_at": None,
            "ended_at": None,
            "exit_code": None,
            "dry_run": False,
        }
        if user1 in running and job.get("status") not in ("running",):
            job["status"] = "running"
        items.append(job)

    summary = {
        "total": len(items),
        "running": sum(1 for j in items if j["status"] == "running"),
        "done": sum(1 for j in items if j["status"] == "done"),
        "error": sum(1 for j in items if j["status"] == "error"),
        "waiting": sum(1 for j in items if j["status"] == "waiting"),
    }
    return jsonify({"jobs": items, "summary": summary, "imapsync_available": runner.imapsync_available()})


@app.route("/api/logs/<user>")
def api_logs(user):
    return jsonify({"user": user, "log": jm.read_log(user)})


@app.route("/api/report")
def api_report():
    jobs = jm.load_jobs()
    items = list(jobs.values())
    items.sort(key=lambda j: (j.get("status") != "error", j.get("user1") or ""))
    summary = {
        "total": len(items),
        "done": sum(1 for j in items if j.get("status") == "done"),
        "error": sum(1 for j in items if j.get("status") == "error"),
        "running": sum(1 for j in items if j.get("status") == "running"),
        "waiting": sum(1 for j in items if j.get("status") == "waiting"),
    }
    if request.args.get("format") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["user1", "user2", "status", "msgs_done", "msgs_total", "exit_code", "started_at", "ended_at", "error_msg"])
        for j in items:
            w.writerow([
                j.get("user1", ""), j.get("user2", ""), j.get("status", ""),
                j.get("msgs_done", 0), j.get("msgs_total", 0),
                j.get("exit_code", ""), j.get("started_at", ""), j.get("ended_at", ""),
                (j.get("error_msg", "") or "").replace("\n", " "),
            ])
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=migration_report.csv"},
        )
    return jsonify({"summary": summary, "jobs": items})


if __name__ == "__main__":
    cfg = jm.load_config()
    runner.registry.set_max_parallel(cfg.get("max_parallel", 3))
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
