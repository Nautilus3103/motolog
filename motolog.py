"""
MotoLog v3.1 - The Universal Rider's Companion
"""
import os
import re
import sys
import json
import math
import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "motolog_data.json")


class CancelInput(Exception):
    """Raised when the user cancels an interactive prompt."""


def print_header():
    print(r"""
  __  __       _        _
 |  \/  | ___ | |_ ___ | |    ___   __ _
 | |\/| |/ _ \| __/ _ \| |   / _ \ / _` |
 | |  | | (_) | || (_) | |__| (_) | (_| |
 |_|  |_|\___/ \__\___/|_____\___/ \__, |
                                    |___/
  ========================================
   **  THE UNIVERSAL RIDER'S COMPANION  **
  ========================================
""")


# ── BIKE CLASS ────────────────────────────────────────────────────────

class Bike:
    def __init__(self, model, purchase_date, starting_odometer, tank_capacity,
                 maintenance_interval, km_since_service=0.0, fuel_level=None,
                 fuel_log=None, ride_log=None, last_service_date=None):
        self.model                = model
        self.purchase_date        = purchase_date
        self.starting_odometer    = float(starting_odometer)
        self.tank_capacity        = float(tank_capacity)
        self.maintenance_interval = float(maintenance_interval)
        self.km_since_service     = round(max(0.0, float(km_since_service)), 1)
        raw_fuel                  = self.tank_capacity if fuel_level is None else float(fuel_level)
        self.fuel_level           = round(min(max(0.0, raw_fuel), self.tank_capacity), 3)
        self.fuel_log             = fuel_log if fuel_log is not None else []
        self.ride_log             = ride_log if ride_log is not None else []
        self.last_service_date    = last_service_date

    @property
    def total_km(self):
        return round(sum(r["km"] for r in self.ride_log), 1)

    @property
    def total_litres(self):
        return round(sum(f["litres"] for f in self.fuel_log), 2)

    @property
    def total_cost(self):
        return round(sum(f["cost"] for f in self.fuel_log), 2)

    def _latest_dated_fill(self):
        dated_fills = [f for f in self.fuel_log if f.get("date")]
        if not dated_fills:
            return None
        return max(dated_fills, key=lambda f: (f["date"], f["odometer"]))

    @property
    def current_odometer(self):
        last_fill = self._latest_dated_fill()
        if last_fill is not None:
            after_km = sum(r["km"] for r in self.ride_log if r["date"] > last_fill["date"])
            return round(last_fill["odometer"] + after_km, 1)
        if self.fuel_log:
            max_odo = max(f["odometer"] for f in self.fuel_log)
            return round(max(self.starting_odometer + self.total_km, max_odo), 1)
        return round(self.starting_odometer + self.total_km, 1)

    def _completed_tank_pairs(self):
        """Return (km_this_tank, litres_burned, cost_of_refill) for each completed tank."""
        pairs = []
        for i in range(len(self.fuel_log) - 1):
            kt = self.fuel_log[i].get("km_this_tank")
            next_fill = self.fuel_log[i + 1]
            lit = next_fill.get("litres", 0.0)
            cost = next_fill.get("cost", 0.0)
            if kt is not None and kt > 0 and lit > 0:
                pairs.append((kt, lit, cost))
        return pairs

    def average_efficiency(self):
        pairs = self._completed_tank_pairs()
        if pairs:
            km_sum  = sum(p[0] for p in pairs)
            lit_sum = sum(p[1] for p in pairs)
            return round(km_sum / lit_sum, 2) if lit_sum > 0 else 0.0
        dist = max(self.current_odometer - self.starting_odometer, self.total_km)
        return round(dist / self.total_litres, 2) if self.total_litres > 0 and dist > 0 else 0.0

    def cost_per_km(self):
        pairs = self._completed_tank_pairs()
        if pairs:
            km_sum   = sum(p[0] for p in pairs)
            cost_sum = sum(p[2] for p in pairs)
            return round(cost_sum / km_sum, 4) if km_sum > 0 else 0.0
        dist = max(self.current_odometer - self.starting_odometer, self.total_km)
        return round(self.total_cost / dist, 4) if dist > 0 else 0.0

    def estimated_range(self):
        eff = self.average_efficiency()
        return round(self.fuel_level * eff, 1) if eff > 0 else 0.0

    def is_service_due(self):
        return self.km_since_service >= self.maintenance_interval

    def recompute_fuel_level(self):
        """Re-anchor fuel level from the latest refuel (full tank) minus rides after it."""
        eff = self.average_efficiency()
        last_fill = self._latest_dated_fill()
        if last_fill is not None:
            after_km = sum(r["km"] for r in self.ride_log if r["date"] > last_fill["date"])
            if eff > 0:
                self.fuel_level = round(min(max(0.0, self.tank_capacity - after_km / eff), self.tank_capacity), 3)
            else:
                self.fuel_level = round(self.tank_capacity, 3)
        elif eff > 0:
            self.fuel_level = round(min(max(0.0, self.tank_capacity - self.total_km / eff), self.tank_capacity), 3)
        else:
            self.fuel_level = round(min(max(0.0, self.fuel_level), self.tank_capacity), 3)

    def sort_ride_log(self):
        self.ride_log.sort(key=lambda r: r["date"])

    def log_ride(self, date_str, km):
        km = round(float(km), 1)
        self.ride_log.append({"date": date_str, "km": km})
        self.sort_ride_log()
        if not self.last_service_date or date_str >= self.last_service_date:
            self.km_since_service = round(self.km_since_service + km, 1)
        self.recompute_fuel_level()

    def log_refuel(self, odometer, litres, cost, date_str=None):
        self.fuel_log.append({
            "date": date_str,
            "odometer": round(float(odometer), 1),
            "litres": round(float(litres), 2),
            "cost": round(float(cost), 2),
            "km_this_tank": None,
        })
        recompute_km_this_tank(self)
        self.recompute_fuel_level()

    def reset_service_counter(self, service_date=None):
        self.km_since_service = 0.0
        self.last_service_date = service_date or datetime.date.today().isoformat()

    def to_dict(self):
        bike_dict = {
            "model": self.model,
            "purchase_date": self.purchase_date,
            "starting_odometer": self.starting_odometer,
            "tank_capacity": self.tank_capacity,
            "maintenance_interval": self.maintenance_interval,
            "km_since_service": self.km_since_service,
            "fuel_level": self.fuel_level,
        }
        if self.last_service_date:
            bike_dict["last_service_date"] = self.last_service_date
        return {
            "bike": bike_dict,
            "fuel_log": self.fuel_log,
            "ride_log": self.ride_log,
        }

    @classmethod
    def from_dict(cls, data):
        if "bike" in data:
            b = data["bike"]
            return cls(
                b["model"],
                b.get("purchase_date", ""),
                b.get("starting_odometer", 0.0),
                b["tank_capacity"],
                b["maintenance_interval"],
                b.get("km_since_service", 0.0),
                b.get("fuel_level"),
                data.get("fuel_log", []),
                data.get("ride_log", []),
                b.get("last_service_date"),
            )
        return cls(
            data["model"], "", 0.0,
            data["tank_capacity"], data["maintenance_interval"],
            data.get("km_since_service", 0.0), data.get("fuel_level"),
        )


