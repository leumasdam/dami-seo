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
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "sheet"

# kanál v Analytics → (názov po slovensky, vysvetlenie pre klienta)
KANALY = {
    "Organic Search": ("Vyhľadávanie", "Našli nás cez Google alebo iný vyhľadávač, bez platenej reklamy."),
    "Direct": ("Priamo", "Napísali adresu, mali ju v záložkách, alebo sa zdroj nedal zistiť."),
    "Paid Search": ("Reklama vo vyhľadávaní", "Klikli na našu platenú reklamu vo výsledkoch Googlu."),
    "Paid Shopping": ("Reklama v Nákupoch", "Klikli na platený produkt v Google Nákupoch."),
    "Cross-network": ("Reklama Google (Performance Max)", "Klikli na reklamu, ktorú Google sám rozmiestňuje po svojich službách."),
    "Display": ("Bannerová reklama", "Klikli na obrázkovú reklamu na inom webe."),
    "Organic Social": ("Sociálne siete", "Prišli z Facebooku, Instagramu a podobne, nie z reklamy."),
    "Paid Social": ("Reklama na sociálnych sieťach", "Klikli na platenú reklamu na Facebooku alebo Instagrame."),
    "Organic Shopping": ("Google Nákupy (neplatené)", "Klikli na náš produkt v Google Nákupoch bez reklamy."),
    "Referral": ("Odkazy z iných webov", "Klikli na odkaz na inej stránke."),
    "Email": ("E-mail", "Klikli na odkaz v e-maile."),
    "Organic Video": ("Video", "Prišli z YouTube alebo iného videa."),
    "AI Assistant": ("AI asistenti", "Prišli z odkazu v ChatGPT alebo inom AI asistentovi."),
    "Unassigned": ("Nezaradené", "Google nevedel určiť, odkiaľ návšteva prišla."),
}
GSC, GA = "Google Search Console", "Google Analytics"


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
    if max(now, prev) < 20:  # pri pár kusoch percentá zavádzajú (z 1 na 4 nie je „o 300 % viac“)
        d = now - prev
        return "bez zmeny" if d == 0 else f"o {abs(d)} {'viac' if d > 0 else 'menej'}"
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
    #    dátum ide ako text „do 22. 6. 2026“: samotné „3. 8. 2026“ by IMPORTDATA s en_US
    #    prečítal ako 8. marca a ukázal poradové číslo dňa
    _write("vyvoj.csv",
           ["28 dní", "Kliky z Googlu", "Zobrazenia v Googli", "Priemerná pozícia", "Návštevy z vyhľadávania"],
           [["do " + _sk(h["date"]), h["clicks"], h["impressions"], h["position"], h["sessions"]] for h in history])

    teraz, obdobie = [], [f"Aktualizované {_sk(date.today().isoformat())}"]

    if gsc:
        cur, prev = gsc["current_week"], gsc["previous_week"]
        (c1, i1, p1), (c0, i0, p0) = _sum(cur), _sum(prev)
        teraz += [
            ["Zobrazenia v Googli", i1, i0, _zmena(i1, i0),
             "Koľkokrát sa náš web ukázal ľuďom vo výsledkoch vyhľadávania.", GSC],
            ["Kliky z Googlu", c1, c0, _zmena(c1, c0),
             "Koľkokrát na nás vo výsledkoch aj klikli.", GSC],
            ["Priemerná pozícia v Googli", round(p1, 1), round(p0, 1), _pozicia_zmena(p1, p0),
             "Na ktorom mieste vo výsledkoch sme v priemere. 1 je úplne hore, od 11 je druhá strana.", GSC],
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
            ["Návštevy z vyhľadávania", o1, o0, _zmena(o1, o0),
             "Návštevy webu, ktoré prišli z Googlu a iných vyhľadávačov, bez reklamy.", GA],
            ["Všetky návštevy webu", s1, s0, _zmena(s1, s0),
             "Všetky návštevy dokopy, nech prišli odkiaľkoľvek.", GA],
        ]
        # Objednávky a tržby: kým Analytics nevidí ani jeden nákup, nepíšeme nulu, ale že sa nemerajú.
        od = ga.get("orders") or {}
        n1, n0 = od.get("current", {}).get("count", 0), od.get("previous", {}).get("count", 0)
        t1, t0 = od.get("current", {}).get("revenue", 0), od.get("previous", {}).get("revenue", 0)
        if n1 or n0:
            teraz += [
                ["Objednávky cez web", n1, n0, _zmena(n1, n0), "Koľko objednávok prišlo cez e-shop.", GA],
                ["Tržby cez web (€)", t1, t0, _zmena(t1, t0), "Za koľko eur sa cez e-shop predalo.", GA],
            ]
        else:
            kedy = GA + ", zapneme pri spustení nového webu"
            teraz += [
                ["Objednávky cez web", "zatiaľ nemeriame", "", "", "Koľko objednávok prišlo cez e-shop.", kedy],
                ["Tržby cez web", "zatiaľ nemeriame", "", "", "Za koľko eur sa cez e-shop predalo.", kedy],
            ]
        r = ga.get("date_range", {}).get("current")
        if r:
            obdobie.append(f"Analytics {_sk(r[0])} – {_sk(r[1])}")

        # 3. odkiaľ ľudia prišli
        # rovnaké poradie stĺpcov ako teraz.csv, aby v tabuľke sedeli pod sebou
        _write("kanaly.csv", ["Odkiaľ prišli", "Posledných 28 dní", "28 dní predtým", "Zmena", "Čo to znamená"],
               [[KANALY.get(k, (k, ""))[0], v, ch0.get(k, 0), _zmena(v, ch0.get(k, 0)), KANALY.get(k, (k, ""))[1]]
                for k, v in sorted(ch1.items(), key=lambda kv: -kv[1])])

        # 4. čo si na webe pozerajú
        _write("stranky.csv", ["Stránka", "Zobrazenia stránky", "Návštevy"],
               [[r["page"], r["views"], r["sessions"]] for r in ga["pages"]])

        # 5. čo hľadajú priamo na e-shope (posledných 90 dní, pri menšom okne je to pár riadkov).
        #    Súbor je verejný, preto len výrazy hľadané aspoň dvakrát a bez e-mailov či dlhých čísel:
        #    do vyhľadávania ľudia občas napíšu aj meno, adresu alebo telefón.
        hladane = [[q, n] for q, n in (ga.get("searches") or [])
                   if n >= 2 and "@" not in q and not re.search(r"\d{6,}", q.replace(" ", ""))]
        _write("hladanie.csv", ["Hľadané na e-shope", "Koľkokrát"], hladane[:40])

    if teraz:
        teraz.append(["Reklama (útrata, objednávky z reklamy)", "zatiaľ nebeží", "", "",
                      "Koľko stála reklama a čo priniesla.", "Google Ads, pridáme po spustení reklamy"])
        _write("teraz.csv", ["Ukazovateľ", "Posledných 28 dní", "28 dní predtým", "Zmena",
                             "Čo to znamená", "Odkiaľ to berieme"], teraz)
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
