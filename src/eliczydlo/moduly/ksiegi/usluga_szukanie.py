"""Szukanie dekretu, do którego przypina się dokument. SQL czyta `baza_szukanie`, a kolejność liczy się tutaj."""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.ksiegi import baza_szukanie
from eliczydlo.moduly.rdzen.dane_dokumenty import CelDokumentu, SzukajWpisu, TrafienieWpisu, klucz_wyszukiwania
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy


def wpisy_do_dokumentu(k: Kontekst, p: SzukajWpisu) -> tuple[TrafienieWpisu, ...]:
    """Dekrety do wskazania, najbliższe kryteriom pierwsze, obcięte do `p.limit`."""
    _sprawdz_cel(p.cel)
    trafienia = sorted(
        (_trafienie(w) for w in baza_szukanie.czynne(k.conn)), key=lambda t: klucz_wyszukiwania(p, t)
    )
    return tuple(trafienia[: p.limit])


def wpis_dokumentu(k: Kontekst, cel: CelDokumentu, wiersz_id: int) -> TrafienieWpisu | None:
    """Ten sam dekret co w wyszukiwaniu. Brak dekretu i dekret zniesiony stornem to `None`."""
    _sprawdz_cel(cel)
    wiersz = baza_szukanie.czynny(k.conn, wiersz_id)
    return None if wiersz is None else _trafienie(wiersz)


def _sprawdz_cel(cel: CelDokumentu) -> None:
    if cel is not CelDokumentu.DEKRET:
        raise ValueError(f"Wpis typu {cel.value} czyta inny krok: błąd programu.")


def _trafienie(w: baza_szukanie.WierszWpisu) -> TrafienieWpisu:
    wpis_id, numer_dowodu, opis, data_operacji, wn_gr = w
    return TrafienieWpisu(
        cel=CelDokumentu.DEKRET,
        wiersz_id=wpis_id,
        numer=numer_dowodu or "",
        opis=opis,
        dzien=date.fromisoformat(data_operacji),
        # Kwotą dekretu jest suma strony Wn, bo Wn i Ma są sobie równe przy zatwierdzeniu.
        kwota=z_groszy(wn_gr),
        zaksiegowany=True,
    )
