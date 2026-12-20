"""
fetch_data.py — pulls 6 Google Sheets → data/data.json
VFR target: −15% MoM from July 2026, reaching 1.00% by December.
"""

import json
import os
from collections import defaultdict
from datetime import datetime, timezone

import gspread
from google.oauth2.service_account import Credentials

BASE_DIR   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDS_FILE = os.path.join(BASE_DIR, "credentials.json")
OUT_FILE   = os.path.join(BASE_DIR, "data", "data.json")

SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive.readonly",
]

SHEET_IDS = {
    "mom_performance":    "15K1cj0gfjB5KB6Qe_gM2IqyR5U9EZiVE70CBB5yRUuA",
    "vendor_performance": "1elO_qeui97rJOBxgwIbwWaNYLyw2iJScipvQn-nw9OU",
    "coverage_area":      "1TlIoMhWpmn418R59ibHkZPfjdH9a7vYs7djpY_SYQw8",
    "delivery_time":      "17bfVDuzF7pY9pgYtoC5Qu33w-KngwslBFk9K-M57abU",
    "hour_availability":  "19wgZV7UGo-crufIflYUdl-9YUTX73yysGlJmQLMy-EU",
    "vfo_reason":         "1XNDe7v9pGfFtsXF9vFmIDJWsO404FDF0GN8CZOspqts",
    "chain_performance":  "1V8uBI2DmCF-FPFg9tFRXwWPBYK10RK6a9HX48W7eEGE",
    "deepdive":           "1-MT9rzuDSrrPkXWUdEyFtxqqknywfyBkqMIeU8aWT9U",
    "local_shops":        "1zYmNPJerDXIZjW2EVSTWNYH2srokHiOJcwT3QySuhkg",
    "area_performance":   "1y1-mKuvdlnu4Kqc4YYeuXhXUetk_OEHpKTpvjPRSUbg",
}

LOCAL_SHOPS_FILE = os.path.join(BASE_DIR, "vendor_portal", "local_shops_ref.json")
DEEPDIVE_DIR     = os.path.join(BASE_DIR, "data", "deepdive")
AREA_DIR         = os.path.join(BASE_DIR, "data", "area")

_AREA_KEY = {
    "areaId":        "ai", "areaName":      "an",
    "vendorId":      "vi", "vendorName":    "vn",
    "netOrders":     "o",  "netFailed":     "f",
    "vfrPct":        "vfr","inCases":       "ic",
    "vendorFault":   "vf", "crPct":         "cr",
    "vendorCrPct":   "vcr","vendorFaultCr": "vfc",
    "missingItems":  "mi", "lateDelivery":  "ld",
    "orderQuality":  "oq",
}

VFR_TARGETS = {
    "Jan": 2.25, "Feb": 2.25, "Mar": 2.25,
    "Apr": 2.25, "May": 2.25, "Jun": 2.25,
    "Jul": 2.25,
    "Aug": round(2.25 * 0.85,    2),
    "Sep": round(2.25 * 0.85**2, 2),
    "Oct": round(2.25 * 0.85**3, 2),
    "Nov": round(2.25 * 0.85**4, 2),
    "Dec": 1.00,
}

MONTH_ORDER = ["Jan","Feb","Mar","Apr","May","Jun",
               "Jul","Aug","Sep","Oct","Nov","Dec"]

MONTH_ABBR = {
    "january":"Jan","february":"Feb","march":"Mar","april":"Apr",
    "may":"May","june":"Jun","july":"Jul","august":"Aug",
    "september":"Sep","october":"Oct","november":"Nov","december":"Dec",
}


def abbr(name):
    return MONTH_ABBR.get(str(name).strip().lower(), str(name).strip()[:3])


def safe_float(v, default=0.0):
    try:
        s = str(v).replace("%", "").replace(",", "").strip()
        return float(s) if s else default
    except Exception:
        return default


def safe_int(v, default=0):
    try:
        s = str(v).replace(",", "").strip()
        return int(float(s)) if s else default
    except Exception:
        return default


def col(row, *names):
    """Try multiple column name variants; return first match."""
    for n in names:
        if n in row and row[n] != "":
            return row[n]
    return ""


