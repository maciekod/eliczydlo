"""Adapter modułu kpir po stronie starego programu: spisy zapisuje usługa `eliczydlo.uslugi.kpir`, dochód i sumy czyta
z `eliczydlo.kpir.zamkniecie_roku` i `eliczydlo.kpir.model`.

Wpisy KPiR stary program tworzy tylko z faktur (przychód i zakup), więc ten adapter nie zapisuje wpisów. Ich zapis
porównuje adapter faktur, a tutaj sprawdzane są już spisy i odczyty. Funkcje tego pliku nie znają nowego silnika.
Odmowa starego programu (`KpirError`) przy pytaniu to obserwacja `*`, a przy zapisie nic nie zapisuje.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from porownanie.model import Obserwacja, Pytanie, Rodzaj, Srodowisko, Zdarzenie

if TYPE_CHECKING:
    from eliczydlo.core.kontekst import Kontekst

OPERACJA_SPIS_POCZATKOWY = "kpir.spis_poczatkowy_zapisz"
OPERACJA_SPIS_KONCOWY = "kpir.spis_koncowy_zapisz"
PYTANIE_DOCHODU = "kpir.dochod_roku"
PYTANIE_NARASTAJACE = "kpir.przychody_narastajaco"
# Pierwszy miesiąc, od którego porównanie sumuje przychody i koszty narastająco.
MIESIAC_POCZATKU = "2025-01"
_GROSZE = Decimal("0.01")


def wykonaj(s: Srodowisko, z: Zdarzenie) -> None:
    if z.operacja == OPERACJA_SPIS_POCZATKOWY:
        _spis(s, z, poczatkowy=True)
    elif z.operacja == OPERACJA_SPIS_KONCOWY:
        _spis(s, z, poczatkowy=False)
    else:
        raise ValueError(f"kpir: stary program nie zna operacji {z.operacja}")


def odpowiedz(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    if q.co == PYTANIE_DOCHODU:
        return _dochod(s, q)
    if q.co == PYTANIE_NARASTAJACE:
        return _narastajaco(s, q)
    # Pytanie, którego stary program nie ma w tym porównaniu, to stan `BRAK_FUNKCJI`, a nie błąd.
    return tuple(Obserwacja(pole, Rodzaj.BRAK_FUNKCJI, "") for pole in q.pola)


def _spis(s: Srodowisko, z: Zdarzenie, *, poczatkowy: bool) -> None:
    from eliczydlo.bledy import KpirError
    from eliczydlo.core.config import wczytaj as wczytaj_config
    from eliczydlo.core.db import polacz
    from eliczydlo.uslugi import kpir as uslugi

    d = _slownik(z.dane, wymagane=frozenset({"rok", "data", "wartosc"}), opcjonalne=frozenset())
    data = date.fromisoformat(d["data"])
    wartosc = Decimal(d["wartosc"])
    cfg = wczytaj_config(sciezka_config=s.config)
    conn = polacz(s.baza)
    try:
        if poczatkowy:
            # Usługa spisu otwierającego nie przyjmuje `cfg`, tylko połączenie i wartości (sygnatura w `uslugi/kpir.py`).
            uslugi.zapisz_remanent_i_eksportuj(conn, int(d["rok"]), data, wartosc)
        else:
            uslugi.zapisz_remanent_koncowy_i_eksportuj(
                cfg,
                conn,
                kontekst=_kontekst(conn, "porownanie kpir"),
                rok=int(d["rok"]),
                data_spisu=data,
                wartosc=wartosc,
            )
    except KpirError:
        # Odmowa spisu nic nie zapisuje; różnicę pokaże dochód roku, bo stary program nie ma pytania o sam spis.
        return
    finally:
        conn.close()


def _dochod(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    from eliczydlo.bledy import KpirError
    from eliczydlo.core.db import polacz
    from eliczydlo.kpir import zamkniecie_roku as kpir_rok

    if set(q.pola) - {"przychod", "koszty", "dochod"}:
        raise ValueError(f"kpir: {PYTANIE_DOCHODU} ma pola przychod, koszty i dochod, podano {q.pola}")
    d = _slownik(q.dane, wymagane=frozenset({"rok"}), opcjonalne=frozenset())
    rok = int(d["rok"])
    conn = polacz(s.baza)
    try:
        wartosci = {
            "przychod": kpir_rok.suma_przychodu_rok(conn, rok),
            "koszty": kpir_rok.suma_kosztow_rok(conn, rok),
            "dochod": kpir_rok.dochod_roczny(conn, rok),
        }
    except KpirError as blad:
        # Brak remanentu odmawia w starym programie, więc porównanie widzi to jako odmowę, a nie liczbę.
        return (Obserwacja("*", Rodzaj.ODMOWA, blad.kod),)
    finally:
        conn.close()
    return tuple(Obserwacja(pole, Rodzaj.KWOTA, str(wartosci[pole].quantize(_GROSZE, rounding=ROUND_HALF_UP))) for pole in q.pola)


def _narastajaco(s: Srodowisko, q: Pytanie) -> tuple[Obserwacja, ...]:
    from eliczydlo.core.db import polacz
    from eliczydlo.kpir import model as kpir_model

    if set(q.pola) - {"przychod", "koszty"}:
        raise ValueError(f"kpir: {PYTANIE_NARASTAJACE} ma pola przychod i koszty, podano {q.pola}")
    d = _slownik(q.dane, wymagane=frozenset({"miesiac"}), opcjonalne=frozenset())
    konczy = d["miesiac"]
    przychod = Decimal("0")
    koszty = Decimal("0")
    conn = polacz(s.baza)
    try:
        for miesiac in _miesiace(MIESIAC_POCZATKU, konczy):
            przychod += kpir_model.suma_przychodu(conn, miesiac)
            koszty += kpir_model.suma_kosztow_do_dochodu(conn, miesiac)
    finally:
        conn.close()
    wartosci = {"przychod": przychod, "koszty": koszty}
    return tuple(Obserwacja(pole, Rodzaj.KWOTA, str(wartosci[pole].quantize(_GROSZE, rounding=ROUND_HALF_UP))) for pole in q.pola)


def _miesiace(od: str, do: str) -> tuple[str, ...]:
    """Miesiące `RRRR-MM` od `od` do `do` włącznie. Format złego miesiąca to błąd danych, nie pusta lista."""
    rok, miesiac = (int(c) for c in od.split("-"))
    koniec_rok, koniec_miesiac = (int(c) for c in do.split("-"))
    wynik: list[str] = []
    while (rok, miesiac) <= (koniec_rok, koniec_miesiac):
        wynik.append(f"{rok:04d}-{miesiac:02d}")
        rok, miesiac = (rok + 1, 1) if miesiac == 12 else (rok, miesiac + 1)
    return tuple(wynik)


def _kontekst(conn: sqlite3.Connection, powod: str) -> Kontekst:
    """Koperta starego programu z właścicielem bazy, tak jak w `ryczalt_stary`."""
    from eliczydlo.core import podmiot
    from eliczydlo.core.kontekst import Kontekst as KontekstStarego

    wlasciciel = podmiot.wczytaj(conn)
    if wlasciciel is None:
        raise ValueError("kpir: stara baza nie ma podmiotu")
    return KontekstStarego.nowy(entity_id=wlasciciel.entity_id, source="test", reason=powod)


def _slownik(
    pary: tuple[tuple[str, str], ...], *, wymagane: frozenset[str], opcjonalne: frozenset[str]
) -> dict[str, str]:
    dane = dict(pary)
    if len(dane) != len(pary):
        raise ValueError("kpir: klucz danych występuje dwa razy")
    brak = wymagane - dane.keys()
    if brak:
        raise ValueError(f"kpir: brak pól {', '.join(sorted(brak))}")
    nieznane = dane.keys() - wymagane - opcjonalne
    if nieznane:
        raise ValueError(f"kpir: nieznane pola {', '.join(sorted(nieznane))}")
    return dane

