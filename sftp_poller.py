"""
sftp_poller.py — runs on PythonAnywhere every 10 minutes.
Polls GitHub for pending_uploads/, downloads files, sends via SFTP, cleans up.

Required pip packages: paramiko requests cryptography

Environment variables (set in PythonAnywhere — never put these in code):
  VP_GITHUB_PAT     — GitHub fine-grained PAT (Contents read+write)
  VP_ENCRYPT_KEY    — Fernet key used to decrypt sftp_credentials.enc
"""

import os, json, base64, tempfile, shutil, sys
import requests
import paramiko
from cryptography.fernet import Fernet, InvalidToken

# ── Config (no secrets here) ──────────────────────────────────────────────────
GITHUB_REPO   = "AlaaTalaat2025/vfr-ops-dashboard-1"
SFTP_HOST     = "vendor-automation-sftp-live-me.prod.aws.qcommerce.live"
SFTP_PORT     = 22
PENDING_PATH  = "pending_uploads"
CREDS_FILE    = "sftp_credentials.enc"   # encrypted — plaintext never in repo
# ─────────────────────────────────────────────────────────────────────────────

def _require_env(name):
    val = os.environ.get(name, "").strip()
    if not val:
        print(f"ERROR: environment variable {name} is not set. "
              f"Add it in PythonAnywhere → Account → Environment variables.")
        sys.exit(1)
    return val

GITHUB_PAT   = _require_env("VP_GITHUB_PAT")
ENCRYPT_KEY  = _require_env("VP_ENCRYPT_KEY")

HEADERS = {
    "Authorization": f"token {GITHUB_PAT}",
    "Accept": "application/vnd.github.v3+json",
}

# ── GitHub helpers ────────────────────────────────────────────────────────────

def gh_get(path):
    r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/{path}", headers=HEADERS)
    r.raise_for_status()
    return r.json()

def gh_delete(path, sha, message):
    r = requests.delete(
        f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}",
        headers=HEADERS,
        json={"message": message, "sha": sha},
    )
    r.raise_for_status()

def decode_content(item):
    """Download a file's raw bytes from GitHub."""
    detail = gh_get(f"contents/{item['path']}")
    return base64.b64decode(detail["content"].replace("\n", "")), detail["sha"]

# ── Credentials (decrypted at runtime, never stored) ─────────────────────────

def load_sftp_credentials():
    """
    Fetch sftp_credentials.enc from GitHub and decrypt it in memory.
    The encryption key lives only in PythonAnywhere env vars — never in the repo.
    """
    try:
        detail = gh_get(f"contents/{CREDS_FILE}")
        encrypted_bytes = base64.b64decode(detail["content"].replace("\n", ""))
    except Exception as e:
        print(f"WARN: could not fetch {CREDS_FILE} from GitHub: {e}")
        return {}

    try:
        fernet = Fernet(ENCRYPT_KEY.encode())
        plaintext = fernet.decrypt(encrypted_bytes)
        return json.loads(plaintext)
    except InvalidToken:
        print("ERROR: VP_ENCRYPT_KEY is wrong — cannot decrypt sftp_credentials.enc")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: decryption failed: {e}")
        return {}

# ── SFTP upload ───────────────────────────────────────────────────────────────

def sftp_upload_dir(run_dir_name, files, chain_creds):
    """
    files: list of {name, path, sha} dicts for files inside the run dir.
    Returns True on success.
    """
    sftp_meta = next((f for f in files if f["name"] == "sftp.json"), None)
    if not sftp_meta:
        print(f"SKIP {run_dir_name}: no sftp.json")
        return False

    raw, _ = decode_content(sftp_meta)
    cfg = json.loads(raw)
    chain_id = str(cfg.get("chain_id", ""))

    # Credentials come from decrypted file only — never from sftp.json itself
    creds    = chain_creds.get(chain_id, {})
    username = creds.get("username", "")
    password = creds.get("password", "")
    folder   = creds.get("folder", "assortment")

    if not username or not password:
        print(f"SKIP {run_dir_name}: no SFTP credentials for chain_id={chain_id}")
        return False

    csv_files = [f for f in files if f["name"].endswith(".csv")]
    if not csv_files:
        print(f"SKIP {run_dir_name}: no CSV files")
        return True

    tmp = tempfile.mkdtemp()
    try:
        local_paths = []
        for f in csv_files:
            raw_bytes, _ = decode_content(f)
            local = os.path.join(tmp, f["name"])
            with open(local, "wb") as fh:
                fh.write(raw_bytes)
            local_paths.append((local, f["name"]))

        print(f"Connecting SFTP: {username}@{SFTP_HOST}:{SFTP_PORT} (chain {chain_id})")
        transport = paramiko.Transport((SFTP_HOST, SFTP_PORT))
        transport.connect()
        transport.auth_password(username, password)
        sftp = paramiko.SFTPClient.from_transport(transport)

        try:
            sftp.stat(folder)
        except FileNotFoundError:
            sftp.mkdir(folder)

        for local, fname in local_paths:
            with open(local, "rb") as fh:
                sftp.putfo(fh, f"{folder}/{fname}")
            print(f"  Uploaded: {folder}/{fname}")

        sftp.close()
        transport.close()
        return True

    except Exception as e:
        print(f"ERROR {run_dir_name}: {e}")
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ── Cleanup ───────────────────────────────────────────────────────────────────

def delete_run_dir(run_dir_name, files):
    for f in files:
        try:
            detail = gh_get(f"contents/{f['path']}")
            gh_delete(f["path"], detail["sha"],
                      f"chore: clean up {run_dir_name}/{f['name']}")
            print(f"  Deleted: {f['path']}")
        except Exception as e:
            print(f"  WARN: could not delete {f['path']}: {e}")

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("Polling pending_uploads …")
    try:
        items = gh_get(f"contents/{PENDING_PATH}")
    except Exception as e:
        print(f"ERROR listing pending_uploads: {e}")
        return

    run_dirs = [i for i in items if i["type"] == "dir" and i["name"].startswith("run_")]
    if not run_dirs:
        print("Nothing to upload.")
        return

    chain_creds = load_sftp_credentials()
    uploaded = 0

    for run_dir in run_dirs:
        name = run_dir["name"]
        print(f"\n── Processing {name} ──")
        try:
            files = gh_get(f"contents/{PENDING_PATH}/{name}")
        except Exception as e:
            print(f"SKIP {name}: cannot list files — {e}")
            continue

        success = sftp_upload_dir(name, files, chain_creds)
        if success:
            delete_run_dir(name, files)
            uploaded += 1

    print(f"\nDone. {uploaded}/{len(run_dirs)} run(s) uploaded.")

if __name__ == "__main__":
    main()
