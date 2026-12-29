"""DEEP e-reverse-auction results: short- and medium-term power bought by discoms, all India (MSTC).

Under the Ministry of Power's DEEP guidelines every discom's short-term (up to 1 year) and medium-term
(1-5 years) power purchase runs as an e-reverse auction on MSTC's National e-Bidding Portal. The result page
is public, no login:
  https://www.mstcecommerce.com/auctionhome/ppa/admin/Views/deep_result.jsp
  POST evttype=short|medium, flag=2, flag1=2       -> <select auc_id> listing every event (2015-16 on, ~1,000)
  POST evttype=..., auc_id=<id>, flag=1, flag1=1   -> one event: requisitions and the bids allotted against them
The upgraded portal (/auctionhome/ppan/, for events with bid start on or after 16 Dec 2026) lists upcoming
events on its home page; its result page 404s for now, so it is probed every run and used once it answers.

Per requisition the page gives the delivery point, the quantity asked (MW) and the delivery window
("From 01.11.2026:00.00 to 30.11.2026:24.00": dates, then the daily time slot). Each bid row: booked MW,
booked price, allotted MW, accepted price (Rs/kWh, as published) and IPO (initial price offer) or RA
(won in the reverse auction). A requisition with no rows got no bids. The page does not print a unit; Rs/kWh is
inferred from the levels (2.89 in 2016, 3.42 for solar in 2026). Autumn 2026 has allotments at 35 and up to 41.5:
these are published results, not placeholders. "Allotted" is the auction outcome, not proof that the buyer signed
or that the power flowed. Sellers are not named.

Tables: deep_events, deep_requisitions, deep_bids, deep_upcoming. Raw result pages are kept in raw/mstc/deep/.

    python -m scrapers.mstc_deep            # new events + re-read the last 30 days (collect.py, every 6 h)
    python -m scrapers.mstc_deep --all      # backfill every listed event
    python -m scrapers.mstc_deep --reparse  # re-read the stored raw pages after a parser change
    python -m scrapers.mstc_deep --buyer TAMILNADU   # print a buyer's recent results
"""
import html
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scrapers import netfetch
from store import connect, log

BASE = "https://www.mstcecommerce.com/auctionhome"
RESULT = BASE + "/{portal}/admin/Views/deep_result.jsp"
UPCOMING = BASE + "/ppan/index.jsp"
RAW = Path(__file__).resolve().parent.parent / "raw" / "mstc" / "deep"
UA = {"User-Agent": "Mozilla/5.0 (reclaimchennai power map; +https://power.reclaimchennai.city)"}
TERMS = ("short", "medium")

SCHEMA = """
CREATE TABLE IF NOT EXISTS deep_events (
    event_id INTEGER NOT NULL,
    portal TEXT NOT NULL,            -- ppa (old) | ppan (upgraded, Dec 2026 on)
    term TEXT,                       -- short | medium (the listing it came from)
    ref TEXT,                        -- e.g. TAMILNADU GENERATION AND DISTRIBUTION CORPN LTD/Short/26-27/RA/89
    buyer TEXT,                      -- first part of ref
    fy TEXT,                         -- 26-27
    auction_start TEXT, auction_end TEXT,   -- ISO, IST
    n_requisitions INTEGER, n_bids INTEGER,
    fetched TEXT,
    PRIMARY KEY (portal, event_id)
);
CREATE TABLE IF NOT EXISTS deep_requisitions (
    portal TEXT NOT NULL, event_id INTEGER NOT NULL, sl INTEGER NOT NULL,
    requisition TEXT,                -- '01 (TN STATE PERIPHERY)'
    delivery_point TEXT,             -- 'TN STATE PERIPHERY'
    qty_mw REAL,
    from_date TEXT, to_date TEXT,    -- ISO delivery dates
    slot_from TEXT, slot_to TEXT,    -- daily slot 'HH:MM' (24:00 kept as published)
    description TEXT,
    PRIMARY KEY (portal, event_id, sl)
);
CREATE TABLE IF NOT EXISTS deep_bids (
    portal TEXT NOT NULL, event_id INTEGER NOT NULL, sl INTEGER NOT NULL, seq INTEGER NOT NULL,
    booked_mw REAL, booked_price REAL, allotted_mw REAL, accepted_price REAL,   -- Rs/kWh as published
    bid_type TEXT,                   -- IPO | RA
    PRIMARY KEY (portal, event_id, sl, seq)
);
CREATE TABLE IF NOT EXISTS deep_upcoming (
    ref TEXT PRIMARY KEY, buyer TEXT, bid_start TEXT, bid_end TEXT, first_seen TEXT, last_seen TEXT
);
CREATE VIEW IF NOT EXISTS deep_results AS
SELECT e.event_id, e.portal, e.term, e.ref, e.buyer, e.fy, e.auction_start, r.sl, r.delivery_point, r.qty_mw,
       r.from_date, r.to_date, r.slot_from, r.slot_to, b.seq, b.bid_type, b.booked_mw, b.allotted_mw,
       b.booked_price, b.accepted_price
FROM deep_events e JOIN deep_requisitions r USING (portal, event_id)
LEFT JOIN deep_bids b USING (portal, event_id, sl);
"""


