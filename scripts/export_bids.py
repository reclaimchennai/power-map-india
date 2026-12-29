#!/usr/bin/env python3
"""Write web/data/bids/bids.json for /bids/: short-term power auctions (MSTC DEEP, scrapers/mstc_deep.py).

  buyers    [name, ...]; Tamil Nadu's utility appears under three names on MSTC and is one buyer here
  auctions  [ref, buyer index, date]
  requests  one row per requisition: [auction index, MW asked, delivery from, to, daily slot from, to,
            MW allotted, average price weighted by MW, lowest, highest, allotments]
  upcoming  [ref, buyer, bid start, bid end] still to close
  tn        the latest Tamil Nadu evening result, for the map's side panel (also written alone as tn.json)

A slot is "evening" when it starts at 17:00 or later (the page applies the same rule). Requests of different auctions
are never added up: the same delivery month is often auctioned again. Run by scrapers/collect.py after every pass.
"""
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "power.db"
OUT = ROOT / "web" / "data" / "bids"
TN = re.compile(r"TAMIL ?NADU|TANGEDCO|TNPDCL|TNEB", re.I)
NAMES = {  # one buyer under several spellings, or a shouting legal name
    "Andhra Pradesh Power Co-Ordination Committee (APPCC)": "APPCC (Andhra Pradesh)", "APPCC": "APPCC (Andhra Pradesh)",
    "GUJARAT URJA VIKAS NIGAM LIMITED": "GUVNL (Gujarat)", "GUVNL": "GUVNL (Gujarat)",
    "HARYANA POWER PURCHASE CENTRE(A JOINT FORUM OF UHBVN&DHBVN)": "Haryana Power Purchase Centre",
    "MAHARASHTRA STATE ELECTRICITY CO LTD": "Maharashtra State Electricity",
    "WEST BENGAL STATE ELECTRICITY DISTRIBUTION COMPANY LIMITED": "West Bengal State Electricity Distribution",
    "SOUTHERN POWER DISTRIBUTION COMPANY OF TELANGANA LTD": "Southern Power Distribution, Telangana",
    "TATA POWER DELHI DISTRIBUTION LIMITED": "Tata Power Delhi", "PSPCL": "PSPCL (Punjab)", "KSEBL": "KSEBL (Kerala)",
    "RUVNL": "RUVNL (Rajasthan)", "UPCL": "UPCL (Uttarakhand)", "BSPHCL": "BSPHCL (Bihar)", "HPSEBL": "HPSEBL (Himachal Pradesh)",
    "MPPMCL": "MPPMCL (Madhya Pradesh)", "MP Power Management Company Ltd": "MPPMCL (Madhya Pradesh)",
    "CSPDL": "CSPDL (Chhattisgarh)", "PCKL": "PCKL (Karnataka)",
    "Assam Power Distribution Company Ltd": "APDCL (Assam)", "APDCL": "APDCL (Assam)",
}


def buyer(b):
    return "Tamil Nadu" if TN.search(b) else NAMES.get(b, b)


def evening(slot_from):
    return slot_from is not None and slot_from >= "17:00"


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days + 1


def write(name, obj):
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / f".{name}.tmp"
    tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    os.replace(tmp, OUT / name)


def summary(aucs, reqs, names):
    """Latest Tamil Nadu auction with an evening slot: MW asked and allotted, averaged over its delivery days."""
    tn = names.index("Tamil Nadu") if "Tamil Nadu" in names else None
    ev = [r for r in reqs if aucs[r[0]][1] == tn and evening(r[4]) and r[2] and r[3]]
    if not ev:
        return None
    ai = max({r[0] for r in ev}, key=lambda i: aucs[i][2])
    mine = [r for r in ev if r[0] == ai]
    w = sum(days(r[2], r[3]) for r in mine)
    got = sum(r[6] * days(r[2], r[3]) for r in mine)
    return {"ref": aucs[ai][0], "date": aucs[ai][2], "from": min(r[2] for r in mine), "to": max(r[3] for r in mine),
            "asked": round(sum(r[1] * days(r[2], r[3]) for r in mine) / w), "allotted": round(got / w),
            "price": round(sum(r[6] * (r[7] or 0) * days(r[2], r[3]) for r in mine) / got, 2) if got else None}


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=60)
    names, aucs, idx, reqs = [], [], {}, []
    for portal, eid, ref, b, start in con.execute(
            "SELECT portal, event_id, ref, buyer, auction_start FROM deep_events WHERE term='short' AND auction_start IS NOT NULL ORDER BY auction_start, event_id"):
        n = buyer(b)
        if n not in names:
            names.append(n)
        idx[(portal, eid)] = len(aucs)
        aucs.append([ref, names.index(n), start[:10]])
    for p, e, q, f, t, sf, st, got, avg, lo, hi, n in con.execute("""
            SELECT portal, event_id, qty_mw, from_date, to_date, slot_from, slot_to, coalesce(sum(allotted_mw), 0),
                   sum(allotted_mw * accepted_price) / nullif(sum(allotted_mw), 0),
                   min(CASE WHEN allotted_mw > 0 THEN accepted_price END), max(CASE WHEN allotted_mw > 0 THEN accepted_price END),
                   count(CASE WHEN allotted_mw > 0 THEN 1 END)
            FROM deep_requisitions LEFT JOIN deep_bids USING (portal, event_id, sl)
            GROUP BY portal, event_id, sl ORDER BY portal, event_id, sl"""):
        if (p, e) in idx and f and t and q and t >= f:
            reqs.append([idx[(p, e)], q, f, t, sf, st, round(got, 1), avg and round(avg, 3), lo, hi, n])
    now = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).isoformat()[:19]
    up = [[r, buyer(b), s, x] for r, b, s, x in
          con.execute("SELECT ref, buyer, bid_start, bid_end FROM deep_upcoming WHERE bid_end > ? AND last_seen >= (SELECT datetime(max(last_seen), '-1 day') FROM deep_upcoming) ORDER BY bid_start", (now,))]
    checked = con.execute("SELECT max(ts) FROM scrape_log WHERE source='mstc_deep' AND status='ok'").fetchone()[0]
    con.close()
    tn = summary(aucs, reqs, names)
    write("bids.json", {"checked": checked and checked.replace(" ", "T") + "Z", "buyers": names, "auctions": aucs, "requests": reqs, "upcoming": up})
    write("tn.json", tn)
    print(f"bids.json: {len(aucs)} auctions, {len(reqs)} requests, {len(names)} buyers, {(OUT / 'bids.json').stat().st_size / 1e3:.0f} kB; TN {tn}")


if __name__ == "__main__":
    main()