# ── mom_performance: VFR% + contact rates ────────────────────────────────────
def fetch_mom(gc):
    rows = gc.open_by_key(SHEET_IDS["mom_performance"]).sheet1.get_all_records()
    by_month = defaultdict(lambda: {
        "orders": 0, "avgDaily": 0,
        "vfr_num": 0.0,
        "cr_num": 0.0, "vcr_num": 0.0, "vfcr_num": 0.0, "cr_den": 0,
    })
    for r in rows:
        m = abbr(r.get("Local Order Month Name", ""))
        if m not in MONTH_ORDER:
            continue
        orders = safe_int(col(r, "QC Net Orders", "Net Orders"))
        # Read VFR% directly from the sheet column — do NOT recalculate
        vfr_rate = safe_float(col(r,
            "Vendor Net Fail Rate", "VFR%", "Vendor Fail Rate",
            "Vendor Failed Rate", "VFR Rate"))
        avg_d  = safe_float(col(r, "Avg. Daily Orders", "Avg Daily Orders"))
        cr     = safe_float(col(r, "Contact Rate"))
        vcr    = safe_float(col(r, "Vendor Contact Rate"))
        vfcr   = safe_float(col(r, "Vendor Fault Customer Contact Rate",
                                   "Vendor Fault Contact Rate"))

        d = by_month[m]
        d["orders"]  += orders
        d["avgDaily"] = max(d["avgDaily"], avg_d)
        if orders:
            d["vfr_num"]  += vfr_rate * orders   # weighted average by orders
            d["cr_num"]   += cr       * orders
            d["vcr_num"]  += vcr      * orders
            d["vfcr_num"] += vfcr     * orders
            d["cr_den"]   += orders

    result = []
    for m in MONTH_ORDER:
        if m not in by_month:
            continue
        d = by_month[m]
        den = d["cr_den"] or 1
        vfr = round(d["vfr_num"] / den, 2)
        result.append({
            "month":                  m,
            "netOrders":              d["orders"],
            "vfr":                    vfr,
            "avgDaily":               int(d["avgDaily"]),
            "contactRate":            round(d["cr_num"]   / den, 4),
            "vendorContactRate":      round(d["vcr_num"]  / den, 4),
            "vendorFaultContactRate": round(d["vfcr_num"] / den, 4),
        })
    return result


# ── vendor_performance: one row per (vendor, month) ──────────────────────────
def fetch_vendors(gc):
    rows = gc.open_by_key(SHEET_IDS["vendor_performance"]).sheet1.get_all_records()
    # key = (vendorId, month) so every month is a separate record
    vm = {}
    am_map = defaultdict(lambda: {"orders": 0, "failed": 0})

    for r in rows:
        vid   = str(r.get("Vendor Id", "")).strip()
        month = abbr(r.get("Local Order Month Name", ""))
        am    = str(r.get("Latest Chain AM Name", "")).strip()
        vname = str(col(r, "Vendor Name (English)", "Vendor Name") or "").strip()
        orders = safe_int(r.get("Net Orders", 0))
        failed = safe_int(col(r, "Vendor Net Failed Orders", "Vendor Failed Orders"))

        if not vid or month not in MONTH_ORDER:
            continue

        key = (vid, month)
        if key not in vm:
            vm[key] = {"vendorId": vid, "vendorName": vname, "amName": am,
                       "orders": 0, "failed": 0, "month": month}
        vm[key]["orders"] += orders
        vm[key]["failed"] += failed
        if am:
            vm[key]["amName"] = am
        if vname:
            vm[key]["vendorName"] = vname

        # AM aggregation keyed by (am, month) so we can filter by month later
        if am:
            am_map[(am, month)]["orders"] += orders
            am_map[(am, month)]["failed"] += failed

    vendors = []
    for v in vm.values():
        vfr = round(v["failed"] / v["orders"] * 100, 2) if v["orders"] else 0
        vendors.append({
            "vendorId":   v["vendorId"],
            "vendorName": v["vendorName"],
            "amName":     v["amName"],
            "orders":     v["orders"],
            "vfr":        vfr,
            "month":      v["month"],
            "chainId":    "",
            "chainName":  "",
            "city":       "",
        })

    # One entry per (AM, month) — VFR% = sum(failed) / sum(orders)
    am_vfr = []
    for (am, month), d in am_map.items():
        vfr = round(d["failed"] / d["orders"] * 100, 2) if d["orders"] else 0
        am_vfr.append({"amName": am, "month": month,
                       "orders": d["orders"], "failed": d["failed"], "vfr": vfr})

    return vendors, am_vfr