# ── PERSISTENCE ───────────────────────────────────────────────────────

def save_data(vehicles, current_idx):
    payload = {
        "current_vehicle": current_idx,
        "vehicles": [v.to_dict() for v in vehicles],
    }
    tmp_path = DATA_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=4)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, DATA_FILE)


def load_data():
    """Return (vehicles, current_idx, ok). If data file is corrupt, ok is False."""
    if not os.path.exists(DATA_FILE):
        return [], 0, True
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("Top-level JSON must be an object.")
        if "vehicles" not in data:
            vehicles = [Bike.from_dict(data)]
            idx = 0
        else:
            vehicles = [Bike.from_dict(v) for v in data["vehicles"]]
            idx = data.get("current_vehicle", 0)
            if not isinstance(idx, int) or not (0 <= idx < len(vehicles)):
                idx = 0
        return vehicles, idx, True
    except (json.JSONDecodeError, KeyError, TypeError, ValueError, OSError) as exc:
        print(f"\n  [!] ERROR: Could not read '{DATA_FILE}': {exc}")
        print("  [!] Refusing to overwrite your data file. Please inspect or restore it.\n")
        return [], 0, False


def recompute_km_this_tank(bike):
    """Sort fuel entries by odometer/date and recalculate km_this_tank."""
    bike.fuel_log.sort(key=lambda f: (f["odometer"], f.get("date") or ""))
    for i in range(len(bike.fuel_log) - 1):
        diff = round(bike.fuel_log[i + 1]["odometer"] - bike.fuel_log[i]["odometer"], 1)
        bike.fuel_log[i]["km_this_tank"] = diff if diff >= 0 else None
    if bike.fuel_log:
        bike.fuel_log[-1]["km_this_tank"] = None


