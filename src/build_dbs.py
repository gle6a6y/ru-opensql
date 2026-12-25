"""Собирает 4 SQLite-базы из сырых JSON data.mos.ru.

Базы:
  ngpt      — наземный городской транспорт: маршруты, остановки, рейсы, календарь, предприятия
  metro     — линии метро и пассажиропоток по станциям
  ridership — пассажиропоток по видам транспорта (месяцы и годы)
  tariffs   — тарифы, зоны действия, перевозчики
"""
import ast
import json
import os
import re
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
DB_DIR = os.path.join(ROOT, "data", "databases")
os.makedirs(DB_DIR, exist_ok=True)

MONTHS = {
    "Январь": 1, "Февраль": 2, "Март": 3, "Апрель": 4, "Май": 5, "Июнь": 6,
    "Июль": 7, "Август": 8, "Сентябрь": 9, "Октябрь": 10, "Ноябрь": 11, "Декабрь": 12,
}
QUARTERS = {"I квартал": 1, "II квартал": 2, "III квартал": 3, "IV квартал": 4}


def load(dataset_id):
    raw = open(os.path.join(RAW, f"{dataset_id}.json"), "rb").read()
    for enc in ("utf-8", "cp1251", "utf-16", "utf-8-sig"):
        try:
            return json.loads(raw.decode(enc))
        except Exception:
            continue
    raise ValueError(f"cannot decode {dataset_id}")


def to_int(v, default=None):
    if v is None:
        return default
    s = str(v).strip()
    if s in ("", "-", "None", "null"):
        return default
    try:
        return int(float(s.replace(",", ".")))
    except ValueError:
        return default


def to_real(v, default=None):
    if v is None:
        return default
    s = str(v).strip()
    if s in ("", "-", "None", "null"):
        return default
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return default


def parse_point(s):
    """'[{type: Point, coordinates: [lon, lat]}]' -> (lat, lon)"""
    if not s:
        return None, None
    v = s
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except Exception:
            m = re.search(r"coordinates[^\[]*\[([-\d.]+)[,\s]+([-\d.]+)", v)
            if m:
                return float(m.group(2)), float(m.group(1))
            return None, None
    if isinstance(v, list) and v:
        v = v[0]
    if isinstance(v, dict) and "coordinates" in v:
        try:
            lon, lat = v["coordinates"][:2]
            return float(lat), float(lon)
        except Exception:
            return None, None
    return None, None


def parse_list_field(s, key):
    if not s:
        return []
    v = s
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except Exception:
            return []
    if isinstance(v, list):
        return [str(x[key]) for x in v if isinstance(x, dict) and key in x]
    if isinstance(v, dict) and key in v:
        return [str(v[key])]
    return []


def normalize_transport_type(s):
    if isinstance(s, (list, tuple)):
        return ", ".join(str(x) for x in s)
    s = (s or "").strip()
    if s.startswith("["):
        try:
            v = ast.literal_eval(s)
            if isinstance(v, list):
                return ", ".join(str(x) for x in v)
        except Exception:
            pass
    return s


