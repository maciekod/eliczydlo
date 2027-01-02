"""Odczyty i zapisy reguł konta zakupu oraz odczyt decyzji dostawców (krok N08-1-17).

Podpowiedź dla wielu dostawców idzie dwoma zapytaniami, niezależnie od liczby NIP-ów. Decyzje to dekrety główne
zakupów, bo z nich wynika, na które konto dostawca był dotąd księgowany. Zaliczki i dekrety cofnięte odpadają.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from eliczydlo.moduly.ksiegi.dane_dekretacja import PrawoOdliczenia
from eliczydlo.moduly.ksiegi.dane_regula_konta import RegulaKonta
from eliczydlo.silnik.baza.chwila import chwila_utc

_KOLUMNY = (
    "r.id, r.nip, ko.numer, r.prawo_do_odliczenia, r.proporcja, r.uzasadnienie"
)
_Surowa = tuple[int, str, str, str, str | None, str | None]
# Dekret główny zakupu dostawcy: NIP z kontrahenta, konto kosztu, prawo, proporcja i netto w groszach.
type WierszDecyzji = tuple[str, str | None, str | None, str | None, int]


def czynne(conn: sqlite3.Connection) -> tuple[RegulaKonta, ...]:
    wiersze: list[_Surowa] = conn.execute(
        f"SELECT {_KOLUMNY} FROM regula_konta_zakupu AS r JOIN konto AS ko ON ko.id = r.konto_id "
        "WHERE r.wycofano IS NULL ORDER BY r.id"
    ).fetchall()
    return tuple(_regula(wiersz) for wiersz in wiersze)


def czynna(conn: sqlite3.Connection, regula_id: int) -> RegulaKonta | None:
    wiersz: _Surowa | None = conn.execute(
        f"SELECT {_KOLUMNY} FROM regula_konta_zakupu AS r JOIN konto AS ko ON ko.id = r.konto_id "
        "WHERE r.id = ? AND r.wycofano IS NULL",
        (regula_id,),
    ).fetchone()
    return None if wiersz is None else _regula(wiersz)


def czynna_dla_nip(conn: sqlite3.Connection, nip: str) -> RegulaKonta | None:
    wiersz: _Surowa | None = conn.execute(
        f"SELECT {_KOLUMNY} FROM regula_konta_zakupu AS r JOIN konto AS ko ON ko.id = r.konto_id "
        "WHERE r.nip = ? AND r.wycofano IS NULL",
        (nip,),
    ).fetchone()
    return None if wiersz is None else _regula(wiersz)


def reguly_dla_nipow(conn: sqlite3.Connection, nipy: tuple[str, ...]) -> tuple[RegulaKonta, ...]:
    # Jedno zapytanie dla wszystkich NIP-ów, żeby podpowiedź nie rosła z liczbą dostawców.
    wiersze: list[_Surowa] = conn.execute(
        f"SELECT {_KOLUMNY} FROM regula_konta_zakupu AS r JOIN konto AS ko ON ko.id = r.konto_id "
        f"WHERE r.wycofano IS NULL AND r.nip IN ({_znaki(nipy)})",
        nipy,
    ).fetchall()
    return tuple(_regula(wiersz) for wiersz in wiersze)


def decyzje_dla_nipow(conn: sqlite3.Connection, nipy: tuple[str, ...]) -> tuple[WierszDecyzji, ...]:
    # Dekret główny zakupu z czynnym stanem, bez zaliczki. Konto to pierwszy Wn poza VAT naliczonym w kolejności lp.
    # Przeniesiony dekret bez netto idzie z zerem, żeby nie podnosił najwyższej kwoty.
    wiersze: list[WierszDecyzji] = conn.execute(
        "SELECT k.nip, (SELECT ko.numer FROM zapis AS z JOIN konto AS ko ON ko.id = z.konto_id "
        "WHERE z.dekret_id = p.dekret_id AND z.strona = 'WN' AND ko.numer <> '222' AND ko.numer NOT LIKE '222.%' "
        "ORDER BY z.lp LIMIT 1), p.prawo_do_odliczenia, p.proporcja, COALESCE(p.w_tym_netto_gr, 0) "
        "FROM dekret_pomocniczy_faktury AS p "
        "JOIN rozrachunek AS r ON r.zapis_id IN (SELECT z.id FROM zapis AS z WHERE z.dekret_id = p.dekret_id) "
        "JOIN kontrahent AS k ON k.id = r.kontrahent_id "
        f"WHERE p.rola = 'glowny' AND p.faktura_zakupu_id IS NOT NULL AND k.nip IN ({_znaki(nipy)}) "
        "AND NOT EXISTS (SELECT 1 FROM zaliczka_zakupu AS zk WHERE zk.dekret_id = p.dekret_id) "
        "AND NOT EXISTS (SELECT 1 FROM dekret AS s WHERE s.koryguje_id = p.dekret_id AND s.rodzaj_zapisu = 'storno') "
        "ORDER BY p.id",
        nipy,
    ).fetchall()
    return tuple(wiersze)


def dodaj(conn: sqlite3.Connection, naglowek: dict[str, str | int | None], teraz: datetime) -> int:
    kolumny = ", ".join(naglowek)
    znaki = ", ".join("?" for _ in naglowek)
    kursor = conn.execute(
        f"INSERT INTO regula_konta_zakupu ({kolumny}, utworzono) VALUES ({znaki}, ?)",
        (*naglowek.values(), chwila_utc(teraz)),
    )
    return int(kursor.lastrowid or 0)


def wycofaj(conn: sqlite3.Connection, regula_id: int, teraz: datetime) -> None:
    conn.execute(
        "UPDATE regula_konta_zakupu SET wycofano = ? WHERE id = ? AND wycofano IS NULL",
        (chwila_utc(teraz), regula_id),
    )


def _regula(wiersz: _Surowa) -> RegulaKonta:
    id_, nip, konto, prawo, proporcja, uzasadnienie = wiersz
    return RegulaKonta(
        id=id_,
        nip=nip,
        konto=konto,
        prawo=PrawoOdliczenia[prawo],
        proporcja=None if proporcja is None else Decimal(proporcja),
        uzasadnienie=uzasadnienie,
    )


def _znaki(wartosci: Iterable[str]) -> str:
    return ", ".join("?" for _ in wartosci)
