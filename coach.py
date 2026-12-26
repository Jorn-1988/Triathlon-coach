#!/usr/bin/env python3
"""Persoonlijke triatlon-coach.

Leest je fitheid (CTL/ATL/vorm) uit Intervals.icu, bouwt een periodiseerd
weekplan voor zwemmen, fietsen en lopen richting je wedstrijden, en schrijft de
workouts terug naar Intervals.icu. Intervals.icu stuurt geplande workouts
automatisch door naar Garmin Connect en dus naar je Edge 550 / Forerunner 255.

Gebruik:
    python coach.py                # dry-run: toont enkel het plan
    python coach.py --push         # stuurt het plan naar Intervals.icu
    python coach.py --status       # toont fitheid en instellingen
    python coach.py --weeks 4      # horizon van 4 weken
"""
import argparse
import json
import datetime as dt
import os
import sys
import tomllib

import requests
from zoneinfo import ZoneInfo

API = "https://intervals.icu/api/v1"
PREFIX = "coach-"
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
SPORT_TYPE = {"swim": "Swim", "bike": "Ride", "run": "Run"}
PHASE_BASE = {"base": 0.85, "build": 1.0, "peak": 1.1, "taper": 0.6, "offseason": 0.5}
CYCLE = [0.9, 1.0, 1.1, 0.7]  # 3 weken opbouw, 1 herstelweek