# ── INPUT HELPERS ─────────────────────────────────────────────────────

def _check_cancel(raw, allow_cancel):
    if allow_cancel and raw.strip().lower() in ("q", "cancel"):
        raise CancelInput


def get_float(prompt, min_val=0.0, max_val=None, allow_cancel=False):
    while True:
        raw = input(prompt).strip()
        _check_cancel(raw, allow_cancel)
        try:
            v = float(raw)
            if not math.isfinite(v):
                print("  [X] Enter a finite number.")
                continue
            if v < min_val:
                print(f"  [X] Must be >= {min_val}.")
                continue
            if max_val is not None and v > max_val:
                print(f"  [X] Must be <= {max_val}.")
                continue
            return v
        except ValueError:
            print("  [X] Enter a valid number.")


def get_str(prompt, allow_cancel=False):
    while True:
        v = input(prompt).strip()
        _check_cancel(v, allow_cancel)
        if v:
            return v
        print("  [X] Cannot be blank.")


def parse_date_str(raw):
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def get_date(prompt, allow_cancel=False):
    today = datetime.date.today().isoformat()
    while True:
        raw = input(prompt).strip()
        _check_cancel(raw, allow_cancel)
        if not raw:
            return today
        parsed = parse_date_str(raw)
        if parsed:
            return parsed
        print("  [X] Use DD/MM/YYYY or YYYY-MM-DD (Enter = today).")


# ── INITIAL SETUP ─────────────────────────────────────────────────────

def initial_setup(vehicles, allow_cancel=False):
    print("\n  +==================================+")
    print("  |       ADD A VEHICLE              |")
    print("  +==================================+")
    if allow_cancel:
        print("  (Type 'q' at any prompt to cancel)\n")
    else:
        print()
    try:
        model     = get_str  ("  Bike model name              : ", allow_cancel=allow_cancel)
        pdate     = get_date ("  Purchase date (DD/MM/YYYY)   : ", allow_cancel=allow_cancel)
        start_odo = get_float("  Starting odometer (km)       : ", 0.0, allow_cancel=allow_cancel)
        capacity  = get_float("  Fuel tank capacity (L)       : ", 0.1, allow_cancel=allow_cancel)
        interval  = get_float("  Maintenance interval (km)    : ", 100.0, allow_cancel=allow_cancel)
    except CancelInput:
        print("\n  [!] Cancelled.\n")
        return vehicles, None
    bike = Bike(model, pdate, start_odo, capacity, interval, fuel_level=capacity)
    vehicles.append(bike)
    idx = len(vehicles) - 1
    save_data(vehicles, idx)
    print(f"\n  [OK] '{model}' added!\n")
    return vehicles, idx


# ── CORE FEATURES ─────────────────────────────────────────────────────

def log_ride(bike, vehicles, idx):
    print("\n  ── LOG A RIDE ──────────────────────")
    print("  (Type 'q' to cancel)")
    try:
        date_str = get_date ("  Ride date (DD/MM/YYYY, Enter=today): ", allow_cancel=True)
        km       = get_float("  Kilometres ridden (0 allowed)      : ", 0.0, allow_cancel=True)
    except CancelInput:
        print("\n  [!] Cancelled.\n")
        return

    existing = next((r for r in bike.ride_log if r["date"] == date_str), None)
    if existing is not None:
        print(f"  [!] Entry already exists for {date_str} ({existing['km']} km).")
        action = input("  [A]dd to it, [R]eplace it, or [C]ancel? ").strip().upper()
        if action == "A":
            existing["km"] = round(existing["km"] + km, 1)
            if not bike.last_service_date or date_str >= bike.last_service_date:
                bike.km_since_service = round(bike.km_since_service + km, 1)
            bike.recompute_fuel_level()
        elif action == "R":
            diff = round(km - existing["km"], 1)
            existing["km"] = round(km, 1)
            if not bike.last_service_date or date_str >= bike.last_service_date:
                bike.km_since_service = round(max(0.0, bike.km_since_service + diff), 1)
            bike.recompute_fuel_level()
        else:
            print("  [!] Cancelled.\n")
            return
    else:
        bike.log_ride(date_str, km)

    save_data(vehicles, idx)
    print(f"\n  [OK] Ride for {date_str} saved.")
    print(f"       Odometer now : {bike.current_odometer:.1f} km\n")


