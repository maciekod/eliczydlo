"""Odczyty narastania osoby: zatwierdzone pozycje osoby i łańcuch korekt listy. Nic nie zapisuje."""

from __future__ import annotations

import sqlite3
from typing import Final

from eliczydlo.silnik.baza.odczyt import sql_do_wydruku

# Łańcuch korekt liczonej listy: ona sama i listy, które ona koryguje (koryguje_id), w górę do pierwotnej.
_LANCUCH: Final = (
    "WITH RECURSIVE lancuch(id) AS ("
    "SELECT ? UNION ALL "
    "SELECT l.koryguje_id FROM lista_plac AS l JOIN lancuch AS c ON l.id = c.id "
    "WHERE l.koryguje_id IS NOT NULL"
    ") SELECT id FROM lancuch"
)

# Korzeń łańcucha korekt każdej listy: pierwsza lista łańcucha, po której idzie porządek z planu.
_KORZENIE: Final = (
    "WITH RECURSIVE korzen(lista, korzen_id) AS ("
    "SELECT id, id FROM lista_plac WHERE koryguje_id IS NULL "
    "UNION ALL "
    "SELECT l.id, k.korzen_id FROM lista_plac AS l JOIN korzen AS k ON l.koryguje_id = k.lista"
    ") "
)


def lista_wyplata(conn: sqlite3.Connection, lista_id: int) -> str:
    """Dzień wypłaty liczonej listy w postaci ISO. Brak listy to błąd programu, bo wołający ją wybrał."""
    wiersz = conn.execute("SELECT data_wyplaty FROM lista_plac WHERE id = ?", (lista_id,)).fetchone()
    if wiersz is None:
        raise ValueError(f"Brak listy płac {lista_id}: błąd programu.")
    return str(wiersz[0])


def lancuch_korekt(conn: sqlite3.Connection, lista_id: int) -> frozenset[int]:
    """Numery liczonej listy i list, które ona koryguje. Ich pozycje nie wchodzą do narastania."""
    wiersze = conn.execute(_LANCUCH, (lista_id,)).fetchall()
    return frozenset(int(wiersz[0]) for wiersz in wiersze)


def zatwierdzone_pozycje(
    conn: sqlite3.Connection, osoba_id: int, do_dnia: str, lista_id: int
) -> list[tuple[object, ...]]:
    """Pozycje osoby z czynnych, zatwierdzonych list z wypłatą do dnia włącznie, bez łańcucha korekt liczonej listy.

    Kolejność: dzień wypłaty, korzeń łańcucha korekt, numer pozycji. Zwraca wiersze w tej kolejności, w tym
    datę przekazania PPK listy, żeby usługa nazwała miesiąc przychodu PPK.
    """
    pomijane = lancuch_korekt(conn, lista_id)
    znaki = ", ".join("?" for _ in pomijane)
    return conn.execute(
        _KORZENIE
        + "SELECT p.id, l.data_wyplaty, l.data_przekazania_ppk, p.umowa_placowa_id, p.rodzaj_umowy, "
        "p.kod_tytulu, p.rodzaj_podatku, p.zwolniona_fp "
        f"FROM lista_plac_pozycja AS p "
        f"JOIN {sql_do_wydruku('lista_plac')} AS l ON l.id = p.lista_plac_id "
        "JOIN korzen AS kz ON kz.lista = l.id "
        f"WHERE p.osoba_id = ? AND l.data_wyplaty <= ? AND l.id NOT IN ({znaki}) "
        "ORDER BY l.data_wyplaty, kz.korzen_id, p.id",
        (osoba_id, do_dnia, *pomijane),
    ).fetchall()


def skladniki_pozycji(conn: sqlite3.Connection, pozycja_ids: tuple[int, ...]) -> dict[int, dict[str, int]]:
    """Składniki w groszach dla pozycji, po nazwie składnika. Brak wiersza składnika nie trafia do słownika."""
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
