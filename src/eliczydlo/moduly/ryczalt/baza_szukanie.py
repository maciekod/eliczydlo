"""SQL szukania wpisów ewidencji ryczałtu do przypięcia dokumentu. Czyta czynne wiersze bez ograniczenia do roku."""

from __future__ import annotations

import sqlite3

from eliczydlo.silnik.baza.odczyt import sql_czynne

TABELA = "ryczalt_przychod"

# Kolejność kolumn: id, numer dowodu, uwagi, data uzyskania i kwota w groszach.
type WierszWpisu = tuple[int, str, str | None, str, int]


def _zapytanie() -> str:
    # Storno zdejmuje wiersz z sumy, więc wiersz, który storno zniosło, nie jest do wskazania.
    # `sql_czynne` tego nie wyklucza, bo liczy się z parą wiersza i storna.
    return (
        "SELECT w.id, w.numer_dowodu, w.uwagi, w.data_uzyskania, w.kwota_gr "
        f"FROM {sql_czynne(TABELA)} AS w "
        "WHERE w.rodzaj_zapisu <> 'storno' AND NOT EXISTS "
        f"(SELECT 1 FROM {TABELA} AS c WHERE c.koryguje_id = w.id AND c.rodzaj_zapisu = 'storno')"
    )


def czynne(conn: sqlite3.Connection) -> list[WierszWpisu]:
    """Wszystkie czynne wiersze ewidencji, od najstarszego id."""
    return conn.execute(_zapytanie() + " ORDER BY w.id").fetchall()


def czynny(conn: sqlite3.Connection, wiersz_id: int) -> WierszWpisu | None:
    """Czynny wiersz o tym id. Brak wiersza albo wiersz zniesiony stornem to `None`."""
    wiersz: WierszWpisu | None = conn.execute(_zapytanie() + " AND w.id = ?", (wiersz_id,)).fetchone()
    return wiersz
