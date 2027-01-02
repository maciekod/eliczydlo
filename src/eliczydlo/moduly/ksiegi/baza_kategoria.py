"""Tabela `sprawozdanie_dane`: dane sprawozdania wpisane przez użytkownika. Reguł i odmów tu nie ma."""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

from eliczydlo.moduly.ksiegi.dane_kategoria import (
    DaneSprawozdania,
    PodpisSprawozdania,
    PoprzedniRok,
    StatusPoprzedni,
    WielkosciPoprzednie,
    Zatrudnienie,
)
from eliczydlo.silnik.kwoty import z_groszy

type _Wartosc = str | int | None

_KOLUMNY = (
    "podpis_data, podpis_osoba_ksiag, podpis_kierownik, podpis_zarzad_jednoosobowy, "
    "zatrudnienie, zatrudnienie_osoba, zatrudnienie_dzien, "
    "poprzedni_status, poprzedni_osoba, poprzedni_dzien, "
    "poprzedni_aktywa_gr, poprzedni_przychody_gr, poprzedni_zatrudnienie"
)


def _tekst(wartosc: object) -> str:
    if not isinstance(wartosc, str):
        raise ValueError("Wiersz sprawozdania ma zły typ kolumny tekstowej.")
    return wartosc


def _liczba(wartosc: object) -> int:
    if not isinstance(wartosc, int):
        raise ValueError("Wiersz sprawozdania ma zły typ kolumny liczbowej.")
    return wartosc


def odczytaj(conn: sqlite3.Connection, okres_id: int) -> DaneSprawozdania | None:
    wiersz: tuple[object, ...] | None = conn.execute(
        f"SELECT {_KOLUMNY} FROM sprawozdanie_dane WHERE okres_obrotowy_id = ?", (okres_id,)
    ).fetchone()
    if wiersz is None:
        return None
    (pdata, posoba, pkier, pzarz, zat, zat_osoba, zat_dzien, pstat, pposoba, pdzien, pa, pp, pz) = wiersz
    podpis = None
    if pdata is not None:
        podpis = PodpisSprawozdania(
            data=date.fromisoformat(_tekst(pdata)),
            osoba_ksiag=_tekst(posoba),
            kierownik=_tekst(pkier),
            zarzad_jednoosobowy=_liczba(pzarz) == 1,
        )
    zatrudnienie = None
    if zat is not None:
        zatrudnienie = Zatrudnienie(
            srednioroczne=Decimal(_tekst(zat)), osoba=_tekst(zat_osoba), dzien=date.fromisoformat(_tekst(zat_dzien))
        )
    poprzedni = None
    if pstat is not None:
        poprzedni = PoprzedniRok(
            status=StatusPoprzedni[_tekst(pstat)], osoba=_tekst(pposoba), dzien=date.fromisoformat(_tekst(pdzien))
        )
    wielkosci = None
    if pa is not None:
        wielkosci = WielkosciPoprzednie(
            aktywa=z_groszy(_liczba(pa)),
            przychody=z_groszy(_liczba(pp)),
            zatrudnienie=Decimal(_tekst(pz)),
        )
    return DaneSprawozdania(
        okres_obrotowy_id=okres_id,
        podpis=podpis,
        zatrudnienie=zatrudnienie,
        poprzedni_rok=poprzedni,
        wielkosci_poprzednie=wielkosci,
    )


def _wpisz(conn: sqlite3.Connection, okres_id: int, wartosci: dict[str, _Wartosc], teraz: str) -> None:
    # Nazwy kolumn idą z kodu, nie od użytkownika, więc składanie SQL tu jest bezpieczne.
    nazwy = ", ".join(("okres_obrotowy_id", *wartosci, "utworzono"))
    znaki = ", ".join("?" * (len(wartosci) + 2))
    zmiany = ", ".join(f"{nazwa} = excluded.{nazwa}" for nazwa in wartosci)
    conn.execute(
        f"INSERT INTO sprawozdanie_dane ({nazwy}) VALUES ({znaki}) "
        f"ON CONFLICT(okres_obrotowy_id) DO UPDATE SET {zmiany}",
        (okres_id, *wartosci.values(), teraz),
    )


def zapisz_podpis(conn: sqlite3.Connection, okres_id: int, p: PodpisSprawozdania, teraz: str) -> None:
    _wpisz(
        conn,
        okres_id,
        {
            "podpis_data": p.data.isoformat(),
            "podpis_osoba_ksiag": p.osoba_ksiag,
            "podpis_kierownik": p.kierownik,
            "podpis_zarzad_jednoosobowy": int(p.zarzad_jednoosobowy),
        },
        teraz,
    )


def zapisz_zatrudnienie(
    conn: sqlite3.Connection, okres_id: int, srednioroczne: Decimal, osoba: str, dzien: date, teraz: str
) -> None:
    _wpisz(
        conn,
        okres_id,
        {"zatrudnienie": str(srednioroczne), "zatrudnienie_osoba": osoba, "zatrudnienie_dzien": dzien.isoformat()},
        teraz,
    )


def zapisz_poprzedni(
    conn: sqlite3.Connection,
    okres_id: int,
    status: StatusPoprzedni,
    osoba: str,
    dzien: date,
    wielkosci: tuple[int, int, str] | None,
    teraz: str,
) -> None:
    # Trzy wielkości zapisuje się razem albo wcale, więc brak całej trójki czyści ich kolumny.
    aktywa_gr, przychody_gr, zatrudnienie = (None, None, None) if wielkosci is None else wielkosci
    _wpisz(
        conn,
        okres_id,
        {
            "poprzedni_status": status.name,
            "poprzedni_osoba": osoba,
            "poprzedni_dzien": dzien.isoformat(),
            "poprzedni_aktywa_gr": aktywa_gr,
            "poprzedni_przychody_gr": przychody_gr,
            "poprzedni_zatrudnienie": zatrudnienie,
        },
        teraz,
    )
