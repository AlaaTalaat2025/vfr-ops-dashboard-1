"""
Reads the chain catalog from Google Sheets and writes vendor_catalog.json.
Run by GitHub Actions daily. Requires GOOGLE_SERVICE_ACCOUNT_KEY env var.
"""
import json, os, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build

SHEET_ID = '1guMNDXsfomprv8wF0koL7XEhayBjIh9UN2sY1vcWDOo'
SCOPES   = ['https://www.googleapis.com/auth/spreadsheets.readonly']
OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'vendor_catalog.json')

def main():
    sa_info = json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_KEY'])
    creds   = service_account.Credentials.from_service_account_info(sa_info, scopes=SCOPES)
    service = build('sheets', 'v4', credentials=creds, cache_discovery=False)

    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID,
        range='A:Z'
    ).execute()

    values = result.get('values', [])
    if not values:
        print('ERROR: sheet returned no data'); sys.exit(1)

    header = [h.strip().lower() for h in values[0]]
    try:
        chain_col = header.index('chain id')
        sku_col   = header.index('item sku')
    except ValueError:
        print(f'ERROR: columns not found. Header: {header}'); sys.exit(1)

    catalog = {}
    for row in values[1:]:
        if len(row) <= max(chain_col, sku_col):
            continue
        chain_id = str(row[chain_col]).strip()
        sku      = str(row[sku_col]).strip()
        if not chain_id or not sku or sku.lower() == 'null':
            continue
        if chain_id not in catalog:
            catalog[chain_id] = []
        catalog[chain_id].append(sku)

    with open(OUT_PATH, 'w') as f:
        json.dump(catalog, f, separators=(',', ':'))

    # Write a tiny version file the portal checks before deciding to re-fetch
    from datetime import datetime, timezone
    ver = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    ver_path = os.path.join(os.path.dirname(OUT_PATH), 'vendor_catalog_version.txt')
    with open(ver_path, 'w') as f:
        f.write(ver)

    total = sum(len(v) for v in catalog.values())
    print(f'Done: {len(catalog)} chains, {total} SKUs → vendor_catalog.json (version: {ver})')

if __name__ == '__main__':
    main()