def log_refuel(bike, vehicles, idx):
    print("\n  ── LOG A REFUEL ────────────────────")
    print("  (Type 'q' to cancel)")
    print(f"  Estimated odometer : {bike.current_odometer:.1f} km")
    try:
        date_str = get_date ("  Refuel date (DD/MM/YYYY, Enter=today): ", allow_cancel=True)
        odometer = get_float("  Odometer at fill (km)                : ", 0.01, allow_cancel=True)
        litres   = get_float("  Litres added                         : ", 0.01, allow_cancel=True)
        cost     = get_float("  Total cost ($)                       : ", 0.01, allow_cancel=True)
    except CancelInput:
        print("\n  [!] Cancelled.\n")
        return

    if bike.fuel_log and odometer < bike.fuel_log[-1]["odometer"]:
        print(f"  [!] Odometer {odometer:.1f} is lower than latest fill ({bike.fuel_log[-1]['odometer']:.1f}).")
        if input("  Insert as a backdated fill? (y/n): ").strip().lower() != "y":
            print("  [!] Cancelled.\n")
            return

    bike.log_refuel(odometer, litres, cost, date_str)
    save_data(vehicles, idx)
    print(f"\n  [OK] Refuel at {odometer:.1f} km recorded.")
    print(f"       Fuel level now : {bike.fuel_level:.2f} L\n")


def view_dashboard(bike):
    eff  = bike.average_efficiency()
    cpkm = bike.cost_per_km()
    if bike.is_service_due():
        svc_str = f"OVERDUE by {bike.km_since_service - bike.maintenance_interval:.1f} km"
    else:
        svc_str = f"{bike.maintenance_interval - bike.km_since_service:.1f} km"

    rows = [
        ("Bike",             bike.model),
        ("Purchased",        bike.purchase_date or "--"),
        ("Start odometer",   f"{bike.starting_odometer:.1f} km"),
        ("Current odometer", f"{bike.current_odometer:.1f} km"),
        ("Total km ridden",  f"{bike.total_km:.1f} km"),
        ("Total litres",     f"{bike.total_litres:.2f} L"),
        ("Total spend",      f"${bike.total_cost:.2f}"),
        None,
        ("Avg efficiency",   f"{eff:.2f} km/L"),
        ("Cost per km",      f"${cpkm:.4f}/km"),
        None,
        ("KM since service", f"{bike.km_since_service:.1f} km"),
        ("Next service in",  svc_str),
        ("Fuel fills",       str(len(bike.fuel_log))),
        ("Days logged",      str(len(bike.ride_log))),
    ]
    max_val_w = max(len(r[1]) for r in rows if r is not None)
    W = max(54, max_val_w + 24)
    val_w = W - 22

    print(f"\n  +{'=' * W}+")
    print(f"  |{'RIDER DASHBOARD':^{W}}|")
    print(f"  +{'=' * W}+")
    for row in rows:
        if row is None:
            print(f"  +{'-' * W}+")
        else:
            label, val = row
            print(f"  |  {label:<18}: {val:<{val_w}}|")
    print(f"  +{'=' * W}+\n")


def view_fuel_history(bike):
    print("\n  ── FUEL HISTORY ──────────────────────────────────────────────────────")
    if not bike.fuel_log:
        print("  [!] No fuel entries logged.\n")
        return
    print(f"  {'#':<4} {'Date':<12} {'Odometer':>10} {'Litres':>8} {'Cost':>8} {'km/Tank':>9} {'km/L':>6}")
    print("  " + "-" * 65)
    for i, f in enumerate(bike.fuel_log, 1):
        kt = f.get("km_this_tank")
        next_lit = bike.fuel_log[i]["litres"] if i < len(bike.fuel_log) else 0.0
        kml = round(kt / next_lit, 2) if (kt is not None and kt > 0 and next_lit > 0) else None
        date_str = f.get("date") or "--"
        print(f"  {i:<4} {date_str:<12} {f['odometer']:>10.1f} {f['litres']:>8.2f} "
              f"${f['cost']:>7.2f} "
              f"{f'{kt:.1f}' if kt is not None else '--':>9} "
              f"{f'{kml:.2f}' if kml is not None else '--':>6}")
    print()


