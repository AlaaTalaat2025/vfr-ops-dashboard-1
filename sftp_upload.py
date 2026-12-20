"""
Runs inside GitHub Actions after a vendor commits files to pending_uploads/.
SFTP credentials are read from sftp_credentials.json (managed via admin panel).
"""
import os, json, paramiko, shutil

BASE         = "pending_uploads"
SFTP_HOST    = "vendor-automation-sftp-live-me.prod.aws.qcommerce.live"
SFTP_PORT    = 22
CREDS_FILE   = "sftp_credentials.json"

# Load credentials from file (updated by admin panel)
if os.path.exists(CREDS_FILE):
    with open(CREDS_FILE) as f:
        CHAIN_CREDENTIALS = json.load(f)
else:
    CHAIN_CREDENTIALS = {}

if not os.path.exists(BASE):
    print("No pending_uploads — nothing to do")
    raise SystemExit(0)

uploaded_any = False

for run_dir in sorted(os.listdir(BASE)):
    full_path = os.path.join(BASE, run_dir)
    if not os.path.isdir(full_path) or not run_dir.startswith("run_"):
        continue

    creds_path = os.path.join(full_path, "sftp.json")
    if not os.path.exists(creds_path):
        print(f"SKIP {run_dir}: no sftp.json")
        shutil.rmtree(full_path)
        continue

    with open(creds_path) as f:
        cfg = json.load(f)

    chain_id = str(cfg.get("chain_id", ""))
    creds    = CHAIN_CREDENTIALS.get(chain_id, {})
    username = creds.get("username", "")
    password = creds.get("password", "")
    folder   = creds.get("folder", "assortment")

    if not username or not password:
        print(f"SKIP {run_dir}: no SFTP credentials for chain_id={chain_id}")
        shutil.rmtree(full_path)
        continue

    print(f"Connecting: {username}@{SFTP_HOST}:{SFTP_PORT} (chain {chain_id})")

    try:
        transport = paramiko.Transport((SFTP_HOST, SFTP_PORT))
        transport.connect()
        transport.auth_password(username, password)
        print("Auth: password OK")

        sftp = paramiko.SFTPClient.from_transport(transport)

        try:
            sftp.stat(folder)
        except FileNotFoundError:
            sftp.mkdir(folder)

        for fname in os.listdir(full_path):
            if not fname.endswith(".csv"):
                continue
            with open(os.path.join(full_path, fname), "rb") as f:
                sftp.putfo(f, folder + "/" + fname)
            print(f"  Uploaded: {folder}/{fname}")

        sftp.close()
        transport.close()
        shutil.rmtree(full_path)
        print(f"Done: {run_dir}")
        uploaded_any = True

    except Exception as e:
        print(f"ERROR {run_dir} (chain {chain_id}): {e}")
        try:
            transport.close()
        except Exception:
            pass

print("All uploads complete" if uploaded_any else "Nothing to upload")
