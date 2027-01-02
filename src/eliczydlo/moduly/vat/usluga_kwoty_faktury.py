"""Usługa kwot na fakturze: mapuje formularz na regułę, liczy netto, podatek i brutto oraz listę stawek. Nic nie zapisuje.

Formularz daje kody stawek i walutę jako napisy, reguła dostaje enumy. Odmowy waluty i kodu stawki zgłasza ta usługa,
zanim reguła się uruchomi.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from eliczydlo.moduly.vat.dane_faktura import (
    DaneKwotFaktury,
    DaneRachunkuFaktury,
    KwotaPozycji,
    KwotaStawki,
    KwotyFaktury,
    PozycjaRachunku,
    StawkaFaktury,
    WalutaFaktury,
)
from eliczydlo.moduly.vat.podstawy_faktura import VAT_106E_1_12, VAT_106E_11
from eliczydlo.moduly.vat.reguly_kwoty_faktury import KLUCZE_STAWEK, KODY_STAWEK, KWOTY_FAKTURY
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.licz import policz
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.slad import Obliczenie

KODY_ODMOW: tuple[str, ...] = (
    "vat.faktura_waluta",
    "vat.faktura_stawka_nieznana",
)

# Kody z tabeli stawek: tylko te mają nazwę liczoną z danych, w kolejności list wyboru.
_KODY_Z_TABELI: tuple[tuple[str, StawkaFaktury], ...] = (
    ("23", StawkaFaktury.PODSTAWOWA),
    ("8", StawkaFaktury.OBNIZONA),
    ("5", StawkaFaktury.OBNIZONA_DRUGA),
)
# Pozostałe kody mają nazwę stałą z planu.
_NAZWY_STALE: dict[StawkaFaktury, str] = {
    StawkaFaktury.ZERO_KRAJ: "0 %",
    StawkaFaktury.WDT: "0 %",
    StawkaFaktury.EKSPORT: "0 %",
    StawkaFaktury.ZWOLNIONA: "zwolnione",
    StawkaFaktury.NP_I: "poza Polską",
    StawkaFaktury.NP_II: "usługa dla firmy z UE",
    StawkaFaktury.ODWROTNE: "odwrotne obciążenie",
    StawkaFaktury.OSS: "stawka państwa nabywcy",
}
_KOD_NA_STAWKE: dict[str, StawkaFaktury] = {kod: stawka for stawka, kod in KODY_STAWEK.items()}


def _procent(ulamek: Decimal) -> str:
    # 0,23 daje „23 %”, bez zer na końcu.
    return f"{(ulamek * 100).normalize():f} %"


def kody_stawek(k: Kontekst, dzien: date) -> tuple[tuple[str, str], ...]:
    # Lista wyboru: kody z tabeli z nazwą z danych na dzień, potem stałe nazwy w kolejności StawkaFaktury.
    z_tabeli = tuple(
        (kod, _procent(k.przepisy.wartosc(KLUCZE_STAWEK[stawka], dzien).wartosc)) for kod, stawka in _KODY_Z_TABELI
    )
    stale = tuple((KODY_STAWEK[stawka], nazwa) for stawka, nazwa in _NAZWY_STALE.items())
    return z_tabeli + stale


def _waluta(kod: str) -> WalutaFaktury:
    # PLN i EUR mają osobne jednostki, inne trzy wielkie litery to waluta obca w INNA. Reszta to błąd formularza.
    if kod == "PLN":
        return WalutaFaktury.PLN
    if kod == "EUR":
        return WalutaFaktury.EUR
    if len(kod) == 3 and kod.isascii() and kod.isalpha() and kod.isupper():
        return WalutaFaktury.INNA
    raise Odmowa(
        "vat.faktura_waluta",
        "Program nie zna tej waluty.",
        "Wpisz trzyliterowy kod waluty, np. USD.",
        pole="waluta",
        przepisy=(VAT_106E_11,),
    )


def _stawka_z_kodu(kod: str, i: int) -> StawkaFaktury:
    stawka = _KOD_NA_STAWKE.get(kod)
    if stawka is None:
        raise Odmowa(
            "vat.faktura_stawka_nieznana",
            "Program nie zna tej stawki VAT.",
            "Wybierz stawkę z listy.",
            pole=f"pozycje.{i}.stawka_kod",
            przepisy=(VAT_106E_1_12,),
        )
    return stawka


def rachunek_z_formularza(d: DaneKwotFaktury) -> DaneRachunkuFaktury:
    waluta = _waluta(d.waluta)
    pozycje = tuple(
        PozycjaRachunku(
            stawka=_stawka_z_kodu(p.stawka_kod, i),
            cena=p.cena,
            ilosc=p.ilosc,
            opust=p.opust,
            # Formularz podaje procenty, reguła liczy na ułamku.
            stawka_oss=None if p.stawka_oss is None else p.stawka_oss / 100,
        )
        for i, p in enumerate(d.pozycje)
    )
    return DaneRachunkuFaktury(
        dzien_czynnosci=d.dzien_czynnosci,
        metoda=d.metoda,
        sumowanie=d.sumowanie,
        waluta=waluta,
        pozycje=pozycje,
    )


def _grupy_oss(polecenie: DaneRachunkuFaktury) -> tuple[str, ...]:
    # Nazwy grup OSS w kolejności pierwszego wystąpienia stawki, tak jak w regule (oss_0, oss_1, ...).
    stawki: list[Decimal] = []
    for poz in polecenie.pozycje:
        if poz.stawka is StawkaFaktury.OSS and poz.stawka_oss is not None and poz.stawka_oss not in stawki:
            stawki.append(poz.stawka_oss)
    return tuple(f"oss_{n}" for n in range(len(stawki)))


def _nazwy_grup(polecenie: DaneRachunkuFaktury) -> tuple[tuple[str, str], ...]:
    # Kod wyniku i nazwa grupy w śladzie. Wszystkie grupy OSS dają jeden element o kodzie OSS (P_13_5 jest jedno).
    wynik: list[tuple[str, str]] = []
    for poz in polecenie.pozycje:
        if poz.stawka is StawkaFaktury.OSS:
            continue
        kod = KODY_STAWEK[poz.stawka]
        if not any(k == kod for k, _ in wynik):
            wynik.append((kod, poz.stawka.name.lower()))
    if any(poz.stawka is StawkaFaktury.OSS for poz in polecenie.pozycje):
        wynik.append((KODY_STAWEK[StawkaFaktury.OSS], "oss"))
    return tuple(wynik)


def _suma_grup(o: Obliczenie, polecenie: DaneRachunkuFaktury, grupa: str, kolumna: str) -> Decimal:
    # Grupa OSS to suma wszystkich grup oss_n, bo na fakturze jest jedna kwota dla państwa nabywcy.
    if grupa == "oss":
        klucze = [f"{kolumna}.{nazwa}" for nazwa in _grupy_oss(polecenie)]
    else:
        klucze = [f"{kolumna}.{grupa}"]
    return sum((o.kwota(klucz).wartosc for klucz in klucze), Decimal(0))


def _stawka_ulamek(k: Kontekst, polecenie: DaneRachunkuFaktury, grupa: str) -> Decimal | None:
    # Ułamek stawki z tabeli. OSS zwraca None, bo jego stawki są różne co do państwa (przy jednej wartości jest ona podana).
    if grupa == "oss":
        stawki = {poz.stawka_oss for poz in polecenie.pozycje if poz.stawka is StawkaFaktury.OSS}
        return next(iter(stawki)) if len(stawki) == 1 else None
    stawka = next(p.stawka for p in polecenie.pozycje if p.stawka.name.lower() == grupa)
    klucz = KLUCZE_STAWEK.get(stawka)
    if klucz is None:
        return None
    return k.przepisy.wartosc(klucz, polecenie.dzien_czynnosci).wartosc


def kwoty_faktury(k: Kontekst, polecenie: DaneRachunkuFaktury) -> KwotyFaktury:
    o = policz(
        KWOTY_FAKTURY,
        polecenie,
        cechy=k.firma.na_dzien(polecenie.dzien_czynnosci),
        na_dzien=polecenie.dzien_czynnosci,
        przepisy=k.przepisy,
    )
    pozycje = tuple(
        KwotaPozycji(
            netto=o.kwota(f"netto_pozycji.{i}").wartosc,
            podatek=o.kwota(f"podatek_pozycji.{i}").wartosc,
            brutto=o.kwota(f"brutto_pozycji.{i}").wartosc,
        )
        for i in range(len(polecenie.pozycje))
    )
    stawki = tuple(
        KwotaStawki(
            stawka_kod=kod,
            stawka=_stawka_ulamek(k, polecenie, grupa),
            netto=_suma_grup(o, polecenie, grupa, "netto"),
            podatek=_suma_grup(o, polecenie, grupa, "podatek"),
            brutto=_suma_grup(o, polecenie, grupa, "brutto"),
        )
        for kod, grupa in _nazwy_grup(polecenie)
    )
    return KwotyFaktury(
        pozycje=pozycje,
        stawki=stawki,
        netto=o.kwota("netto").wartosc,
        podatek=o.kwota("podatek").wartosc,
        brutto=o.kwota("brutto").wartosc,
        obliczenie=o,
    )