def view_ride_history(bike, limit=None):
    print("\n  ── RIDE HISTORY ────────────────────")
    if not bike.ride_log:
        print("  [!] No ride entries logged.\n")
        return
    total = len(bike.ride_log)
    if limit is None and total > 25:
        ans = input(f"  {total} rides logged. Show [L]ast 20, [A]ll, or [M]onth (YYYY-MM)? ").strip()
        upper = ans.upper()
        if upper == "A":
            entries = list(enumerate(bike.ride_log, 1))
        elif re.match(r"^\d{4}-\d{2}$", ans):
            entries = [(i, r) for i, r in enumerate(bike.ride_log, 1) if r["date"].startswith(ans)]
            if not entries:
                print(f"  [!] No rides found for {ans}.\n")
                return
        else:
            start_i = max(1, total - 19)
            entries = list(enumerate(bike.ride_log[start_i - 1:], start_i))
    elif limit is not None and total > limit:
        start_i = total - limit + 1
        entries = list(enumerate(bike.ride_log[start_i - 1:], start_i))
        print(f"  (Showing last {limit} of {total} entries)")
    else:
        entries = list(enumerate(bike.ride_log, 1))

    print(f"  {'#':<5} {'Date':<14} {'KM':>8}")
    print("  " + "-" * 29)
    for i, r in entries:
        print(f"  {i:<5} {r['date']:<14} {r['km']:>8.1f}")
    shown_km = round(sum(r["km"] for _, r in entries), 1)
    if len(entries) < total:
        print(f"\n  Shown: {shown_km:.1f} km ({len(entries)} days)  |  Total: {bike.total_km:.1f} km ({total} days)\n")
    else:
        print(f"\n  Total: {bike.total_km:.1f} km over {total} days\n")


def range_buffer(bike):
    print("\n  ── RANGE BUFFER ────────────────────")
    eff = bike.average_efficiency()
    if not eff:
        print("  [!] Log at least one full refuel cycle first.\n")
        return
    print(f"  Fuel level  : {bike.fuel_level:.2f} L")
    print(f"  Efficiency  : {eff:.2f} km/L")
    print(f"  [>>] Est. range : {bike.estimated_range():.1f} km remaining")
    if bike.fuel_level < bike.tank_capacity * 0.20:
        print("  [!] LOW FUEL WARNING -- below 20%!")
    print()


def maintenance_alert(bike, vehicles, idx):
    print("\n  ── MAINTENANCE ALERT ───────────────")
    print(f"  Interval   : {bike.maintenance_interval:.0f} km")
    print(f"  Since svc  : {bike.km_since_service:.1f} km")
    if bike.is_service_due():
        print(f"\n  [!!] OVERDUE by {bike.km_since_service - bike.maintenance_interval:.1f} km!")
    else:
        print(f"\n  [OK] Next service in {bike.maintenance_interval - bike.km_since_service:.1f} km.")
    if input("  Just completed a service? Reset counter? (y/n): ").strip().lower() == "y":
        bike.reset_service_counter()
        save_data(vehicles, idx)
        print("  [OK] Counter reset.\n")
    else:
        print()


def export_report(bike):
    eff  = bike.average_efficiency()
    now  = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    svc  = "OVERDUE" if bike.is_service_due() else "OK"
    due  = max(bike.maintenance_interval - bike.km_since_service, 0.0)
    slug = re.sub(r"[^a-z0-9]+", "_", bike.model.lower()).strip("_") or "bike"
    report_path = os.path.join(BASE_DIR, f"rider_report_{slug}.txt")
    lines = [
        "=" * 54, "        MOTOLOG - RIDER PERFORMANCE REPORT", "=" * 54,
        f"  Generated  : {now}", f"  Bike       : {bike.model}",
        f"  Purchased  : {bike.purchase_date}  | Start odo: {bike.starting_odometer:.1f} km",
        "-" * 54, "",
        "  LIFETIME STATISTICS", "  " + "-" * 40,
        f"  Total km ridden        : {bike.total_km:.1f} km",
        f"  Current odometer       : {bike.current_odometer:.1f} km",
        f"  Total fuel consumed    : {bike.total_litres:.2f} L",
        f"  Total spend            : ${bike.total_cost:.2f}",
        f"  Fuel fills             : {len(bike.fuel_log)}",
        f"  Ride days              : {len(bike.ride_log)}", "",
        "  EFFICIENCY & COSTS", "  " + "-" * 40,
        f"  Avg efficiency         : {eff:.2f} km/L",
        f"  Cost per km            : ${bike.cost_per_km():.4f}/km",
        f"  Current fuel level     : {bike.fuel_level:.2f} L",
        f"  Estimated range        : {bike.estimated_range():.1f} km", "",
        "  MAINTENANCE", "  " + "-" * 40,
        f"  Service interval       : {bike.maintenance_interval:.0f} km",
        f"  KMs since service      : {bike.km_since_service:.1f} km",
        f"  Next service in        : {due:.1f} km",
        f"  Status                 : {svc}", "",
        "=" * 54, "  Ride safe. Stay rubber-side down.", "=" * 54,
    ]
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\n  [OK] Report saved to '{report_path}'\n")