def new_db(name):
    path = os.path.join(DB_DIR, f"{name}.sqlite")
    if os.path.exists(path):
        os.remove(path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn, path


def build_ngpt():
    routes = load(60664)
    stops = load(60662)
    trips = load(60665)
    calendar = load(60666)
    agencies = load(60663)

    conn, path = new_db("ngpt")
    conn.executescript(
        """
        CREATE TABLE agencies (
            agency_code INTEGER PRIMARY KEY,
            agency_name TEXT NOT NULL,
            agency_url TEXT,
            agency_timezone TEXT
        );
        CREATE TABLE routes (
            route_id INTEGER PRIMARY KEY,
            agency_code INTEGER NOT NULL REFERENCES agencies(agency_code),
            route_short_name TEXT NOT NULL,
            route_long_name TEXT NOT NULL,
            route_type INTEGER NOT NULL
        );
        CREATE TABLE stops (
            stop_id INTEGER PRIMARY KEY,
            stop_name TEXT NOT NULL,
            transport_type TEXT NOT NULL,
            has_pavilion INTEGER NOT NULL,
            electrification TEXT NOT NULL,
            operator_name TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL
        );
        CREATE TABLE calendar (
            service_id INTEGER PRIMARY KEY,
            monday INTEGER NOT NULL,
            tuesday INTEGER NOT NULL,
            wednesday INTEGER NOT NULL,
            thursday INTEGER NOT NULL,
            friday INTEGER NOT NULL,
            saturday INTEGER NOT NULL,
            sunday INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL
        );
        CREATE TABLE trips (
            trip_id TEXT PRIMARY KEY,
            route_id INTEGER NOT NULL REFERENCES routes(route_id),
            service_id INTEGER NOT NULL REFERENCES calendar(service_id),
            direction_id INTEGER NOT NULL
        );
        CREATE INDEX idx_trips_route ON trips(route_id);
        CREATE INDEX idx_trips_service ON trips(service_id);
        CREATE INDEX idx_routes_agency ON routes(agency_code);
        """
    )

    conn.executemany(
        "INSERT INTO agencies VALUES (?,?,?,?)",
        [(to_int(a["agency_code"]), a["agency_name"], a.get("agency_url") or None, a.get("agency_timezone") or None)
         for a in agencies],
    )
    conn.executemany(
        "INSERT INTO routes VALUES (?,?,?,?,?)",
        [(to_int(r["route_id"]), to_int(r["agency_code"]), str(r["route_short_name"]),
          str(r["route_long_name"]), to_int(r["route_type"], -1)) for r in routes],
    )
    stop_rows = []
    for s in stops:
        lat, lon = parse_point(s.get("geodata_center") or s.get("geoData"))
        if lat is None:
            continue
        stop_rows.append((
            to_int(s["stop_id"]), str(s["stop_name"]), normalize_transport_type(s.get("TransportType")),
            1 if s.get("Pavilion") == "да" else 0, str(s.get("PavilionElectrification") or ""),
            (s.get("OperatingOrgName") or None), lat, lon,
        ))
    conn.executemany("INSERT INTO stops VALUES (?,?,?,?,?,?,?,?)", stop_rows)

    def iso(d):
        s = str(d)
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"

    conn.executemany(
        "INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(to_int(c["service_id"]), *[to_int(c[k]) for k in
          ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")],
          iso(c["start_date"]), iso(c["end_date"])) for c in calendar],
    )

    route_ids = {to_int(r["route_id"]) for r in routes}
    service_ids = {to_int(c["service_id"]) for c in calendar}
    trip_rows = []
    dropped_route = dropped_service = 0
    for t in trips:
        rid = to_int(t["route_id"]); sid = to_int(t["service_id"])
        if rid not in route_ids:
            dropped_route += 1; continue
        if sid not in service_ids:
            dropped_service += 1; continue
        trip_rows.append((str(t["trip_id"]), rid, sid, to_int(t["direction_id"], 0)))
    conn.executemany("INSERT INTO trips VALUES (?,?,?,?)", trip_rows)
    conn.commit()

    print(f"ngpt: agencies {len(agencies)}, routes {len(routes)}, stops {len(stop_rows)}, "
          f"calendar {len(calendar)}, trips {len(trip_rows)} (dropped route {dropped_route}, service {dropped_service})")
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    print("  fk_check:", fk[:5], "count", len(fk))
    conn.close()
    return path