# --------------------------------------------------------------------------
# Intervals.icu client
# --------------------------------------------------------------------------
class Intervals:
    def __init__(self, key, athlete="0"):
        self.s = requests.Session()
        self.s.auth = ("API_KEY", key)
        self.a = athlete

    def _url(self, path):
        return f"{API}/athlete/{self.a}{path}"

    def get(self, path, **params):
        r = self.s.get(self._url(path), params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def athlete(self):
        return self.get("")

    def wellness(self, oldest, newest):
        return self.get("/wellness", oldest=oldest, newest=newest)

    def events(self, oldest, newest):
        return self.get("/events", oldest=oldest, newest=newest, category="WORKOUT")

    def delete_event(self, event_id):
        r = self.s.delete(self._url(f"/events/{event_id}"), timeout=30)
        r.raise_for_status()

    def upsert(self, events):
        r = self.s.post(
            self._url("/events/bulk"), params={"upsert": "true"}, json=events, timeout=60
        )
        r.raise_for_status()
        return r.json()


# --------------------------------------------------------------------------
# Workout-bouwstenen (Intervals.icu workout-syntax)
# --------------------------------------------------------------------------
def m(minutes, spec):
    minutes = max(1, int(round(minutes)))
    return (f"{minutes}m", spec, minutes * 60)


def d(metres, spec, css):
    metres = max(25, int(round(metres / 25.0)) * 25)
    pct = float(spec.split("%")[0].split("-")[0])
    secs = metres / 100.0 * css * 100.0 / pct
    return (f"{metres}mtr", spec, secs)


def section(title, steps, reps=1):
    return (title, reps, steps)


def render(sections):
    lines, total = [], 0
    for title, reps, steps in sections:
        lines.append(f"{title} {reps}x" if reps > 1 else title)
        for label, spec, secs in steps:
            lines.append(f"- {label} {spec}")
            total += secs * reps
        lines.append("")
    return "\n".join(lines).strip(), int(total)


def bike(kind, phase, minutes):
    warm = section("Warmup", [m(10, "50-65%")])
    cool = section("Cooldown", [m(8, "50%")])
    if kind == "key":
        if phase == "taper":
            reps, work, rec, spec, name = 3, 4, 4, "100-105%", "Openers"
        else:
            reps, work, rec, spec, name = {
                "base": (3, 12, 5, "88-92%", "Sweet spot"),
                "offseason": (3, 12, 5, "88-92%", "Sweet spot"),
                "build": (4, 10, 5, "95-100%", "Drempel"),
                "peak": (3, 15, 5, "78-82%", "Racetempo"),
            }[phase]
            reps = max(2, min(6, int((minutes - 18) // (work + rec)) or 2))
        main = section(f"{name}", [m(work, spec), m(rec, "55%")], reps)
        return f"Fiets {name.lower()}", [warm, main, cool]
    # lange rit
    blocks = {"build": 2, "peak": 3}.get(phase, 0)
    block_total = blocks * 30
    steady = max(20, minutes - 18 - block_total)
    secs = [warm, section("Duurtempo", [m(steady, "60-72%")])]
    if blocks:
        secs.append(
            section("Racetempo-blokken", [m(20, "76-82%"), m(10, "60%")], blocks)
        )
    secs.append(cool)
    return "Fiets lange rit", secs


def run(kind, phase, minutes):
    if kind == "quality":
        reps, work, rec, spec, name = {
            "base": (3, 8, 3, "92-97% LTHR", "Tempo"),
            "offseason": (3, 8, 3, "92-97% LTHR", "Tempo"),
            "build": (4, 6, 2, "98-102% LTHR", "Drempel"),
            "peak": (3, 10, 3, "95-100% LTHR", "Racetempo"),
            "taper": (4, 3, 2, "98-102% LTHR", "Scherpte"),
        }[phase]
        reps = max(2, min(8, int((minutes - 25) // (work + rec)) or 2))
        return f"Loop {name.lower()}", [
            section("Warmup", [m(15, "Z2 HR")]),
            section(name, [m(work, spec), m(rec, "Z1 HR")], reps),
            section("Cooldown", [m(10, "Z1 HR")]),
        ]
    # lange duurloop
    secs = [section("Duurloop", [m(minutes - (10 if minutes >= 70 and phase in ("build", "peak") else 0), "Z2 HR")])]
    if minutes >= 70 and phase in ("build", "peak"):
        secs.append(section("Sterk einde", [m(10, "85-92% LTHR")]))
    return "Loop lange duurloop", secs


def swim(kind, minutes, css):
    f = minutes / 45.0
    warm = section("Warmup", [d(300 if kind != "threshold" else 400, "70% Pace", css)])
    cool = section("Cooldown", [d(200, "65% Pace", css)])
    if kind == "technique":
        main = [
            section("Drills", [d(50, "65% Pace", css)], max(4, round(6 * f))),
            section("Techniek-set", [d(100, "85% Pace", css)], max(3, round(4 * f))),
        ]
        return "Zwem techniek", [warm] + main + [cool]
    if kind == "threshold":
        main = [
            section(
                "Drempelset",
                [d(200, "100% Pace", css), d(50, "65% Pace", css)],
                max(4, round(6 * f)),
            )
        ]
        return "Zwem drempel", [warm] + main + [cool]
    main = [section("Duurset", [d(400, "92% Pace", css)], max(2, round(3 * f)))]
    return "Zwem duur", [warm] + main + [cool]


# --------------------------------------------------------------------------
# Periodisering
# --------------------------------------------------------------------------
def monday_of(day):
    return day - dt.timedelta(days=day.weekday())


def phase_for(weeks_to_a):
    if weeks_to_a is None:
        return "base"
    if weeks_to_a < 0:
        return "offseason"
    if weeks_to_a >= 16:
        return "base"
    if weeks_to_a >= 6:
        return "build"
    if weeks_to_a >= 2:
        return "peak"
    return "taper"


def week_context(monday, cfg, anchor, form_scale):
    races = [
        (r["name"], dt.date.fromisoformat(r["date"]), r.get("priority", "C").upper())
        for r in cfg.get("races", [])
    ]
    a_races = sorted(r for r in races if r[2] == "A" and r[1] >= monday)
    weeks_to_a = None
    if a_races:
        weeks_to_a = (monday_of(a_races[0][1]) - monday).days // 7
    elif any(r[2] == "A" for r in races):
        weeks_to_a = -1
    phase = phase_for(weeks_to_a)

    idx = (monday - anchor).days // 7
    scale = PHASE_BASE[phase]
    notes = []
    if phase == "taper":
        scale = 0.4 if weeks_to_a == 0 else 0.6
        notes.append("taper")
    else:
        scale *= CYCLE[idx % 4] * min(1.2, 1 + 0.01 * max(idx, 0))
        if idx % 4 == 3:
            notes.append("herstelweek")

    skip_days = set()
    for name, day, prio in races:
        if monday <= day < monday + dt.timedelta(days=7):
            if prio != "A":
                scale *= 0.6 if prio == "B" else 0.8
                notes.append(f"wedstrijdweek: {name}")
            skip_days |= {day, day - dt.timedelta(days=1)}
        prev_week = monday - dt.timedelta(days=7)
        if prio in ("A", "B") and prev_week <= day < monday:
            scale *= 0.6
            notes.append(f"herstel na {name}")
    scale *= form_scale
    if form_scale < 1:
        notes.append("verlaagd wegens vermoeidheid")
    return phase, scale, skip_days, notes


OVR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides.json")


def load_overrides(today):
    try:
        with open(OVR) as fh:
            o = json.load(fh)
    except (OSError, ValueError):
        o = {}
    mon = monday_of(today).isoformat()
    return {
        "unavailable": sorted(d for d in o.get("unavailable", []) if d >= today.isoformat()),
        "max_hours": {w: h for w, h in o.get("max_hours", {}).items() if w >= mon},
    }


def update_overrides(today, write):
    """Verwerkt de invoer van de handmatige workflow-run en bewaart die in overrides.json."""
    o = load_overrides(today)
    try:
        if os.environ.get("RESET_OVERRIDES") == "true":
            o = {"unavailable": [], "max_hours": {}}
        for d in os.environ.get("UNAVAILABLE", "").replace(" ", "").split(","):
            if d:
                o["unavailable"].append(dt.date.fromisoformat(d).isoformat())
        o["unavailable"] = sorted(set(o["unavailable"]))
        mh = os.environ.get("MAX_HOURS", "").strip().replace(",", ".")
        if mh:
            wk = monday_of(today) + dt.timedelta(weeks=1 if os.environ.get("WEEK") == "volgende week" else 0)
            o["max_hours"][wk.isoformat()] = float(mh)
    except ValueError as exc:
        sys.exit(f"Ongeldige invoer ({exc}). Gebruik datums als JJJJ-MM-DD, bv. 2026-12-29.")
    if write:
        with open(OVR, "w") as fh:
            json.dump(o, fh)
    return o


def plan_week(monday, cfg, anchor, today, form_scale, ovr=None):
    ovr = ovr or {"unavailable": [], "max_hours": {}}
    phase, scale, skip_days, notes = week_context(monday, cfg, anchor, form_scale)
    css = cfg["athlete"].get("swim_css_sec_per_100", 110)
    week = [monday + dt.timedelta(days=i) for i in range(7)]
    off = {dt.date.fromisoformat(d) for d in ovr["unavailable"]}
    occupied = {monday + dt.timedelta(days=DAYS[x["day"]]) for x in cfg["sessions"]}
    plan, used = [], set()
    for s in cfg["sessions"]:
        day = monday + dt.timedelta(days=DAYS[s["day"]])
        if day < today or day in skip_days:
            continue
        if day in off:
            free = [
                a for a in (day + dt.timedelta(days=o) for o in (1, -1, 2, -2))
                if a in week and a >= today and a not in off and a not in skip_days
                and a not in occupied and a not in used
            ]
            if not free:
                notes.append(f"{s['sport']} {s['kind']} geschrapt ({day:%d/%m} niet beschikbaar)")
                continue
            notes.append(f"{s['sport']} {s['kind']} verplaatst van {day:%d/%m} naar {free[0]:%d/%m}")
            day = free[0]
            used.add(day)
        plan.append((day, s))
    cap = ovr["max_hours"].get(monday.isoformat())
    total = sum(max(20, int(round(s["minutes"] * scale / 5.0)) * 5) for _, s in plan)
    if cap and total > cap * 60:
        scale *= cap * 60 / total
        notes.append(f"begrensd tot {cap:g} u")
    events = []
    for day, s in plan:
        minutes = max(20, int(round(s["minutes"] * scale / 5.0)) * 5)
        sport, kind = s["sport"], s["kind"]
        if sport == "bike":
            name, secs = bike(kind, phase, minutes)
        elif sport == "run":
            name, secs = run(kind, phase, minutes)
        else:
            name, secs = swim(kind, minutes, css)
        text, total_s = render(secs)
        events.append(
            {
                "category": "WORKOUT",
                "start_date_local": f"{day.isoformat()}T00:00:00",
                "type": SPORT_TYPE[sport],
                "name": f"{name} ({phase})",
                "description": text,
                "moving_time": total_s,
                "external_id": f"{PREFIX}{day.isoformat()}-{sport}-{kind}",
                "_why": f"{phase}-fase, volume x{scale:.2f}" + ("; " + "; ".join(notes) if notes else ""),
            }
        )
    return phase, scale, notes, events


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def form_scale_from(wellness):
    rows = [w for w in wellness if w.get("ctl") is not None and w.get("atl") is not None]
    if not rows:
        return 1.0, None
    last = rows[-1]
    form = last["ctl"] - last["atl"]
    if last["ctl"] < 20:  # te weinig historiek: vorm is dan niet betrouwbaar
        return 1.0, form
    if form < -30:
        return 0.75, form
    if form < -20:
        return 0.9, form
    return 1.0, form


def readiness(wl, today):
    """Beoordeelt vandaag op basis van slaap, HRV en rusthartslag."""
    rows = {w.get("id"): w for w in wl}
    t = rows.get(today.isoformat())
    if not t or not (t.get("sleepSecs") or t.get("sleepScore")):
        return "go", ["nog geen slaapdata van vandaag"]
    prev = [w for w in wl if w.get("id") != today.isoformat()][-7:]
    pts, why = 0, []
    hrs = (t.get("sleepSecs") or 0) / 3600
    if t.get("sleepSecs") and hrs < 5:
        pts += 2; why.append(f"slechts {hrs:.1f}u geslapen")
    elif t.get("sleepSecs") and hrs < 6.5:
        pts += 1; why.append(f"{hrs:.1f}u geslapen")
    if t.get("sleepScore") and t["sleepScore"] < 60:
        pts += 1; why.append(f"slaapscore {t['sleepScore']}")
    hv = [w["hrv"] for w in prev if w.get("hrv")]
    if t.get("hrv") and len(hv) >= 3 and t["hrv"] < 0.85 * sum(hv) / len(hv):
        pts += 1; why.append(f"HRV {t['hrv']:.0f} onder je gemiddelde")
    rh = [w["restingHR"] for w in prev if w.get("restingHR")]
    if t.get("restingHR") and len(rh) >= 3 and t["restingHR"] > sum(rh) / len(rh) + 5:
        pts += 1; why.append(f"rusthartslag {t['restingHR']}")
    return ("rest" if pts >= 4 else "easy" if pts >= 2 else "go"), why or ["goed hersteld"]


def adapt_today(events, ready, today, css):
    level, reasons = ready
    if level == "go":
        return events
    out = []
    for e in events:
        if not e["start_date_local"].startswith(today.isoformat()):
            out.append(e)
            continue
        if level == "rest":
            print(f"  >> {e['name']} geschrapt (rustdag)")
            continue
        mins = max(20, int(round(e["moving_time"] / 60 * 0.7 / 5)) * 5)
        if e["type"] == "Ride":
            txt, secs = f"Warmup\n- 10m 50-60%\n\nEndurance\n- {mins - 10}m 60-68%", mins * 60
        elif e["type"] == "Run":
            txt, secs = f"Easy\n- {mins}m Z2 HR", mins * 60
        else:
            txt, secs = "Easy\n- 600mtr 65% Pace", int(600 / 100 * css * 100 / 65)
        print(f"  >> {e['name']} vervangen door rustige versie")
        out.append({**e, "name": f"Rustig: {e['name']}", "description": txt, "moving_time": secs,
                    "_why": "Rustiger gemaakt: " + "; ".join(reasons)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "config.toml"))
    ap.add_argument("--push", action="store_true", help="schrijf het plan naar Intervals.icu")
    ap.add_argument("--status", action="store_true", help="toon fitheid en instellingen")
    ap.add_argument("--weeks", type=int, help="horizon in weken (overschrijft config)")
    ap.add_argument("--local-hours", help="draai enkel als het in Brussel een van deze uren is, bv. 6,7")
    ap.add_argument("--dashboard", help="schrijf het dashboard naar dit pad, bv. docs/index.html")
    args = ap.parse_args()
    now = dt.datetime.now(ZoneInfo("Europe/Brussels"))
    if args.local_hours and now.hour not in {int(h) for h in args.local_hours.split(",")}:
        print(f"Het is {now:%H:%M} in Brussel: overgeslagen.")
        return

    with open(args.config, "rb") as fh:
        cfg = tomllib.load(fh)

    today = now.date()
    ready = ("go", [])
    env_set = any(os.environ.get(k) for k in ("UNAVAILABLE", "MAX_HOURS", "RESET_OVERRIDES"))
    ovr = update_overrides(today, args.push) if env_set else load_overrides(today)
    if ovr["unavailable"] or ovr["max_hours"]:
        print(f"Aanpassingen: niet beschikbaar {ovr['unavailable']}, max uren {ovr['max_hours']}\n")
    horizon = args.weeks or cfg["plan"].get("horizon_weeks", 2)
    anchor = monday_of(dt.date.fromisoformat(cfg["plan"]["start"]))

    key = os.environ.get("INTERVALS_API_KEY")
    client = Intervals(key, os.environ.get("INTERVALS_ATHLETE_ID", "0")) if key else None
    form_scale, form = 1.0, None

    if client:
        try:
            wl = client.wellness(
                (today - dt.timedelta(days=14)).isoformat(), today.isoformat()
            )
            form_scale, form = form_scale_from(wl)
            ready = readiness(wl, today)
            if args.status:
                for st in client.athlete().get("sportSettings", []):
                    print(
                        f"{','.join(st.get('types', []))}: ftp={st.get('ftp')} "
                        f"lthr={st.get('lthr')} threshold_pace={st.get('threshold_pace')}"
                    )
        except requests.RequestException as exc:
            print(f"Waarschuwing: Intervals.icu niet bereikbaar ({exc}). Ga verder zonder data.")
    else:
        print("Geen INTERVALS_API_KEY gevonden: offline dry-run zonder fitheidsdata.\n")
        if args.push or args.status:
            sys.exit("--push en --status hebben INTERVALS_API_KEY nodig.")

    if form is not None:
        print(f"Huidige vorm (CTL-ATL): {form:+.1f}")
    print(f"Herstel vandaag: {ready[0]} ({'; '.join(ready[1])})\n")
    if args.status:
        return

    all_events = []
    first_monday = monday_of(today)
    for w in range(horizon):
        monday = first_monday + dt.timedelta(weeks=w)
        phase, scale, notes, events = plan_week(
            monday, cfg, anchor, today, form_scale if w == 0 else 1.0, ovr
        )
        if w == 0:
            events = adapt_today(events, ready, today, cfg["athlete"].get("swim_css_sec_per_100", 110))
        extra = f" [{', '.join(notes)}]" if notes else ""
        print(f"Week van {monday}: fase={phase}, volume x{scale:.2f}{extra}")
        for e in events:
            print(
                f"  {e['start_date_local'][:10]}  {e['type']:<5} "
                f"{e['moving_time'] // 60:>4} min  {e['name']}"
            )
            print(f"        waarom: {e['_why']}")
        all_events += events
        print()

    why = {e["external_id"]: e.pop("_why", "") for e in all_events}
    if args.dashboard and client:
        import dashboard
        dashboard.build(client, cfg, today, ready, args.dashboard, why)
        print(f"Dashboard geschreven naar {args.dashboard}")

    if not args.push:
        print("Dry-run. Voeg --push toe om dit naar Intervals.icu (en Garmin) te sturen.")
        return

    window_end = (first_monday + dt.timedelta(weeks=horizon)).isoformat()
    existing = client.events(today.isoformat(), window_end)
    removed = 0
    paired = {ev.get("external_id") for ev in existing if ev.get("paired_activity_id")}
    all_events = [e for e in all_events if e["external_id"] not in paired]
    for ev in existing:
        if str(ev.get("external_id", "")).startswith(PREFIX) and ev.get("external_id") not in paired:
            client.delete_event(ev["id"])
            removed += 1
    client.upsert(all_events)
    print(f"{removed} oude coach-workouts verwijderd, {len(all_events)} nieuwe verstuurd.")


if __name__ == "__main__":
    main()