# ── EDIT / DELETE ─────────────────────────────────────────────────────

def _select_ride_index(bike, verb):
    view_ride_history(bike, limit=20)
    raw = input(f"  Entry # or Date (DD/MM/YYYY or YYYY-MM-DD) to {verb} (0=cancel): ").strip()
    if not raw or raw == "0":
        return None
    if raw.isdigit():
        n = int(raw)
        if 1 <= n <= len(bike.ride_log):
            return n - 1
        print("  [X] Invalid selection.\n")
        return None
    parsed = parse_date_str(raw)
    if parsed:
        for i, r in enumerate(bike.ride_log):
            if r["date"] == parsed:
                return i
        print(f"  [X] No ride found for {parsed}.\n")
        return None
    print("  [X] Invalid selection.\n")
    return None


def edit_bike_profile(bike, vehicles, idx):
    while True:
        print("\n  ── EDIT BIKE PROFILE ───────────────")
        print(f"  1. Model            : {bike.model}")
        print(f"  2. Purchase date    : {bike.purchase_date}")
        print(f"  3. Starting odo (km): {bike.starting_odometer:.1f}")
        print(f"  4. Tank capacity (L): {bike.tank_capacity:.2f}")
        print(f"  5. Service interval : {bike.maintenance_interval:.1f} km")
        print(f"  6. KM since service : {bike.km_since_service:.1f}")
        print(f"  7. Fuel level (L)   : {bike.fuel_level:.3f}")
        print("  0. Back")
        ch = input("  Field to edit [0-7]: ").strip()
        if ch == "0":
            break
        try:
            if ch == "1":
                bike.model = get_str("  New model name (q=cancel): ", allow_cancel=True)
            elif ch == "2":
                bike.purchase_date = get_date("  New purchase date (DD/MM/YYYY, q=cancel): ", allow_cancel=True)
            elif ch == "3":
                bike.starting_odometer = round(get_float("  New starting odometer (km, q=cancel): ", 0.0, allow_cancel=True), 1)
            elif ch == "4":
                bike.tank_capacity = round(get_float("  New tank capacity (L, q=cancel): ", 0.1, allow_cancel=True), 2)
                bike.fuel_level = round(min(bike.fuel_level, bike.tank_capacity), 3)
            elif ch == "5":
                bike.maintenance_interval = round(get_float("  New service interval (km, q=cancel): ", 100.0, allow_cancel=True), 1)
            elif ch == "6":
                bike.km_since_service = round(get_float("  KM since last service (q=cancel): ", 0.0, allow_cancel=True), 1)
            elif ch == "7":
                bike.fuel_level = round(
                    get_float(f"  Current fuel level (0-{bike.tank_capacity} L, q=cancel): ",
                              0.0, bike.tank_capacity, allow_cancel=True), 3
                )
            else:
                print("  [X] Invalid choice.")
                continue
        except CancelInput:
            print("  [!] Cancelled.")
            continue
        save_data(vehicles, idx)
        print("  [OK] Profile updated.")


def edit_ride_entry(bike, vehicles, idx):
    if not bike.ride_log:
        print("  [!] No rides to edit.\n")
        return
    pos = _select_ride_index(bike, "edit")
    if pos is None:
        return
    entry = bike.ride_log[pos]
    print(f"  Editing entry {pos + 1}: {entry['date']}  {entry['km']} km")
    nd = input(f"  New date (Enter to keep '{entry['date']}'): ").strip()
    if nd:
        parsed = parse_date_str(nd)
        if parsed:
            entry["date"] = parsed
        else:
            print("  [X] Invalid date format - date unchanged.")
    nk = input(f"  New km   (Enter to keep '{entry['km']}'): ").strip()
    if nk:
        try:
            new_km = float(nk)
            if not math.isfinite(new_km) or new_km < 0.0:
                raise ValueError
            new_km = round(new_km, 1)
            diff = round(new_km - entry["km"], 1)
            entry["km"] = new_km
            if not bike.last_service_date or entry["date"] >= bike.last_service_date:
                bike.km_since_service = round(max(0.0, bike.km_since_service + diff), 1)
        except ValueError:
            print("  [X] Invalid km (must be >= 0) - kept original.")
    bike.sort_ride_log()
    bike.recompute_fuel_level()
    save_data(vehicles, idx)
    print("  [OK] Ride entry updated.\n")


