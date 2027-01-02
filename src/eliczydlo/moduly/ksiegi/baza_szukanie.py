"""SQL szukania dekretów do przypięcia dokumentu. Czyta czynne dekrety bez ograniczenia do miesiąca."""

from __future__ import annotations

import sqlite3

from eliczydlo.silnik.baza.odczyt import sql_czynne

TABELA = "dekret"

# Kolejność kolumn: id, numer dowodu, opis, data operacji i suma strony Wn w groszach.
type WierszWpisu = tuple[int, str | None, str, str, int]


def _zapytanie() -> str:
    # Storno zdejmuje dekret z sumy, więc dekret, który storno zniosło, nie jest do wskazania.
    # `sql_czynne` tego nie wyklucza, bo liczy się z parą dekretu i storna.
    return (
        "SELECT d.id, COALESCE(d.numer_dowodu, u.numer_dowodu), d.opis, d.data_operacji, "
        "(SELECT COALESCE(SUM(z.kwota_gr), 0) FROM zapis AS z WHERE z.dekret_id = d.id AND z.strona = 'WN') "
        f"FROM {sql_czynne(TABELA)} AS d "
        "LEFT JOIN dekret_uzupelnienie_dowodu AS u ON u.dekret_id = d.id "
        "WHERE d.rodzaj_zapisu <> 'storno' AND NOT EXISTS "
        f"(SELECT 1 FROM {TABELA} AS c WHERE c.koryguje_id = d.id AND c.rodzaj_zapisu = 'storno')"
    )


def czynne(conn: sqlite3.Connection) -> list[WierszWpisu]:
    """Wszystkie czynne dekrety, od najstarszego id."""
    return conn.execute(_zapytanie() + " ORDER BY d.id").fetchall()


def czynny(conn: sqlite3.Connection, dekret_id: int) -> WierszWpisu | None:
    """Czynny dekret o tym id. Brak wiersza albo dekret zniesiony stornem to `None`."""
    wiersz: WierszWpisu | None = conn.execute(_zapytanie() + " AND d.id = ?", (dekret_id,)).fetchone()
    return wiersz