def db():
    con = connect()
    con.executescript(SCHEMA)
    return con


def post(portal, data):
    r = netfetch.get(RESULT.format(portal=portal), method="POST", data=data, headers=UA, timeout=90, verify=False)
    r.encoding = r.encoding or "latin-1"
    return r.text


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def num(s):
    try:
        return float(s.replace(",", ""))
    except (ValueError, AttributeError):
        return None


def listing(portal, term):
    """[(event_id, ref)] in the portal's dropdown for this term."""
    page = post(portal, {"flag": "2", "flag1": "2", "evttype": term})
    sel = re.search(r'<select name="auc_id".*?</select>', page, re.S)
    if not sel:
        return []
    return [(int(v), clean(t)) for v, t in re.findall(r'<option value="(\d+)"\s*>([^<]*)', sel.group(0)) if int(v) > 1]


def dt(s):
    """'29/10/2026 13:00:00' -> '2026-10-29T13:00:00'"""
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y %H:%M:%S").isoformat()
    except ValueError:
        return None


def window(desc):
    """'From 01.11.2026:00.00 to 30.11.2026:24.00' -> (from_date, to_date, slot_from, slot_to)"""
    m = re.search(r"(\d\d)\.(\d\d)\.(\d{4}):(\d{1,2})\.(\d\d)\s*to\s*(\d\d)\.(\d\d)\.(\d{4}):(\d{1,2})\.(\d\d)", desc)
    if not m:
        return None, None, None, None
    g = m.groups()
    return f"{g[2]}-{g[1]}-{g[0]}", f"{g[7]}-{g[6]}-{g[5]}", f"{g[3]:0>2}:{g[4]}", f"{g[8]:0>2}:{g[9]}"


def parse(page):
    """-> (meta, requisitions, bids) from one event's result page; meta None when the page has no result."""
    m = re.search(r"Event Ref\. No\..*?<td[^>]*>(.*?)</td>.*?Period\s*:.*?<td[^>]*>(.*?)</td>", page, re.S)
    if not m:
        return None, [], []
    ref, period = clean(m.group(1)), clean(m.group(2))
    a, _, b = period.partition(" To ")
    meta = {"ref": ref, "auction_start": dt(a), "auction_end": dt(b)}
    reqs, bids = [], []
    body = page[m.end():]
    # each requisition is an outer <tr> with four termsans2h6 cells, then a nested table of bid rows
    for blk in re.split(r'<tr bgcolor="#(?:F2F2F2|E1E1FF)"\s*>', body)[1:]:
        cells = re.findall(r'<td class="termsans2h6"[^>]*>(.*?)</t[dh]>', blk, re.S)
        if len(cells) < 4 or not clean(cells[0]).isdigit():
            continue
        sl = int(clean(cells[0]))
        req, qty, desc = clean(cells[1]), clean(cells[2]), clean(cells[3])
        point = re.search(r"\((.*)\)", req)
        q = re.match(r"([\d.,]+)", qty)
        reqs.append((sl, req, point.group(1).strip() if point else None, num(q.group(1)) if q else None,
                     *window(desc), desc))
        inner = cells[4:]
        for seq, i in enumerate(range(0, len(inner) - 4, 5), 1):
            r = [clean(c) for c in inner[i:i + 5]]
            bids.append((sl, seq, num(r[0]), num(r[1]), num(r[2]), num(r[3]), r[4] or None))
    return meta, reqs, bids


