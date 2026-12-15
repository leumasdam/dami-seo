#!/usr/bin/env python3
"""
export_sheet.py — podklady pre Google tabuľku „DAMI e-shop: úlohy a čísla“.

Zapíše malé CSV súbory do priečinka sheet/. Tabuľka si ich číta sama vzorcom
    =IMPORTDATA("https://leumasdam.github.io/dami-seo/sheet/<súbor>.csv"; ","; "en_US")
takže stačí, že ich pondelkový beh commitne spolu s data.json.

Len skutočné čísla zo Search Console a Analytics za posledných WINDOW_DAYS dní (28)
oproti rovnako dlhému obdobiu predtým. Žiadne odhady ani vymyslené hodnoty:
čo sa nepodarí stiahnuť, do súboru nejde.

Samostatné spustenie (dáta si stiahne samo, data.json nemení):  python export_sheet.py
"""

import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "sheet"

KANALY = {
    "Organic Search": "Vyhľadávanie (Google a iné)",
    "Direct": "Priamo (napísaná adresa, záložka)",
    "Paid Search": "Platená reklama vo vyhľadávaní",
    "Paid Shopping": "Platená reklama v Nákupoch",
    "Cross-network": "Reklama Google (Performance Max)",
    "Display": "Bannerová reklama",
    "Organic Social": "Sociálne siete",
    "Paid Social": "Platená reklama na sociálnych sieťach",
    "Organic Shopping": "Google Nákupy (neplatené)",
    "Referral": "Odkazy z iných webov",
    "Email": "E-mail",
    "Organic Video": "Video",
    "AI Assistant": "AI asistenti (ChatGPT a podobné)",
    "Unassigned": "Nezaradené",
}


