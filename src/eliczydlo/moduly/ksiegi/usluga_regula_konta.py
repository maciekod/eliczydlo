"""Usługa reguły konta zakupu: podpowiedź konta dla dostawcy, zapis i wycofanie reguły (krok N08-1-17).

Reguła i historia tylko podpowiadają konto. Dekret zapisuje moduł faktur. Zapis i wycofanie idą przez
`silnik.transakcja` i zostają w dzienniku.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from eliczydlo.moduly.ksiegi import baza_regula_konta
from eliczydlo.moduly.ksiegi.dane_dekretacja import PrawoOdliczenia
from eliczydlo.moduly.ksiegi.dane_regula_konta import (
    DecyzjaDostawcy,
    DodajReguleKonta,
    ListaRegulKonta,
    OcenaZakupu,
    PodpowiedzKonta,
    PokazRegulyKonta,
    RegulaKonta,
    UsunReguleKonta,
)
from eliczydlo.moduly.ksiegi.usluga_konto import konto as konto_planu
from eliczydlo.silnik import dziennik
from eliczydlo.silnik.baza.chwila import chwila_utc
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.kwoty import z_groszy
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.transakcja import transakcja

KODY_ODMOW: tuple[str, ...] = (
    "ksiegi.dostawca_bez_nip",
    "ksiegi.regula_juz_jest",
    "ksiegi.proporcja_wymagana",
    # Spoza tabeli kroku: proporcja i uzasadnienie przy pełnym albo zerowym odliczeniu.
    "ksiegi.proporcja_zbedna",
    # Spoza tabeli kroku: wycofanie reguły, której nie ma albo już jest wycofana.
    "ksiegi.regula_brak",
)

_TABELA = "regula_konta_zakupu"


def reguly_konta(k: Kontekst, _: PokazRegulyKonta) -> ListaRegulKonta:
    return ListaRegulKonta(wiersze=baza_regula_konta.czynne(k.conn))


def dodaj_regule(k: Kontekst, p: DodajReguleKonta) -> RegulaKonta:
    with transakcja(k.conn):
        return _dodaj(k, p)


def usun_regule(k: Kontekst, p: UsunReguleKonta) -> RegulaKonta:
    # Reguła tylko się wycofuje. Dekrety zapisane przy niej zostają bez zmian.
    with transakcja(k.conn):
        regula = baza_regula_konta.czynna(k.conn, p.regula_id)
        if regula is None:
            raise Odmowa(
                "ksiegi.regula_brak",
                "Nie ma czynnej reguły o tym numerze.",
                "Wybierz regułę z listy.",
                pole="regula_id",
            )
        baza_regula_konta.wycofaj(k.conn, regula.id, k.zegar.teraz())
        dziennik.zapisz(k, "ksiegi.regula_konta_usun", _TABELA, regula.id, regula, None)
        return regula


def podpowiedz_konta(k: Kontekst, nip: str | None, netto: Decimal) -> PodpowiedzKonta:
    znormalizowany = _nip(nip)
    regula = baza_regula_konta.reguly_dla_nipow(k.conn, (znormalizowany,))
    decyzje = _decyzje(k, (znormalizowany,)).get(znormalizowany, ())
    reguly_nipu = next((r for r in regula if r.nip == znormalizowany), None)
    return PodpowiedzKonta(ocena=_ocena(reguly_nipu, decyzje, netto), regula=reguly_nipu, decyzje=decyzje)


def podpowiedzi_kont(k: Kontekst, nipy: tuple[str, ...]) -> tuple[tuple[str, PodpowiedzKonta], ...]:
    # Kolejność zachowuje wołający, bez powtórzeń. Ocena jest pusta, bo bez kwoty jej nie ma.
    unikalne = tuple(dict.fromkeys(_nip(nip) for nip in nipy))
    if not unikalne:
        return ()
    reguly = {r.nip: r for r in baza_regula_konta.reguly_dla_nipow(k.conn, unikalne)}
    decyzje = _decyzje(k, unikalne)
    return tuple(
        (nip, PodpowiedzKonta(ocena=None, regula=reguly.get(nip), decyzje=decyzje.get(nip, ())))
        for nip in unikalne
    )


def _dodaj(k: Kontekst, p: DodajReguleKonta) -> RegulaKonta:
    nip = _nip(p.nip)
    if baza_regula_konta.czynna_dla_nip(k.conn, nip) is not None:
        raise Odmowa("ksiegi.regula_juz_jest", "Ten dostawca ma już regułę.", "Usuń ją i dodaj nową.", pole="nip")
    proporcja, uzasadnienie = _sprawdz_odliczenie(p)
    konto = konto_planu(k, p.konto)
    nowa = baza_regula_konta.dodaj(
        k.conn,
        {
            "nip": nip,
            "konto_id": konto.id,
            "prawo_do_odliczenia": p.prawo.name,
            "proporcja": None if proporcja is None else str(proporcja),
            "uzasadnienie": uzasadnienie,
        },
        k.zegar.teraz(),
    )
    zapisana = baza_regula_konta.czynna(k.conn, nowa)
    if zapisana is None:
        # Wiersz zapisany w tej samej transakcji zawsze wraca, więc brak to błąd programu.
        raise ValueError(f"Reguła {nowa} zniknęła w tej samej transakcji.")
    dziennik.zapisz(k, "ksiegi.regula_konta_dodaj", _TABELA, nowa, None, zapisana)
    return zapisana


def _sprawdz_odliczenie(p: DodajReguleKonta) -> tuple[Decimal | None, str | None]:
    # Częściowe odliczenie wymaga proporcji między zerem a jednością oraz uzasadnienia. Pełne i zerowe nie.
    uzasadnienie = None if p.uzasadnienie is None else p.uzasadnienie.strip() or None
    if p.prawo is not PrawoOdliczenia.CZESCIOWE:
        if p.proporcja is not None or uzasadnienie is not None:
            raise Odmowa(
                "ksiegi.proporcja_zbedna",
                "Proporcja i uzasadnienie dotyczą tylko częściowego odliczenia.",
                "Usuń proporcję i uzasadnienie albo wybierz częściowe odliczenie.",
                pole="proporcja",
            )
        return None, None
    proporcja = p.proporcja
    if proporcja is None or not (Decimal(0) < proporcja < Decimal(1)) or uzasadnienie is None:
        raise Odmowa(
            "ksiegi.proporcja_wymagana",
            "Częściowe odliczenie wymaga proporcji większej od 0 i mniejszej od 1 oraz uzasadnienia.",
            "Uzupełnij oba pola.",
            pole="proporcja",
        )
    return proporcja, uzasadnienie


def _nip(nip: str | None) -> str:
    # Pusty NIP nie ma po czym szukać dostawcy, więc reguła i historia go nie obejmują.
    znormalizowany = "" if nip is None else nip.strip()
    if not znormalizowany:
        raise Odmowa(
            "ksiegi.dostawca_bez_nip",
            "Reguła konta wymaga numeru NIP dostawcy.",
            "Wybierz konto przy tej fakturze.",
            pole="nip",
        )
    return znormalizowany


def _decyzje(k: Kontekst, nipy: tuple[str, ...]) -> dict[str, tuple[DecyzjaDostawcy, ...]]:
    wiersze = baza_regula_konta.decyzje_dla_nipow(k.conn, nipy)
    grupy: dict[tuple[str, str, PrawoOdliczenia | None, Decimal | None], list[Decimal]] = {}
    for nip, konto, prawo, proporcja, netto_gr in wiersze:
        if konto is None:
            continue
        klucz = (
            nip,
            konto,
            None if prawo is None else PrawoOdliczenia[prawo],
            None if proporcja is None else Decimal(proporcja),
        )
        grupy.setdefault(klucz, []).append(z_groszy(netto_gr))
    wynik: dict[str, list[DecyzjaDostawcy]] = {}
    for (nip, konto, prawo, proporcja), netta in grupy.items():
        wynik.setdefault(nip, []).append(
            DecyzjaDostawcy(konto=konto, prawo=prawo, proporcja=proporcja, najwyzsze_netto=max(netta), ile=len(netta))
        )
    return {nip: tuple(_posortowane(lista)) for nip, lista in wynik.items()}


def _posortowane(decyzje: list[DecyzjaDostawcy]) -> Iterable[DecyzjaDostawcy]:
    return sorted(decyzje, key=lambda d: (d.konto, "" if d.prawo is None else d.prawo.name, d.proporcja or Decimal(0)))


def _ocena(regula: RegulaKonta | None, decyzje: tuple[DecyzjaDostawcy, ...], netto: Decimal) -> OcenaZakupu:
    if regula is not None:
        # Reguła z historią zgodną z nią: konto, prawo i proporcja jak w regule. Bez takiej historii trzeba sprawdzić.
        zgodna = next(
            (d for d in decyzje if d.konto == regula.konto and d.prawo is regula.prawo and d.proporcja == regula.proporcja),
            None,
        )
        if zgodna is None:
            return OcenaZakupu.SPRAWDZ
        return OcenaZakupu.GOTOWE if netto <= zgodna.najwyzsze_netto else OcenaZakupu.SPRAWDZ
    if len(decyzje) == 1 and decyzje[0].prawo is not None:
        return OcenaZakupu.GOTOWE if netto <= decyzje[0].najwyzsze_netto else OcenaZakupu.SPRAWDZ
    return OcenaZakupu.ODPOWIEDZ