def save(con, portal, event_id, term, meta, reqs, bids):
    ref = meta["ref"]
    parts = ref.split("/")
    fy = next((p for p in parts if re.fullmatch(r"\d\d-\d\d", p)), None)
    with con:
        con.execute("DELETE FROM deep_requisitions WHERE portal=? AND event_id=?", (portal, event_id))
        con.execute("DELETE FROM deep_bids WHERE portal=? AND event_id=?", (portal, event_id))
        con.execute("INSERT OR REPLACE INTO deep_events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (event_id, portal, term, ref, parts[0].strip(), fy, meta["auction_start"], meta["auction_end"],
                     len(reqs), len(bids), datetime.now(timezone.utc).isoformat(timespec="seconds")))
        con.executemany("INSERT INTO deep_requisitions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        [(portal, event_id, *r) for r in reqs])
        con.executemany("INSERT INTO deep_bids VALUES (?,?,?,?,?,?,?,?,?)", [(portal, event_id, *b) for b in bids])


def fetch_event(con, portal, event_id, term):
    page = post(portal, {"flag": "1", "flag1": "1", "evttype": term, "auc_id": str(event_id)})
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{portal}-{event_id}.html").write_text(page, encoding="utf-8")
    meta, reqs, bids = parse(page)
    if meta:
        save(con, portal, event_id, term, meta, reqs, bids)
    return meta, len(reqs), len(bids)


def upcoming(con):
    page = netfetch.get(UPCOMING, headers=UA, timeout=60, verify=False).text
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    n = 0
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        c = [clean(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 4 and "/RA/" in c[1]:
            s, e = (datetime.strptime(x, "%d-%m-%Y %H:%M:%S").isoformat() if re.match(r"\d\d-\d\d-\d{4} ", x) else None
                    for x in c[2:4])
            with con:
                con.execute("""INSERT INTO deep_upcoming VALUES (?,?,?,?,?,?)
                               ON CONFLICT(ref) DO UPDATE SET bid_start=excluded.bid_start, bid_end=excluded.bid_end,
                               last_seen=excluded.last_seen""", (c[1], c[1].split("/")[0].strip(), s, e, now, now))
            n += 1
    return n


def reparse():
    """Re-read every stored raw page with the current parser (no network)."""
    con, n = db(), 0
    terms = {(p, e): t for p, e, t in con.execute("SELECT portal, event_id, term FROM deep_events")}
    for (portal, event_id), term in terms.items():
        f = RAW / f"{portal}-{event_id}.html"
        meta, reqs, bids = parse(f.read_text(encoding="utf-8")) if f.exists() else (None, [], [])
        if meta and reqs:
            save(con, portal, event_id, term, meta, reqs, bids)
            n += 1
    con.close()
    return f"{n} events re-parsed"


def run(all_events=False, recent_days=30, pause=1.0, limit=None):
    """limit: most events fetched in one call, so a collector pass is never held up by a backlog (newest first)."""
    con = db()
    stored = {(p, e): s for p, e, s in con.execute("SELECT portal, event_id, auction_start FROM deep_events")}
    cutoff = (datetime.now() - timedelta(days=recent_days)).isoformat()
    new = refreshed = failed = 0
    lists_failed = 0
    portals = ["ppa"]
    try:  # the upgraded portal: results page not live yet (404) as of Dec 2026
        if listing("ppan", "short") is not None:
            portals.append("ppan")
    except Exception:
        pass
    for portal in portals:
        for term in TERMS:
            try:
                events = listing(portal, term)
                if not events and portal == "ppa":
                    raise ValueError("no events in the dropdown (page changed?)")
            except Exception as e:
                lists_failed += 1
                print("deep", portal, term, "listing failed:", e)
                continue
            for event_id, ref in events:
                if limit and new + refreshed + failed >= limit:
                    break
                start = stored.get((portal, event_id))
                if (portal, event_id) in stored and not all_events and (start or "") < cutoff:
                    continue
                try:
                    meta, nr, nb = fetch_event(con, portal, event_id, term)
                    if not meta or not nr:
                        raise ValueError("no result table on the page")
                    if (portal, event_id) in stored:
                        refreshed += 1
                    else:
                        new += 1
                    if all_events and (new + refreshed) % 50 == 0:
                        print(f"  {new + refreshed} events ({ref})")
                except Exception as e:
                    failed += 1
                    print("deep", event_id, ref, "failed:", e)
                time.sleep(pause)
    try:
        nu = upcoming(con)
    except Exception as e:
        nu = 0
        print("deep upcoming failed:", e)
    total = con.execute("SELECT count(*) FROM deep_events").fetchone()[0]
    con.close()
    detail = f"{new} new, {refreshed} re-read, {failed} failed, {lists_failed} lists failed, {nu} upcoming; {total} events stored; portals {portals}"
    # a few events have no readable result; only a failed listing or widespread failures count as an error
    bad = lists_failed or failed > max(3, 0.1 * (new + refreshed + failed))
    log("mstc_deep", "error" if bad else "ok", detail)
    return detail


def show(buyer, limit=40):
    con = db()
    for r in con.execute("""SELECT auction_start, ref, sl, delivery_point, qty_mw, from_date, to_date, slot_from, slot_to,
                                   bid_type, allotted_mw, accepted_price
                            FROM deep_results WHERE buyer LIKE ? ORDER BY auction_start DESC, sl, seq LIMIT ?""",
                         (f"%{buyer}%", limit)):
        print(*r, sep=" | ")


if __name__ == "__main__":
    if "--buyer" in sys.argv:
        show(sys.argv[sys.argv.index("--buyer") + 1])
    elif "--reparse" in sys.argv:
        print(reparse())
    else:
        print(run(all_events="--all" in sys.argv))
