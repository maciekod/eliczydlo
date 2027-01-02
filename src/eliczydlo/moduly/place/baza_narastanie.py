"""Odczyty narastania osoby: wcześniejsze zatwierdzone pozycje stosunku i łańcuch korekt listy.

Nic nie zapisuje. Daty wypłat i łańcuch korekt biorą się z tabeli listy płac.
"""

from __future__ import annotations

import sqlite3
from typing import Final

from eliczydlo.moduly.place import baza_lista as baza_lista
from eliczydlo.silnik.baza.odczyt import sql_do_wydruku

# Łańcuch korekt tej listy: ona sama i listy, które korygowała (koryguje_id), od najnowszej do pierwotnej.
_LANCUCH: Final = (
    "WITH RECURSIVE lancuch(id) AS ("
    "SELECT ? UNION ALL "
    "SELECT l.koryguje_id FROM lista_plac AS l JOIN lancuch AS c ON l.id = c.id "
    "WHERE l.koryguje_id IS NOT NULL"
    ") SELECT id FROM lancuch"
)


def lancuch_korekt(conn: sqlite3.Connection, lista_id: int) -> frozenset[int]:
    """Numery list z łańcucha korekt liczonej listy, razem z nią samą."""
    wiersze = conn.execute(_LANCUCH, (lista_id,)).fetchall()
    return frozenset(int(wiersz[0]) for wiersz in wiersze)


def wczesniejsze_pozycje(
    conn: sqlite3.Connection, umowa_id: int, data_wyplaty: str, lista_id: int
) -> list[sqlite3.Row | tuple[object, ...]]:
    """Zatwierdzone pozycje tego stosunku z wypłatą przed liczoną listą, bez jej łańcucha korekt.

    Kolejność: data wypłaty, id pierwszej listy łańcucha korekt, id pozycji. Tak ma wyglądać porządek z planu.
    """
    pomijane = lancuch_korekt(conn, lista_id)
    znaki = ", ".join("?" for _ in pomijane) or "NULL"
    return conn.execute(
        f"SELECT p.id, p.lista_plac_id, p.umowa_placowa_id, p.rodzaj_umowy, p.kod_tytulu, p.rodzaj_podatku, "
        f"p.zwolniona_fp, l.data_wyplaty "
        f"FROM lista_plac_pozycja AS p "
        f"JOIN {sql_do_wydruku('lista_plac')} AS l ON l.id = p.lista_plac_id "
        f"WHERE p.umowa_placowa_id = ? AND l.data_wyplaty <= ? AND l.id NOT IN ({znaki}) "
        f"ORDER BY l.data_wyplaty, l.id, p.id",
        (umowa_id, data_wyplaty, *pomijane),
    ).fetchall()


def skladniki_pozycji(conn: sqlite3.Connection, pozycja_ids: tuple[int, ...]) -> dict[int, dict[str, int]]:
    """Składniki w groszach dla pozycji, po nazwie składnika, bez brakujących wierszy."""
    if not pozycja_ids:
        return {}
    znaki = ", ".join("?" for _ in pozycja_ids)
    wynik: dict[int, dict[str, int]] = {}
    for pozycja_id, nazwa, grosze in conn.execute(
        f"SELECT s.pozycja_id, s.skladnik, s.kwota_gr FROM lista_plac_skladnik AS s WHERE s.pozycja_id IN ({znaki})",
        pozycja_ids,
    ).fetchall():
        wynik.setdefault(int(pozycja_id), {})[str(nazwa)] = int(grosze)
    return wynik


def zasilki_macierzynskie_miesiaca(conn: sqlite3.Connection, osoba_id: int, rok: int, do_dnia: str) -> int:
    """Suma w groszach zasiłków macierzyńskich tej osoby wypłaconych przez firmę w roku, do dnia wypłaty włącznie."""
    wynik = conn.execute(
        "SELECT COALESCE(SUM(z.kwota_gr), 0) FROM zasilek_nieobecnosc AS z "
        "JOIN umowa_placowa AS u ON u.id = z.umowa_placowa_id "
        "WHERE u.osoba_id = ? AND z.wyplaca = 'platnik' AND z.kod IN ('311', '319', '325', '327') "
        "AND z.cofa_id IS NULL AND z.data_wyplaty IS NOT NULL "
        "AND substr(z.data_wyplaty, 1, 4) = ? AND z.data_wyplaty <= ?",
        (osoba_id, str(rok), do_dnia),
    ).fetchone()
    return int(wynik[0])