# ── coverage_area: chain ID + chain name ─────────────────────────────────────
def fetch_chains(gc):
    rows = gc.open_by_key(SHEET_IDS["coverage_area"]).sheet1.get_all_records()
    vid_to_chain = {}   # vendorId → chainId
    chain_names  = {}   # chainId  → chainName (use most common vendor brand)
    chain_vendor_names = defaultdict(list)

    for r in rows:
        vid   = str(r.get("Vendor Id", "")).strip()
        cid   = str(r.get("Chain ID", "")).strip()
        cname = str(col(r, "Chain Name", "Chain name", "chain_name") or "").strip()
        vname = str(col(r, "Vendor Name (English)", "Vendor Name") or "").strip()
        if not vid or not cid:
            continue
        vid_to_chain[vid] = cid
        if cname:
            chain_names[cid] = cname
        elif vname:
            chain_vendor_names[cid].append(vname)

    # Derive chain name from vendor names if not explicit
    for cid, names in chain_vendor_names.items():
        if cid not in chain_names and names:
            chain_names[cid] = names[0]  # use first vendor name as proxy

    return vid_to_chain, chain_names


# ── delivery_time: city ───────────────────────────────────────────────────────
def fetch_cities(gc):
    ws = gc.open_by_key(SHEET_IDS["delivery_time"]).sheet1
    all_vals = ws.get_all_values()
    if not all_vals:
        return {}
    # Build unique header list, skipping empty/duplicate columns
    raw_headers = all_vals[0]
    seen_hdrs = {}
    headers = []
    for h in raw_headers:
        h = h.strip()
        if h and h not in seen_hdrs:
            seen_hdrs[h] = True
            headers.append(h)
        else:
            headers.append(None)  # mark as skip
    result = {}
    for row in all_vals[1:]:
        r = {}
        for i, h in enumerate(headers):
            if h and i < len(row):
                r[h] = row[i]
        vid = str(r.get("Vendor Id", "")).strip()
        city = str(r.get("Delivery City Name", "")).strip()
        if vid and city:
            result[vid] = city
    return result


# ── VFO_Reason: cancellation reasons ─────────────────────────────────────────
def fetch_reasons(gc):
    rows = gc.open_by_key(SHEET_IDS["vfo_reason"]).sheet1.get_all_records()
    reasons = []
    for r in rows:
        reason = str(r.get("Talabat Reason", "")).strip()
        failed = safe_int(r.get("Vendor Net Failed Orders", 0))
        pct    = safe_float(r.get("Weight %", 0))
        if not reason:
            continue
        reasons.append({"reason": reason, "failed": failed, "pct": pct})

    # If Weight % sums far from 100, normalise from failed order counts instead
    total_pct = sum(x["pct"] for x in reasons)
    if total_pct == 0:
        total_failed = sum(x["failed"] for x in reasons)
        if total_failed:
            reasons = [{"reason": x["reason"], "failed": x["failed"],
                        "pct": round(x["failed"] / total_failed * 100, 2)}
                       for x in reasons]
    elif not (95 <= total_pct <= 105):
        reasons = [{"reason": x["reason"], "failed": x["failed"],
                    "pct": round(x["pct"] / total_pct * 100, 2)}
                   for x in reasons]

    return sorted(reasons, key=lambda x: x["pct"], reverse=True)[:10]