def _write(name, header, rows):
    OUT.mkdir(exist_ok=True)
    with open(OUT / name, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    print(f"  ✓ sheet/{name} · {len(rows)} riadkov")


def _sk(d):
    y, m, dd = d.split("-")
    return f"{int(dd)}. {int(m)}. {y}"


def _zmena(now, prev):
    """Slovné porovnanie, aby ho tabuľka nečítala ako číslo."""
    if not prev:
        return "predtým nič" if now else "bez zmeny"
    p = round((now / prev - 1) * 100)
    if p == 0:
        return "bez zmeny"
    return f"o {abs(p)} % {'viac' if p > 0 else 'menej'}"


def _pozicia_zmena(now, prev):
    d = round(now - prev, 1)
    if not prev or d == 0:
        return "bez zmeny"
    return f"{'horšie' if d > 0 else 'lepšie'} o {str(abs(d)).replace('.', ',')}"


def _kde(pos):
    if pos <= 3:
        return "hore na 1. strane"
    if pos <= 10:
        return "1. strana"
    if pos <= 20:
        return "2. strana"
    return "ďalej ako 2. strana"


def _sum(rows):
    c = sum(r["clicks"] for r in rows)
    i = sum(r["impressions"] for r in rows)
    p = sum(r["position"] * r["impressions"] for r in rows) / i if i else 0
    return c, i, p


def _by_query(rows):
    out = {}
    for r in rows:
        q = out.setdefault(r["query"], {"clicks": 0, "impressions": 0, "w": 0.0, "page": "", "top": -1})
        q["clicks"] += r["clicks"]
        q["impressions"] += r["impressions"]
        q["w"] += r["position"] * r["impressions"]
        if r["impressions"] > q["top"]:
            q["top"], q["page"] = r["impressions"], r["page"]
    return out


def _path(url):
    return "/" + url.split("//", 1)[-1].split("/", 1)[-1] if "//" in url else url


def write_all(gsc, ga, history):
    """gsc = fetch_gsc.fetch_weeks(), ga = fetch_ga4.fetch_overview(), history = data.json['history']"""
    # 1. vývoj po týždňoch (každý bod = posledných 28 dní k danému pondelku);
    #    dátum ide ako text „22. 6. 2026“, aby ho tabuľka neprepočítala podľa svojho jazyka
    _write("vyvoj.csv",
           ["Dátum", "Kliky z Googlu", "Zobrazenia v Googli", "Priemerná pozícia", "Návštevy z vyhľadávania"],
           [[_sk(h["date"]), h["clicks"], h["impressions"], h["position"], h["sessions"]] for h in history])

    teraz, obdobie = [], [f"Aktualizované {_sk(date.today().isoformat())}"]

    if gsc:
        cur, prev = gsc["current_week"], gsc["previous_week"]
        (c1, i1, p1), (c0, i0, p0) = _sum(cur), _sum(prev)
        teraz += [
            ["Kliky z Googlu", c1, c0, _zmena(c1, c0)],
            ["Zobrazenia v Googli", i1, i0, _zmena(i1, i0)],
            ["Priemerná pozícia v Googli", round(p1, 1), round(p0, 1), _pozicia_zmena(p1, p0)],
        ]
        r = gsc.get("date_range", {}).get("current")
        if r:
            obdobie.append(f"Search Console {_sk(r[0])} – {_sk(r[1])}")

        # 2. čo ľudia hľadajú
        q1, q0 = _by_query(cur), _by_query(prev)
        top = sorted(q1.items(), key=lambda kv: (-kv[1]["impressions"], -kv[1]["clicks"]))[:30]
        _write("vyrazy.csv",
               ["Hľadaný výraz", "Kliky", "Zobrazenia", "Pozícia", "Kde sme", "Zobrazenia predtým", "Stránka"],
               [[q, v["clicks"], v["impressions"], round(v["w"] / v["impressions"], 1) if v["impressions"] else "",
                 _kde(v["w"] / v["impressions"]) if v["impressions"] else "",
                 q0.get(q, {}).get("impressions", 0), _path(v["page"])] for q, v in top])

    if ga:
        ch1 = {r["channel"]: r["sessions"] for r in ga["channels"]["current"]}
        ch0 = {r["channel"]: r["sessions"] for r in ga["channels"]["previous"]}
        s1, s0 = sum(ch1.values()), sum(ch0.values())
        o1, o0 = ch1.get("Organic Search", 0), ch0.get("Organic Search", 0)
        teraz += [
            ["Návštevy z vyhľadávania", o1, o0, _zmena(o1, o0)],
            ["Všetky návštevy webu", s1, s0, _zmena(s1, s0)],
        ]
        r = ga.get("date_range", {}).get("current")
        if r:
            obdobie.append(f"Analytics {_sk(r[0])} – {_sk(r[1])}")

        # 3. odkiaľ ľudia prišli
        _write("kanaly.csv", ["Odkiaľ prišli", "Návštevy", "Predtým"],
               [[KANALY.get(k, k), v, ch0.get(k, 0)] for k, v in sorted(ch1.items(), key=lambda kv: -kv[1])])

        # 4. čo si na webe pozerajú
        _write("stranky.csv", ["Stránka", "Zobrazenia stránky", "Návštevy"],
               [[r["page"], r["views"], r["sessions"]] for r in ga["pages"]])

    if teraz:
        _write("teraz.csv", ["Ukazovateľ", "Posledných 28 dní", "28 dní predtým", "Zmena"], teraz)
    _write("obdobie.csv", ["Obdobie"], [[" · ".join(obdobie)]])


def main():
    from fetch_gsc import fetch_weeks
    from fetch_ga4 import fetch_overview
    gsc, ga = fetch_weeks(), fetch_overview()
    if gsc is None and ga is None:
        print("✗ Nepodarilo sa stiahnuť ani Search Console, ani Analytics.", file=sys.stderr)
        return 1
    history = json.loads((ROOT / "data.json").read_text(encoding="utf-8")).get("history", [])
    write_all(gsc, ga, history)
    return 0


if __name__ == "__main__":
    sys.exit(main())