def edit_fuel_entry(bike, vehicles, idx):
    if not bike.fuel_log:
        print("  [!] No fuel entries to edit.\n")
        return
    view_fuel_history(bike)
    try:
        n = int(input("  Entry # to edit (0=cancel): "))
        if n == 0:
            return
        if not (1 <= n <= len(bike.fuel_log)):
            raise IndexError
        entry = bike.fuel_log[n - 1]
    except (ValueError, IndexError):
        print("  [X] Invalid selection.\n")
        return
    current_date = entry.get("date") or "--"
    print(f"  Editing entry {n}: date={current_date}  odo={entry['odometer']}  {entry['litres']}L  ${entry['cost']}")
    raw_date = input(f"  New date (DD/MM/YYYY, Enter to keep '{current_date}'): ").strip()
    if raw_date:
        parsed = parse_date_str(raw_date)
        if parsed:
            entry["date"] = parsed
        else:
            print("  [X] Invalid date format - date unchanged.")
    for field, label, digits in [
        ("odometer", "New odometer (km)", 1),
        ("litres",   "New litres",        2),
        ("cost",     "New cost ($)",      2),
    ]:
        raw = input(f"  {label} (Enter to keep '{entry[field]}'): ").strip()
        if raw:
            try:
                val = float(raw)
                if not math.isfinite(val) or val <= 0.0:
                    raise ValueError
                entry[field] = round(val, digits)
            except ValueError:
                print(f"  [X] Invalid (must be > 0) - '{field}' unchanged.")
    recompute_km_this_tank(bike)
    bike.recompute_fuel_level()
    save_data(vehicles, idx)
    print("  [OK] Fuel entry updated.\n")


def delete_ride_entry(bike, vehicles, idx):
    if not bike.ride_log:
        print("  [!] No rides to delete.\n")
        return
    pos = _select_ride_index(bike, "delete")
    if pos is None:
        return
    entry = bike.ride_log[pos]
    if input(f"  Delete {entry['date']} ({entry['km']} km)? (y/n): ").strip().lower() == "y":
        if not bike.last_service_date or entry["date"] >= bike.last_service_date:
            bike.km_since_service = round(max(0.0, bike.km_since_service - entry["km"]), 1)
        bike.ride_log.pop(pos)
        bike.recompute_fuel_level()
        save_data(vehicles, idx)
        print("  [OK] Ride entry deleted.\n")


def delete_fuel_entry(bike, vehicles, idx):
    if not bike.fuel_log:
        print("  [!] No fuel entries to delete.\n")
        return
    view_fuel_history(bike)
    try:
        n = int(input("  Entry # to delete (0=cancel): "))
        if n == 0:
            return
        if not (1 <= n <= len(bike.fuel_log)):
            raise IndexError
        entry = bike.fuel_log[n - 1]
    except (ValueError, IndexError):
        print("  [X] Invalid selection.\n")
        return
    if input(f"  Delete fill at {entry['odometer']} km ({entry['litres']}L  ${entry['cost']})? (y/n): ").strip().lower() == "y":
        bike.fuel_log.pop(n - 1)
        recompute_km_this_tank(bike)
        bike.recompute_fuel_level()
        save_data(vehicles, idx)
        print("  [OK] Fuel entry deleted.\n")


def edit_delete_menu(bike, vehicles, idx):
    while True:
        print("\n  ++ EDIT / DELETE ++++++++++++++++++++")
        print("  |  1.  Edit Bike Profile           |")
        print("  |  2.  Edit Ride Entry             |")
        print("  |  3.  Edit Fuel Entry             |")
        print("  |  4.  Delete Ride Entry           |")
        print("  |  5.  Delete Fuel Entry           |")
        print("  |  0.  Back                        |")
        print("  +++++++++++++++++++++++++++++++++++++")
        ch = input("  Select [0-5]: ").strip()
        if   ch == "0": break
        elif ch == "1": edit_bike_profile(bike, vehicles, idx)
        elif ch == "2": edit_ride_entry(bike, vehicles, idx)
        elif ch == "3": edit_fuel_entry(bike, vehicles, idx)
        elif ch == "4": delete_ride_entry(bike, vehicles, idx)
        elif ch == "5": delete_fuel_entry(bike, vehicles, idx)
        else: print("  [X] Invalid option.")


# ── VEHICLE MANAGER ───────────────────────────────────────────────────