# ── chain_performance: chain-level metrics with OOS breakdown ─────────────────
def fetch_chain_performance(gc):
    rows = gc.open_by_key(SHEET_IDS["chain_performance"]).sheet1.get_all_records()
    cm = {}
    for r in rows:
        cid   = str(r.get("Chain ID", "")).strip()
        month = abbr(r.get("Local Order Month Name", ""))
        if not cid or month not in MONTH_ORDER:
            continue
        cname  = str(r.get("Chain Name", "") or "").strip()
        am     = str(r.get("Latest Chain AM Name", "") or "").strip()
        orders = safe_int(r.get("Net Orders", 0))
        failed = safe_int(r.get("Vendor Net Failed Orders", 0))
        oos_f  = safe_int(r.get("Vendor Failed orders - OOS (OOS FR)", 0))
        oos_o  = safe_int(r.get("OOS Orders of current month", 0))
        cr     = safe_float(r.get("Contact Rate", 0))
        vcr    = safe_float(r.get("Vendor Contact Rate", 0))
        vfcr   = safe_float(r.get("Vendor Fault Customer Contact Rate", 0))

        key = (cid, month)
        if key not in cm:
            cm[key] = {"chainId": cid, "chainName": cname, "amName": am, "month": month,
                       "netOrders": 0, "failed": 0, "oosFailed": 0, "oosOrders": 0,
                       "cr_n": 0.0, "vcr_n": 0.0, "vfcr_n": 0.0, "den": 0}
        d = cm[key]
        d["netOrders"] += orders
        d["failed"]    += failed
        d["oosFailed"] += oos_f
        d["oosOrders"] += oos_o
        if orders:
            d["cr_n"]  += cr   * orders
            d["vcr_n"] += vcr  * orders
            d["vfcr_n"]+= vfcr * orders
            d["den"]   += orders
        if cname: d["chainName"] = cname
        if am:    d["amName"]    = am

    result = []
    for v in cm.values():
        den  = v["den"] or 1
        vfr  = round(v["failed"] / v["netOrders"] * 100, 2) if v["netOrders"] else 0
        oosW = round(v["oosFailed"] / v["failed"]  * 100, 2) if v["failed"]    else 0
        result.append({
            "chainId":           v["chainId"],
            "chainName":         v["chainName"],
            "amName":            v["amName"],
            "month":             v["month"],
            "netOrders":         v["netOrders"],
            "failed":            v["failed"],
            "vfr":               vfr,
            "oosFailed":         v["oosFailed"],
            "oosOrders":         v["oosOrders"],
            "oosWeight":         oosW,
            "contactRate":       round(v["cr_n"]   / den, 4),
            "vendorContactRate": round(v["vcr_n"]  / den, 4),
            "vendorFaultCR":     round(v["vfcr_n"] / den, 4),
        })
    return result


# ── hour_availability: chain availability % per month ────────────────────────
def fetch_availability(gc):
    ws = gc.open_by_key(SHEET_IDS["hour_availability"])
    rows = ws.sheet1.get_all_records()
    if rows:
        print(f"    [availability] columns: {list(rows[0].keys())[:15]}")
    avail = {}   # (chainId, month) → availability %
    for r in rows:
        cid   = str(r.get("Chain ID", r.get("chain_id", "")) or "").strip()
        month = abbr(r.get("Local Order Month Name",
                            r.get("Month Name", r.get("Month", ""))))
        pct   = safe_float(col(r,
                    "Availability Percentage", "Availability %",
                    "Availability", "availability_percentage"))
        if not cid or month not in MONTH_ORDER:
            continue
        key = (cid, month)
        if key not in avail:
            avail[key] = {"sum": 0.0, "count": 0}
        avail[key]["sum"]   += pct
        avail[key]["count"] += 1
    return {k: round(v["sum"] / v["count"], 2) for k, v in avail.items() if v["count"]}


# ── deepdive: order-level detail sheet ───────────────────────────────────────
DAY_ORDER = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]

