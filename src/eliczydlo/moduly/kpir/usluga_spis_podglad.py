"""Podgląd spisu z VAT przy likwidacji, sprawa spisu miesięcznego i zapis ustawienia. Bez zapisu spisu."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.kpir import usluga_dochod, usluga_ksiega, usluga_spis
from eliczydlo.moduly.kpir.dane_spis import RodzajSpisu, Spis, ZapiszSpis
from eliczydlo.moduly.kpir.dane_spis_podglad import (
    PodgladSpisuPelny,
    PytanieVatLikwidacji,
    UstawSpisCoMiesiac,
)
from eliczydlo.moduly.rdzen import usluga_zapisy as rdzen_zapisy
from eliczydlo.moduly.vat import usluga_remanent as vat_remanent
from eliczydlo.moduly.vat.dane_remanent import RozliczRemanent, StawkaPozycji, StawkaTowaru
from eliczydlo.moduly.vat.reguly_remanent import KLUCZE_STAWEK
from eliczydlo.silnik.firma import Ksiega, StatusVat
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa, OpisOdmowy
from eliczydlo.silnik.okres import Okres
from eliczydlo.silnik.zobowiazanie import Sprawa

KODY_ODMOW: tuple[str, ...] = (
    "kpir.pozycja_vat_nieznana",
    "kpir.vat_likwidacji_brak",
)

KLUCZ_SPISU_MIESIECZNEGO = "kpir.spis_co_miesiac"
_TAK = "tak"
_NIE = "nie"
# Spis miesięczny nie odnosi się do grudnia: tam obowiązuje spis końca roku.
_GRUDZIEN = 12
_SKUTEK_BEZ_VAT = "Moduł KPiR nie liczy VAT od tego spisu."
_NAZWY_MIESIECY = (
    "styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
    "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień",
)


def _poprzedni_i_roznica(k: Kontekst, p: ZapiszSpis, wartosc: Decimal) -> tuple[Spis | None, Decimal | None]:
    # Spis otwierający rok nie ma poprzednika ani różnicy, bo nie rozlicza żadnego okresu.
    if p.rodzaj in usluga_spis.OTWIERAJACE:
        return None, None
    wczesniejsze = [spis for spis in usluga_spis.spisy_roku(k, p.dzien.year) if spis.dzien <= p.dzien]
    poprzedni = wczesniejsze[-1] if wczesniejsze else None
    okres = Okres(date(p.dzien.year, p.dzien.month, 1), p.dzien)
    niezapisany = Spis(id=0, dzien=p.dzien, rodzaj=p.rodzaj, wartosc=wartosc)
    roznica = usluga_dochod.roznica_spisow_z_podgladem(k, okres, niezapisany)
    return poprzedni, roznica


def _stawka(k: Kontekst, dzien: date, stawka_vat: Decimal | None) -> StawkaTowaru | None:
    # Stawka ze spisu musi być dokładnie jedną z trzech stawek z dnia rozliczenia. Inna albo pusta to brak stawki.
    if stawka_vat is None:
        return None
    for stawka, klucz in KLUCZE_STAWEK:
        if k.przepisy.wartosc(klucz, dzien).wartosc == stawka_vat:
            return stawka
    return None


def _rozlicz(k: Kontekst, p: ZapiszSpis, pytanie: PytanieVatLikwidacji) -> RozliczRemanent:
    stawki: list[StawkaPozycji] = []
    for poz in pytanie.pozycje:
        if not 0 <= poz.numer < len(p.pozycje):
            raise Odmowa(
                "kpir.pozycja_vat_nieznana",
                "Nie ma pozycji o tym numerze.",
                "Wybierz pozycję ze spisu.",
                pole=f"vat.pozycje.{poz.numer}.numer",
            )
        skladnik = p.pozycje[poz.numer]
        stawki.append(
            StawkaPozycji(
                pozycja_id=poz.numer,
                nazwa=skladnik.nazwa,
                stawka=_stawka(k, p.dzien, skladnik.stawka_vat),
                bylo_odliczenie=poz.bylo_odliczenie,
                wartosc_na_dzien_spisu=poz.wartosc_na_dzien_spisu,
            )
        )
    return RozliczRemanent(
        spis_id=None,
        powod=pytanie.powod,
        dzien=p.dzien,
        wniosek_ceidg=pytanie.wniosek_ceidg,
        ostatnia_czynnosc=pytanie.ostatnia_czynnosc,
        stawki=tuple(stawki),
    )


def _vat(k: Kontekst, p: ZapiszSpis, pytanie: PytanieVatLikwidacji | None) -> tuple[Decimal | None, OpisOdmowy | None]:
    # VAT liczy się tylko przy likwidacji firmy czynnej na VAT. Firma bez VAT nie ma wiersza, więc nie ma kwoty ani powodu.
    if p.rodzaj is not RodzajSpisu.LIKWIDACJA or k.firma.na_dzien(p.dzien).vat is not StatusVat.CZYNNY:
        return None, None
    if pytanie is None:
        raise Odmowa(
            "kpir.vat_likwidacji_brak",
            "Przy likwidacji firmy z VAT trzeba odpowiedzieć na pytania o VAT.",
            "Odpowiedz na pytania o VAT.",
            pole="vat",
        )
    rozliczenie = _rozlicz(k, p, pytanie)
    try:
        podglad = vat_remanent.podglad_rozlicz_remanent(k, rozliczenie)
    except Odmowa as odmowa:
        # Odmowa reguły VAT nie blokuje spisu, więc wraca jako powód zamiast kwoty (U15-5).
        return None, OpisOdmowy(
            kod=odmowa.kod,
            komunikat=odmowa.komunikat,
            co_dalej=odmowa.co_dalej,
            pole=odmowa.pole,
            przepisy=odmowa.przepisy,
        )
    return podglad.podatek, None


def podglad_spisu(k: Kontekst, p: ZapiszSpis, vat: PytanieVatLikwidacji | None) -> PodgladSpisuPelny:
    """Podgląd zapisu spisu: wartość, różnica z poprzednim spisem i VAT przy likwidacji. Nic nie zapisuje."""
    podstawa = usluga_spis.podglad_spisu(k, p)
    poprzedni, roznica = _poprzedni_i_roznica(k, p, podstawa.wartosc)
    kwota, powod = _vat(k, p, vat)
    skutki = podstawa.skutki
    if kwota is not None or powod is not None:
        # Stary opis braku VAT przestaje być prawdą, gdy ten podgląd liczy VAT.
        skutki = tuple(skutek for skutek in skutki if skutek != _SKUTEK_BEZ_VAT)
    return PodgladSpisuPelny(
        podstawa=podstawa,
        poprzedni=poprzedni,
        roznica=roznica,
        vat_od_towarow=kwota,
        powod_braku_vat=powod,
        skutki=skutki,
    )


def sprawy(k: Kontekst) -> tuple[Sprawa, ...]:
    """Zakończone miesiące z ustawieniem spisu co miesiąc, bez spisu i bez zamknięcia. Grudzień pomija się."""
    dzis = k.zegar.dzis()
    wynik: list[Sprawa] = []
    for rok in (dzis.year - 1, dzis.year):
        for miesiac in range(1, _GRUDZIEN):
            okres = Okres.miesiac(rok, miesiac)
            # Miesiąc, który się jeszcze nie skończył, nie ma spisu do zapisania, ale kolejne zakończone miesiące już tak.
            if okres.do >= dzis:
                continue
            if rdzen_zapisy.ustawienie_na(k, KLUCZ_SPISU_MIESIECZNEGO, okres.do) != _TAK:
                continue
            if any(spis.dzien.year == rok and spis.dzien.month == miesiac for spis in usluga_spis.spisy_roku(k, rok)):
                continue
            if usluga_ksiega.miesiac_zamkniety(k, okres):
                continue
            if k.firma.na_dzien(okres.do).ksiega is not Ksiega.KPIR:
                continue
            klucz_miesiaca = f"{rok}-{miesiac:02d}"
            wynik.append(
                Sprawa(
                    klucz=f"kpir.spis_miesieczny:{klucz_miesiaca}",
                    nazwa=f"Zapisz spis z natury za {_NAZWY_MIESIECY[miesiac - 1]} {rok}",
                    opis="Masz ustawiony spis co miesiąc.",
                    operacja="kpir.zapisz_spis",
                    encja_id=klucz_miesiaca,
                    pilne=False,
                )
            )
    return tuple(wynik)


def ustaw_spis_co_miesiac(k: Kontekst, p: UstawSpisCoMiesiac) -> None:
    """Zapisuje ustawienie spisu co miesiąc od dnia. Brak wiersza znaczy „nie”, więc zapis „nie” też idzie do bazy."""
    rdzen_zapisy.zmien_ustawienie(k, KLUCZ_SPISU_MIESIECZNEGO, _TAK if p.co_miesiac else _NIE, p.od)
