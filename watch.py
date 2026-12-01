#!/usr/bin/env python3
"""Sleduje termíny "Hokejka a puk" vo Veolia Aréne Draždiak (petrzalkasportuje.sk).

Upozorní, keď:
  * pribudne nový termín Hokejky a puku (v najbližších DAYS_AHEAD dňoch),
  * vypredaný termín sa uvoľní (niekto zrušil rezerváciu).

Notifikácie: ntfy.sh (NTFY_TOPIC) a/alebo Telegram (TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID).
Stav sa ukladá do state.json, aby sa rovnaká vec nehlásila dvakrát.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://petrzalkasportuje.sk"
AJAX = BASE + "/wp-admin/admin-ajax.php"
EVENT_URL = BASE + "/events/arena-drazdiak-korculovanie/"
EVENT_ID = os.environ.get("EVENT_ID", "10024")
NAME_FILTER = os.environ.get("NAME_FILTER", "hokejka")  # case-insensitive
DAYS_AHEAD = int(os.environ.get("DAYS_AHEAD", "14"))  # koľko dní dopredu sledovať
STATE_FILE = Path(os.environ.get("STATE_FILE", Path(__file__).with_name("state.json")))
UA = "Mozilla/5.0 (compatible; hokejka-watch/1.0; personal availability notifier)"


def post(data: dict, retries: int = 3) -> str:
    body = urllib.parse.urlencode(data).encode()
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(AJAX, data=body, headers={
                "User-Agent": UA,
                "X-Requested-With": "XMLHttpRequest",
                "Referer": EVENT_URL,
            })
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Request failed: {data.get('action')}: {last}")


def text(fragment: str) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", fragment))
    return re.sub(r"\s+", " ", t).strip()


def open_days(year: int, month: int) -> list[int]:
    h = post({"action": "get_event_repeating_calendar_html",
              "event_id": EVENT_ID, "month": month, "year": year})
    if "js-calendar-table" not in h:
        raise RuntimeError(f"Unexpected calendar response for {month}/{year}")
    days = []
    for td in re.findall(r"<td[^>]*js-event-choose-day[^>]*>", h):
        m = re.search(r'data-day="(\d+)"', td)
        if m:
            days.append(m.group(1))
    return sorted({int(d) for d in days})


class LayoutChanged(RuntimeError):
    """Web vrátil niečo, čomu program nerozumie – treba skontrolovať parsovanie."""


def day_terms(year: int, month: int, day: int) -> list[dict]:
    h = post({"action": "get_event_calendar_available_terms",
              "event_id": EVENT_ID, "month": month, "year": year, "day": day})
    where = f"{day}.{month}.{year}"
    if "possible-times-wrapper" not in h:
        raise LayoutChanged(f"Odpoveď pre {where} neobsahuje zoznam termínov")
    blocks = re.split(r'<div class="ticket-combined-term', h)[1:]
    terms = []
    for b in blocks:
        # názov termínu je v <label>, čas v .no-wrap
        label = re.search(r"<label.*?</label>", b, re.S)
        tm = re.search(r'class="no-wrap"[^>]*>(.*?)</div>', b, re.S)
        if not label or not tm:
            raise LayoutChanged(f"Termín {where}: chýba názov alebo čas")
        # štítky stavu (napr. červené "Vypredané") nie sú súčasťou názvu
        label_html = re.sub(r'<span[^>]*class="[^"]*\blabel\b[^"]*"[^>]*>.*?</span>', " ",
                            label.group(0), flags=re.S)
        name = text(label_html).replace("Vypredané", "").strip(" .")
        time_s = re.sub(r"\s*-\s*", "–", text(tm.group(1)))
        if not name or not re.fullmatch(r"\d{1,2}:\d{2}–\d{1,2}:\d{2}", time_s):
            raise LayoutChanged(f"Termín {where}: nečitateľný názov/čas ({name!r}, {time_s!r})")
        # Voľný termín sa dá vybrať (má radio button s term-id); vypredaný nie.
        # Nezávisí to od textu štítku ("Vypredané"), takže zmena formulácie nevadí.
        radio = re.search(r'<input[^>]*js-event-repeating-term[^>]*>', b) or \
            re.search(r'<input[^>]*data-term-id[^>]*>', b)
        tid = re.search(r'data-term-id="(\d+)"', radio.group(0)) if radio else None
        terms.append({
            "date": f"{year:04d}-{month:02d}-{day:02d}",
            "time": time_s,
            "name": name,
            "sold_out": radio is None,
            "term_id": tid.group(1) if tid else None,
        })
    return terms


def scan() -> dict:
    today = dt.date.today()
    end = today + dt.timedelta(days=DAYS_AHEAD)
    y, m = today.year, today.month
    found = {}
    days_checked = blocks_total = 0
    while (y, m) <= (end.year, end.month):
        for d in open_days(y, m):
            if not today <= dt.date(y, m, d) <= end:
                continue
            terms = day_terms(y, m, d)
            days_checked += 1
            blocks_total += len(terms)
            for t in terms:
                if NAME_FILTER.lower() in t["name"].lower():
                    key = f'{t["date"]} {t["time"]} {t["name"]}'
                    found[key] = t
            time.sleep(0.5)  # šetrne k serveru
        m += 1
        if m > 12:
            y, m = y + 1, 1
    if days_checked and not blocks_total:
        raise LayoutChanged(f"{days_checked} otvorených dní, ale nenašiel sa ani jeden termín")
    return found


def link(t: dict) -> str:
    y, m, d = t["date"].split("-")
    return f"{EVENT_URL}?den={int(d)}&mesiac={int(m)}&rok={int(y)}"


def human(t: dict) -> str:
    d = dt.date.fromisoformat(t["date"])
    wd = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"][d.weekday()]
    status = "VYPREDANÉ" if t["sold_out"] else "VOĽNÉ"
    return f'{wd} {d.day}.{d.month}. {t["time"]} – {t["name"]} [{status}]'


def notify(title: str, message: str, click: str | None = None, priority: str = "default"):
    sent = False
    topic = os.environ.get("NTFY_TOPIC")
    if topic:
        server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        payload = {"topic": topic, "title": title, "message": message,
                   "priority": {"default": 3, "high": 4, "urgent": 5}.get(priority, 3),
                   "tags": ["ice_hockey"]}
        if click:
            payload["click"] = click
        req = urllib.request.Request(server, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
        sent = True
    tg_token, tg_chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        txt = f"{title}\n\n{message}" + (f"\n\n{click}" if click else "")
        data = urllib.parse.urlencode({"chat_id": tg_chat, "text": txt,
                                       "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{tg_token}/sendMessage",
                               data=data, timeout=30).read()
        sent = True
    print(f"--- {'SENT' if sent else 'NOT SENT (no channel configured)'}: {title}\n{message}\n")


def channel_configured() -> bool:
    return bool(os.environ.get("NTFY_TOPIC") or (
        os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")))


FAIL_ALERT_AFTER = int(os.environ.get("FAIL_ALERT_AFTER", "6"))  # 6 × 5 min = 30 min


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    return json.loads(STATE_FILE.read_text())


def save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def check(state: dict) -> dict:
    current = scan()
    print(f"Nájdených termínov '{NAME_FILTER}': {len(current)}")
    for t in sorted(current.values(), key=lambda t: (t["date"], t["time"])):
        print("  ", human(t))

    first_run = "terms" not in state
    old = state.get("terms", {})
    new_terms = [t for k, t in current.items() if k not in old]
    freed = [t for k, t in current.items()
             if k in old and old[k]["sold_out"] and not t["sold_out"]]

    if first_run:
        lines = [human(t) for t in sorted(current.values(), key=lambda t: (t["date"], t["time"]))]
        notify("Sledovanie Hokejka a puk spustené",
               "Aktuálne termíny:\n" + ("\n".join(lines) or "žiadne"), EVENT_URL)
    else:
        for t in sorted(freed, key=lambda t: (t["date"], t["time"])):
            notify("Uvoľnené miesto – Hokejka a puk!", human(t), link(t), "urgent")
        if new_terms:
            new_terms.sort(key=lambda t: (t["date"], t["time"]))
            notify(f"Nové termíny Hokejka a puk ({len(new_terms)})",
                   "\n".join(human(t) for t in new_terms), link(new_terms[0]), "high")
    return current


def send_test() -> int:
    current = scan()
    lines = [human(t) for t in sorted(current.values(), key=lambda t: (t["date"], t["time"]))]
    notify("🧪 Test – takto vyzerá upozornenie na uvoľnené miesto",
           "Toto je len skúška, nič sa neuvoľnilo.\nAktuálne termíny:\n"
           + ("\n".join(lines) or "žiadne"), EVENT_URL, "urgent")
    return 0


def main() -> int:
    if os.environ.get("TEST_NOTIFY") == "true":
        return send_test()
    if not channel_configured():
        scan_only = scan()
        print(f"Nájdených termínov '{NAME_FILTER}': {len(scan_only)}")
        print("Nie je nastavený žiadny kanál (NTFY_TOPIC / Telegram) – stav neukladám.")
        return 0

    state = load_state()
    try:
        state["terms"] = dict(sorted(check(state).items()))
    except Exception as e:  # noqa: BLE001
        layout = isinstance(e, LayoutChanged)
        msg = (f"Web sa asi zmenil, program mu nerozumie: {e}" if layout else f"Chyba: {e}")
        print("CHYBA – " + msg, file=sys.stderr)
        if state.get("alerted"):
            return 2 if layout else 1  # už ohlásené – stav nemeníme, aby nevznikali commity
        state["failures"] = state.get("failures", 0) + 1
        # zmena webu sa hlási hneď, sieťové chyby až keď pretrvávajú
        if not state.get("alerted") and (layout or state["failures"] >= FAIL_ALERT_AFTER):
            try:
                notify("⚠️ Sledovanie Hokejka a puk nefunguje",
                       msg + "\nKým to neopravíš, nové termíny sa nehlásia.",
                       "https://github.com/dzubansky/hokejka-watch/actions", "high")
                state["alerted"] = True
            except Exception as ne:  # noqa: BLE001
                print(f"Nepodarilo sa poslať upozornenie o chybe: {ne}", file=sys.stderr)
        save_state(state)
        return 2 if layout else 1

    if state.get("alerted"):
        notify("✅ Sledovanie Hokejka a puk znova funguje", "Kontroly prebiehajú normálne.")
    state.pop("failures", None)
    state.pop("alerted", None)
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