def fetch_deepdive(gc):
    rows = gc.open_by_key(SHEET_IDS["deepdive"]).sheet1.get_all_records()

    # chain → month → accumulators
    data = {}

    for r in rows:
        cid   = str(r.get("Chain ID", "")).strip()
        month = abbr(r.get("Local Order Month Name", ""))
        if not cid or month not in MONTH_ORDER:
            continue

        vid    = str(r.get("Vendor Id", "")).strip()
        vname  = str(r.get("Vendor Name (English)", "") or "").strip()
        am     = str(r.get("Latest Chain AM Name", "") or "").strip()
        reason = str(r.get("Talabat Reason", "") or "").strip()
        oid    = str(r.get("Order Id", "")).strip()
        hour   = r.get("Local Order Hour of Day", "")
        day    = str(r.get("Fail Day of Week", "") or r.get("Local Order Day of Week", "") or "").strip()
        sku    = str(r.get("Item SKU", "") or "").strip()
        iname  = str(r.get("Item Name (English)", "") or "").strip()
        gmv    = safe_float(r.get("Lost GMV Amount (LC)", 0))

        if not oid:
            continue

        if cid not in data:
            data[cid] = {}
        if month not in data[cid]:
            data[cid][month] = {
                "vendors":     {},   # vid → {vendorName, amName, orders: set}
                "reasons":     {},   # reason → set of order ids
                "items":       {},   # (sku, iname) → set of order ids
                "byDay":       {},   # day → {orders: set, reasons: {reason: set}}
                "byHour":      {},   # hour str → {orders: set, reasons: {reason: set}}
                "wrongOrders": {},   # oid → row dict (dedup by oid)
            }
        d = data[cid][month]

        # Vendor
        if vid:
            if vid not in d["vendors"]:
                d["vendors"][vid] = {"vendorName": vname, "amName": am, "orders": set()}
            d["vendors"][vid]["orders"].add(oid)
            if vname: d["vendors"][vid]["vendorName"] = vname
            if am:    d["vendors"][vid]["amName"]     = am

        # Reason
        if reason:
            if reason not in d["reasons"]:
                d["reasons"][reason] = set()
            d["reasons"][reason].add(oid)

        # Item (OOS items)
        if sku or iname:
            key = (sku, iname)
            if key not in d["items"]:
                d["items"][key] = set()
            d["items"][key].add(oid)

        # Day
        if day:
            if day not in d["byDay"]:
                d["byDay"][day] = {"orders": set(), "reasons": {}}
            d["byDay"][day]["orders"].add(oid)
            if reason:
                d["byDay"][day]["reasons"].setdefault(reason, set()).add(oid)

        # Hour
        try:
            h = int(hour) if str(hour).strip() != "" else None
        except (ValueError, TypeError):
            h = None
        if h is not None:
            hk = str(h)
            if hk not in d["byHour"]:
                d["byHour"][hk] = {"orders": set(), "reasons": {}}
            d["byHour"][hk]["orders"].add(oid)
            if reason:
                d["byHour"][hk]["reasons"].setdefault(reason, set()).add(oid)

        # Wrong Order (any reason containing "wrong")
        if "wrong" in reason.lower():
            if oid not in d["wrongOrders"]:
                d["wrongOrders"][oid] = {
                    "orderId": oid, "vendorId": vid, "vendorName": vname,
                    "amName": am, "reason": reason, "day": day,
                    "hour": str(h) if h is not None else "",
                    "gmv": gmv,
                }

    # Serialize sets → counts/lists
    result = {}
    for cid, months in data.items():
        result[cid] = {}
        for month, d in months.items():
            total_vfo = sum(len(v["orders"]) for v in d["vendors"].values())

            vendors = []
            for vid, v in sorted(d["vendors"].items(), key=lambda x: len(x[1]["orders"]), reverse=True):
                vfo = len(v["orders"])
                vendors.append({
                    "vendorId":     vid,
                    "vendorName":   v["vendorName"],
                    "amName":       v["amName"],
                    "vfo":          vfo,
                    "failedWeight": round(vfo / total_vfo * 100, 1) if total_vfo else 0,
                })

            total_r = sum(len(s) for s in d["reasons"].values())
            reasons = sorted([
                {"reason": r, "orders": len(s),
                 "pct": round(len(s) / total_r * 100, 1) if total_r else 0}
                for r, s in d["reasons"].items()
            ], key=lambda x: x["orders"], reverse=True)

            total_i = sum(len(s) for s in d["items"].values())
            items = sorted([
                {"sku": k[0], "itemName": k[1], "orders": len(s),
                 "pct": round(len(s) / total_i * 100, 1) if total_i else 0}
                for k, s in d["items"].items()
            ], key=lambda x: x["orders"], reverse=True)[:30]

            by_day = []
            for day in DAY_ORDER:
                if day not in d["byDay"]:
                    continue
                entry = d["byDay"][day]
                by_day.append({
                    "day": day,
                    "orders": len(entry["orders"]),
                    "reasons": [
                        {"reason": r, "orders": len(s)}
                        for r, s in sorted(entry["reasons"].items(), key=lambda x: len(x[1]), reverse=True)
                    ],
                })

            by_hour = []
            for h in range(0, 24):
                hk = str(h)
                if hk not in d["byHour"]:
                    continue
                entry = d["byHour"][hk]
                by_hour.append({
                    "hour": h,
                    "orders": len(entry["orders"]),
                    "reasons": [
                        {"reason": r, "orders": len(s)}
                        for r, s in sorted(entry["reasons"].items(), key=lambda x: len(x[1]), reverse=True)
                    ],
                })

            result[cid][month] = {
                "vendors":     vendors,
                "reasons":     reasons,
                "items":       items,
                "byDay":       by_day,
                "byHour":      by_hour,
                "wrongOrders": list(d["wrongOrders"].values()),
            }

    return result