def vehicle_manager(vehicles, current_idx):
    while True:
        print("\n  ++ VEHICLE MANAGER +++++++++++++++++++")
        for i, v in enumerate(vehicles):
            tag = "  << ACTIVE" if i == current_idx else ""
            print(f"  {i+1}. {v.model}{tag}")
        print("  +++++++++++++++++++++++++++++++++++++")
        print("  S. Switch active vehicle")
        print("  A. Add new vehicle")
        print("  D. Delete a vehicle")
        print("  0. Back")
        ch = input("  Select: ").strip().upper()
        if ch == "0":
            break
        elif ch == "S":
            try:
                n = int(input(f"  Switch to # (1-{len(vehicles)}): "))
                if 1 <= n <= len(vehicles):
                    current_idx = n - 1
                    save_data(vehicles, current_idx)
                    print(f"  [OK] Switched to '{vehicles[current_idx].model}'.\n")
                else:
                    print("  [X] Out of range.")
            except ValueError:
                print("  [X] Invalid input.")
        elif ch == "A":
            vehicles, new_idx = initial_setup(vehicles, allow_cancel=True)
            if new_idx is not None:
                current_idx = new_idx
        elif ch == "D":
            if len(vehicles) == 1:
                print("  [X] Cannot delete the only vehicle.\n")
                continue
            try:
                n = int(input(f"  Delete vehicle # (1-{len(vehicles)}): "))
                if 1 <= n <= len(vehicles):
                    del_idx = n - 1
                    name = vehicles[del_idx].model
                    if input(f"  Delete '{name}'? Cannot be undone. (y/n): ").strip().lower() == "y":
                        vehicles.pop(del_idx)
                        if del_idx < current_idx:
                            current_idx -= 1
                        elif current_idx >= len(vehicles):
                            current_idx = len(vehicles) - 1
                        save_data(vehicles, current_idx)
                        print(f"  [OK] '{name}' deleted.\n")
                else:
                    print("  [X] Out of range.")
            except ValueError:
                print("  [X] Invalid input.")
        else:
            print("  [X] Invalid option.")
    return vehicles, current_idx


# ── MAIN MENU + ENTRY POINT ───────────────────────────────────────────

def show_menu(bike):
    fuel_pct = (bike.fuel_level / bike.tank_capacity * 100) if bike.tank_capacity else 0
    svc_warn = "  [!!] SERVICE DUE" if bike.is_service_due() else ""
    print(f"\n  [{bike.model}]  Odo: {bike.current_odometer:.1f} km  |  "
          f"Fuel: {bike.fuel_level:.1f}L ({fuel_pct:.0f}%){svc_warn}")
    print("  +--------------------------------------+")
    print("  |              MAIN MENU               |")
    print("  +--------------------------------------+")
    print("  |  1.  Log a Ride                      |")
    print("  |  2.  Log a Refuel                    |")
    print("  |  3.  View Dashboard                  |")
    print("  |  4.  Fuel History                    |")
    print("  |  5.  Ride History                    |")
    print("  |  6.  Range Buffer                    |")
    print("  |  7.  Maintenance Alert               |")
    print("  |  8.  Edit / Delete                   |")
    print("  |  9.  Export Report                   |")
    print("  |  V.  Vehicle Manager                 |")
    print("  |  0.  Exit                            |")
    print("  +--------------------------------------+")


def main():
    print_header()
    try:
        vehicles, current_idx, ok = load_data()
        if not ok:
            return
        if not vehicles:
            vehicles, current_idx = initial_setup([])
        else:
            print(f"  Welcome back! Active: '{vehicles[current_idx].model}'\n")

        while True:
            bike = vehicles[current_idx]
            show_menu(bike)
            ch = input("  Select [0-9/V]: ").strip().upper()
            if   ch == "0": print("\n  Safe riding! MotoLog signing off.\n"); break
            elif ch == "1": log_ride(bike, vehicles, current_idx)
            elif ch == "2": log_refuel(bike, vehicles, current_idx)
            elif ch == "3": view_dashboard(bike)
            elif ch == "4": view_fuel_history(bike)
            elif ch == "5": view_ride_history(bike)
            elif ch == "6": range_buffer(bike)
            elif ch == "7": maintenance_alert(bike, vehicles, current_idx)
            elif ch == "8": edit_delete_menu(bike, vehicles, current_idx)
            elif ch == "9": export_report(bike)
            elif ch == "V":
                vehicles, current_idx = vehicle_manager(vehicles, current_idx)
            else:
                print("  [X] Invalid option. Enter 0-9 or V.\n")
    except (KeyboardInterrupt, EOFError):
        print("\n\n  Safe riding! MotoLog signing off.\n")


if __name__ == "__main__":
    main()