def build_metro():
    flow = load(62743)
    lines = load(62741)
    conn, path = new_db("metro")
    conn.executescript(
        """
        CREATE TABLE lines (
            line TEXT PRIMARY KEY,
            stations_count INTEGER,
            length_km REAL,
            carriages_count INTEGER
        );
        CREATE TABLE station_flow (
            id INTEGER PRIMARY KEY,
            station_name TEXT NOT NULL,
            line TEXT NOT NULL REFERENCES lines(line),
            year INTEGER NOT NULL,
            quarter INTEGER NOT NULL,
            incoming_passengers INTEGER NOT NULL,
            outgoing_passengers INTEGER NOT NULL
        );
        CREATE INDEX idx_flow_line ON station_flow(line);
        CREATE INDEX idx_flow_year ON station_flow(year);
        """
    )
    line_rows = [(l["Line"], to_int(l["NumberOfStations"]), to_real(l["MetroLineLength"]),
                  to_int(l["NumberOfCarriages"])) for l in lines]
    line_names = {x[0] for x in line_rows}
    extra = sorted({f["Line"] for f in flow} - line_names)
    for name in extra:
        line_rows.append((name, None, None, None))
    conn.executemany("INSERT INTO lines VALUES (?,?,?,?)", line_rows)

    flow_rows = []
    for i, f in enumerate(flow, 1):
        flow_rows.append((i, str(f["NameOfStation"]), str(f["Line"]), to_int(f["Year"]),
                          QUARTERS.get(f["Quarter"], None), to_int(f["IncomingPassengers"], 0),
                          to_int(f["OutgoingPassengers"], 0)))
    conn.executemany("INSERT INTO station_flow VALUES (?,?,?,?,?,?,?)", flow_rows)
    conn.commit()
    print(f"metro: lines {len(line_rows)} (extra from flow: {extra}), station_flow {len(flow_rows)}")
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    print("  fk_check:", fk[:5], "count", len(fk))
    conn.close()
    return path


def build_ridership():
    monthly = load(62521)
    conn, path = new_db("ridership")
    conn.executescript(
        """
        CREATE TABLE monthly (
            id INTEGER PRIMARY KEY,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            month_name TEXT NOT NULL,
            transport_type TEXT NOT NULL,
            passengers INTEGER NOT NULL
        );
        """
    )
    mrows = [(to_int(r["ID"]), to_int(r["Year"]), MONTHS[r["Month"]], r["Month"],
              r["TransportType"], to_int(r["PassengerTraffic"])) for r in monthly]
    conn.executemany("INSERT INTO monthly VALUES (?,?,?,?,?,?)", mrows)
    conn.commit()
    print(f"ridership: monthly {len(mrows)}")
    conn.close()
    return path


def build_tariffs():
    tariffs = load(658)
    conn, path = new_db("tariffs")
    conn.executescript(
        """
        CREATE TABLE tariffs (
            id INTEGER PRIMARY KEY,
            tariff_name TEXT NOT NULL,
            ticket_cost INTEGER NOT NULL,
            transport_type TEXT NOT NULL,
            ticket_validity TEXT NOT NULL,
            number_of_zones INTEGER,
            tariff_distance TEXT
        );
        CREATE TABLE tariff_zones (
            tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
            zone TEXT NOT NULL,
            PRIMARY KEY (tariff_id, zone)
        );
        CREATE TABLE tariff_carriers (
            tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
            carrier TEXT NOT NULL,
            PRIMARY KEY (tariff_id, carrier)
        );
        CREATE INDEX idx_tz_tariff ON tariff_zones(tariff_id);
        CREATE INDEX idx_tc_tariff ON tariff_carriers(tariff_id);
        """
    )
    trows, zrows, crows = [], [], []
    for t in tariffs:
        tid = to_int(t["ID"])
        dist = t.get("TariffDistance")
        if dist == "-":
            dist = None
        trows.append((tid, t["NameOfTariff"], to_int(t["TicketCost"], 0), t["TypeOfTransport"],
                      t["TicketValidity"], to_int(t.get("NumberOfZone")), dist))
        for z in parse_list_field(t.get("TicketZone"), "TicketZone"):
            zrows.append((tid, z))
        for c in parse_list_field(t.get("NameOfCarrier"), "NameOfCarrier"):
            crows.append((tid, c))
    conn.executemany("INSERT INTO tariffs VALUES (?,?,?,?,?,?,?)", trows)
    conn.executemany("INSERT OR IGNORE INTO tariff_zones VALUES (?,?)", zrows)
    conn.executemany("INSERT OR IGNORE INTO tariff_carriers VALUES (?,?)", crows)
    conn.commit()
    print(f"tariffs: rows {len(trows)}, zones {len(zrows)}, carriers {len(crows)}")
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    print("  fk_check:", fk[:5], "count", len(fk))
    conn.close()
    return path


if __name__ == "__main__":
    for fn in (build_ngpt, build_metro, build_ridership, build_tariffs):
        fn()
    print("done")