# ── local_shops: branch-to-vendor mapping for vendor portal ──────────────────
def fetch_local_shops(gc):
    ws = gc.open_by_key(SHEET_IDS["local_shops"]).sheet1
    all_vals = ws.get_all_values()
    if not all_vals:
        return []
    # Find header row (first row that has "Chain ID")
    header_row = 0
    for i, row in enumerate(all_vals):
        if any("chain id" in str(c).lower() for c in row):
            header_row = i
            break
    headers = [str(h).strip() for h in all_vals[header_row]]
    def col(name):
        for i, h in enumerate(headers):
            if name.lower() in h.lower():
                return i
        return -1
    ci_col  = col("chain id")
    cn_col  = col("chain name")
    vi_col  = col("vendor id")
    vn_col  = col("vendor name")
    am_col  = col("am name")
    chains = {}
    for row in all_vals[header_row + 1:]:
        def cell(i):
            return str(row[i]).strip() if i >= 0 and i < len(row) else ""
        cid  = cell(ci_col)
        cname = cell(cn_col)
        vid  = cell(vi_col)
        vname = cell(vn_col)
        am   = cell(am_col)
        if not cid or not vid:
            continue
        if cid not in chains:
            chains[cid] = {"chain_id": cid, "chain_name": cname, "am": am, "vendors": []}
        chains[cid]["vendors"].append({"vendor_id": vid, "vendor_name": vname, "am": am})
    result = sorted(chains.values(), key=lambda c: c["chain_name"].lower())
    return result


# ── area_performance: per-area metrics keyed {chainId: {month: [rows]}} ──────
def fetch_area_performance(gc):
    rows = gc.open_by_key(SHEET_IDS["area_performance"]).sheet1.get_all_records()
    # result[chainId][month] = [row, ...]
    result = defaultdict(lambda: defaultdict(list))
    for r in rows:
        cid   = str(r.get("Chain ID", "")).strip()
        month = abbr(r.get("Local Order Month Name", ""))
        if not cid or month not in MONTH_ORDER:
            continue
        orders = safe_int(r.get("Net Orders", 0))
        row = {
            "areaId":       str(r.get("Area Id",    "")).strip(),
            "areaName":     str(r.get("Area Name",  "")).strip(),
            "vendorId":     str(r.get("Vendor Id",  "")).strip(),
            "vendorName":   str(r.get("Vendor Name (English)", "")).strip(),
            "netOrders":    orders,
            "netFailed":    safe_int(r.get("Vendor Net Failed Orders", 0)),
            "vfrPct":       safe_float(r.get("Vendor Net Fail Rate", 0)),
            "inCases":      safe_int(r.get("Incoming Cases", 0)),
            "vendorFault":  safe_int(r.get("Vendor Fault Incoming Cases", 0)),
            "crPct":        safe_float(r.get("Contact Rate", 0)),
            "vendorCrPct":  safe_float(r.get("Vendor Contact Rate", 0)),
            "vendorFaultCr":safe_float(r.get("Vendor Fault Customer Contact Rate", 0)),
            "missingItems": safe_int(r.get("Vendor Fault Incoming Cases (Missing Items)", 0)),
            "lateDelivery": safe_int(r.get("Vendor Fault Incoming Cases (Late Delivery)", 0)),
            "orderQuality": safe_int(r.get("Vendor Fault Incoming Cases (Order Quality)", 0)),
        }
        result[cid][month].append(row)
    return result


def _slim_area(row):
    """Compress row to short keys, drop zeros (except netOrders)."""
    out = {}
    for long, short in _AREA_KEY.items():
        v = row.get(long)
        if v is None:
            continue
        if isinstance(v, (int, float)) and v == 0 and long != "netOrders":
            continue
        out[short] = v
    return out


