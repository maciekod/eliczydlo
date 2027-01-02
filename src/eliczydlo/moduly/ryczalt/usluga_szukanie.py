"""Szukanie wiersza ewidencji ryczałtu, do którego przypina się dokument.

SQL czyta `baza_szukanie`, a kolejność liczy się tutaj.
"""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.rdzen.dane_dokumenty import CelDokumentu, SzukajWpisu, TrafienieWpisu, klucz_wyszukiwania
from eliczydlo.moduly.ryczalt import baza_szukanie
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy


def wpisy_do_dokumentu(k: Kontekst, p: SzukajWpisu) -> tuple[TrafienieWpisu, ...]:
    """Wiersze ewidencji do wskazania, najbliższe kryteriom pierwsze, obcięte do `p.limit`."""
    _sprawdz_cel(p.cel)
    trafienia = sorted(
        (_trafienie(w) for w in baza_szukanie.czynne(k.conn)), key=lambda t: klucz_wyszukiwania(p, t)
    )
    return tuple(trafienia[: p.limit])


def wpis_dokumentu(k: Kontekst, cel: CelDokumentu, wiersz_id: int) -> TrafienieWpisu | None:
    """Ten sam wiersz co w wyszukiwaniu. Brak wiersza i wiersz zniesiony stornem to `None`."""
    _sprawdz_cel(cel)
    wiersz = baza_szukanie.czynny(k.conn, wiersz_id)
    return None if wiersz is None else _trafienie(wiersz)


def _sprawdz_cel(cel: CelDokumentu) -> None:
    if cel is not CelDokumentu.RYCZALT_PRZYCHOD:
        raise ValueError(f"Wpis typu {cel.value} czyta inny krok: błąd programu.")


def _trafienie(w: baza_szukanie.WierszWpisu) -> TrafienieWpisu:
    wiersz_id, numer_dowodu, uwagi, data_uzyskania, kwota_gr = w
    return TrafienieWpisu(
        cel=CelDokumentu.RYCZALT_PRZYCHOD,
        wiersz_id=wiersz_id,
        numer=numer_dowodu,
        # Wiersz ewidencji nie ma własnego opisu, więc pokazuje uwagi, a gdy ich nie ma, pusty opis.
        opis=uwagi or "",
        dzien=date.fromisoformat(data_uzyskania),
        # Zmniejszenie zapisuje się ujemnie, a do wskazania idzie kwota bez znaku.
        kwota=abs(z_groszy(kwota_gr)),
        zaksiegowany=True,
    )