# ── Main ──────────────────────────────────────────────────────────────────────
def build():
    print(f"[{datetime.now(timezone.utc).isoformat()}] Authenticating …")
    creds = Credentials.from_service_account_file(CREDS_FILE, scopes=SCOPES)
    gc    = gspread.authorize(creds)

    print("  mom_performance (VFR + contact rates) …")
    mom_data = fetch_mom(gc)

    print("  vendor_performance (vendors + AM VFR) …")
    vendors, am_vfr = fetch_vendors(gc)

    print("  coverage_area (chains + city) …")
    vid_to_chain, chain_names = fetch_chains(gc)

    print("  delivery_time (cities) …")
    cities = fetch_cities(gc)

    print("  vfo_reason (cancellation reasons) …")
    reasons = fetch_reasons(gc)

    print("  chain_performance (chain-level metrics + OOS) …")
    chain_data = fetch_chain_performance(gc)

    print("  hour_availability (availability %) …")
    avail_map = fetch_availability(gc)
    for c in chain_data:
        c["availPct"] = avail_map.get((c["chainId"], c["month"]), None)

    print("  deepdive (order-level detail) …")
    deepdive = fetch_deepdive(gc)

    print("  area_performance (per-area metrics) …")
    area_data = fetch_area_performance(gc)

    print("  local_shops (branch-to-vendor mapping) …")
    local_shops = fetch_local_shops(gc)
    os.makedirs(os.path.dirname(LOCAL_SHOPS_FILE), exist_ok=True)
    with open(LOCAL_SHOPS_FILE, "w", encoding="utf-8") as f:
        json.dump(local_shops, f, ensure_ascii=False, indent=2)
    print(f"    → {LOCAL_SHOPS_FILE}  ({len(local_shops)} chains)")

    # Enrich vendors
    for v in vendors:
        cid = vid_to_chain.get(v["vendorId"], "")
        v["chainId"]   = cid
        v["chainName"] = chain_names.get(cid, "")
        v["city"]      = cities.get(v["vendorId"], "")

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "vfr_targets":  VFR_TARGETS,
        "mom_data":     mom_data,
        "vendor_data":  vendors,
        "am_vfr":       am_vfr,
        "vfo_reasons":  reasons,
        "chain_data":   chain_data,
        # deepdive and area_data are written as separate per-month files below
        "filters": {
            "months":       [d["month"] for d in mom_data],
            "am_names":     sorted({v["amName"]    for v in vendors if v["amName"]}),
            "cities":       sorted({v["city"]      for v in vendors if v["city"]}),
            "chain_ids":    sorted({v["chainId"]   for v in vendors if v["chainId"]}),
            "chain_names":  sorted({v["chainName"] for v in vendors if v["chainName"]}),
            "vendor_ids":   sorted({v["vendorId"]  for v in vendors}),
            "vendor_names": sorted({v["vendorName"]for v in vendors if v["vendorName"]}),
        },
    }

    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size_mb = os.path.getsize(OUT_FILE) / 1_048_576
    print(f"  → data.json  {size_mb:.2f} MB")

    # Write per-month deepdive files
    os.makedirs(DEEPDIVE_DIR, exist_ok=True)
    all_months = set()
    for months in deepdive.values():
        all_months.update(months.keys())
    for month in sorted(all_months):
        monthly = {cid: m[month] for cid, m in deepdive.items() if month in m}
        path = os.path.join(DEEPDIVE_DIR, f"{month}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(monthly, f, ensure_ascii=False, separators=(",", ":"))
        print(f"  → deepdive/{month}.json  {os.path.getsize(path)/1_048_576:.2f} MB  ({len(monthly)} chains)")

    # Write per-month area files (short keys, zeros stripped)
    os.makedirs(AREA_DIR, exist_ok=True)
    area_months = set()
    for months in area_data.values():
        area_months.update(months.keys())
    for month in sorted(area_months):
        monthly = {}
        for cid, m in area_data.items():
            rows_slim = [_slim_area(r) for r in m.get(month, []) if r.get("netOrders", 0) > 0]
            if rows_slim:
                monthly[cid] = rows_slim
        path = os.path.join(AREA_DIR, f"{month}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(monthly, f, ensure_ascii=False, separators=(",", ":"))
        print(f"  → area/{month}.json  {os.path.getsize(path)/1_048_576:.2f} MB  ({len(monthly)} chains)")

    print(f"Done  ({len(vendors)} vendors, {len(mom_data)} months, "
          f"{len(am_vfr)} AMs, {len(chain_data)} chain-months, "
          f"{len(deepdive)} chains in deepdive, {len(area_data)} chains in area)")


if __name__ == "__main__":
    build()
