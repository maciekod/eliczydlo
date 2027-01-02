"""Reguły remanentu likwidacyjnego VAT (art. 14 ustawy o VAT). Każda reguła liczy na dzień `r.dzien`.

Obowiązek powstaje przy zaprzestaniu, rozwiązaniu spółki albo bezczynności. Zawieszenie i bezczynność krótsza niż
10 miesięcy go wyłączają. Miejsce wykazania zmienia się od 1.01.2027, więc reguły są rozdzielone na lata.
"""

from __future__ import annotations

from datetime import date

from eliczydlo.moduly.vat.dane_remanent import DaneSpisu, PowodSpisu, StawkaTowaru
from eliczydlo.moduly.vat.podstawy import (
    OD,
    OD_2027,
    VAT_14_1_PKT_1,
    VAT_14_1_PKT_2,
    VAT_14_2,
    VAT_14_3,
    VAT_14_4,
    VAT_14_5,
    VAT_14_6,
    VAT_14_8,
)
from eliczydlo.silnik.firma import Forma, StatusVat
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Brak, Gdy, Stan, Wiersz, Wybor

KODY_ODMOW: tuple[str, ...] = (
    "vat.powod_nie_dla_formy",
    "vat.brak_ostatniej_czynnosci",
    "vat.brak_odpowiedzi_o_wniosku",
    "vat.remanent_po_wniosku_ceidg",
    "vat.remanent_zwolniony",
    "vat.remanent_spolka_zoo",
)

# Stawki z danych: klucz w `vat.toml` dla każdej stawki z art. 146ef i art. 41 ust. 2a.
KLUCZE_STAWEK: tuple[tuple[StawkaTowaru, str], ...] = (
    (StawkaTowaru.PODSTAWOWA, "vat.stawka_podstawowa"),
    (StawkaTowaru.OBNIZONA, "vat.stawka_obnizona"),
    (StawkaTowaru.OBNIZONA_DRUGA, "vat.stawka_obnizona_druga"),
)

_NAZWY_STAWEK: dict[StawkaTowaru, str] = {
    StawkaTowaru.PODSTAWOWA: "stawka 23 %",
    StawkaTowaru.OBNIZONA: "stawka 8 %",
    StawkaTowaru.OBNIZONA_DRUGA: "stawka 5 %",
}

_MIEJSCE_2026 = "osobna informacja z deklaracją"
_MIEJSCE_OD_2027 = "deklaracja"
_KONIEC_2026 = date(2026, 12, 31)
_PRZEPISY_POWODU: dict[PowodSpisu, tuple[Podstawa, ...]] = {
    PowodSpisu.ROZWIAZANIE_SPOLKI: (VAT_14_1_PKT_1,),
    PowodSpisu.ZAPRZESTANIE: (VAT_14_1_PKT_2,),
    PowodSpisu.BEZCZYNNOSC: (VAT_14_3,),
}


def _odmowa_powodu() -> Odmowa:
    return Odmowa(
        kod="vat.powod_nie_dla_formy",
        komunikat="Ten powód remanentu nie pasuje do formy firmy.",
        co_dalej="Wybierz powód właściwy dla jednoosobowej działalności albo spółki.",
        pole="powod",
    )


def _bez_obowiazku(r: Rachunek, uzasadnienie: str, przepisy: tuple[Podstawa, ...]) -> Obliczenie:
    r.ustal("obowiazek", "Trzeba rozliczyć VAT od remanentu", False, uzasadnienie, przepisy)
    podatek = r.zero("podatek", "VAT od remanentu", uzasadnienie, przepisy)
    return r.wynik(podatek)


def _rozlicz(r: Rachunek, d: DaneSpisu, dzien: date, miejsce: str) -> Obliczenie:
    # Obowiązek podatkowy powstaje w dniu opodatkowania, a od niego liczy się stawka i termin (ust. 6).
    przepisy = _PRZEPISY_POWODU[d.powod]
    r.ustal("obowiazek", "Trzeba rozliczyć VAT od remanentu", True, "Towary ze spisu podlegają opodatkowaniu.", przepisy)
    r.ustal(
        "dzien_opodatkowania", "Dzień opodatkowania", dzien,
        "Obowiązek podatkowy powstaje w tym dniu.", (VAT_14_6,),
    )
    podstawy: list[Kwota] = []
    podatki: list[Kwota] = []
    wyniki: list[Kwota] = []
    for stawka, klucz_stawki in KLUCZE_STAWEK:
        pozycje = tuple(p for p in d.pozycje if p.stawka is stawka and p.bylo_odliczenie)
        if not pozycje:
            continue
        nazwa = _NAZWY_STAWEK[stawka]
        wartosci = tuple(
            r.dana(f"pozycja.{p.id}", f"Wartość pozycji {p.id}", p.wartosc_na_dzien_spisu, Jednostka.ZL)
            for p in pozycje
        )
        suma = r.suma(f"wartosc.{stawka.name}", f"Wartość towarów, {nazwa}", *wartosci, przepisy=(VAT_14_8,))
        podstawa = r.zaokraglij(
            f"podstawa.{stawka.name}", f"Podstawa, {nazwa}", suma, Zaokraglenie.ZLOTY_OD_50_GR, (VAT_14_8,)
        )
        stawka_kwota = r.przepis(klucz_stawki, dzien, jako=f"stawka.{stawka.name}")
        surowy = r.iloczyn(
            f"podatek_surowy.{stawka.name}",
            f"Podatek przed zaokrągleniem, {nazwa}",
            podstawa,
            stawka_kwota,
            przepisy=(VAT_14_5,),
        )
        podatek = r.zaokraglij(
            f"podatek.{stawka.name}", f"Podatek, {nazwa}", surowy, Zaokraglenie.ZLOTY_OD_50_GR, (VAT_14_5,)
        )
        podstawy.append(podstawa)
        podatki.append(podatek)
        wyniki.extend((podstawa, podatek))
    if podstawy:
        podstawa_razem = r.suma("podstawa", "Wartość towarów do opodatkowania", *podstawy, przepisy=(VAT_14_8,))
        podatek_razem = r.suma("podatek", "VAT od remanentu", *podatki, przepisy=(VAT_14_5,))
    else:
        # Towar bez prawa do odliczenia nie podlega opodatkowaniu, więc podatek jest zerem, a obowiązek zostaje.
        uzasadnienie = "Żadna pozycja nie miała prawa do odliczenia VAT."
        podstawa_razem = r.zero("podstawa", "Wartość towarów do opodatkowania", uzasadnienie, (VAT_14_4,))
        podatek_razem = r.zero("podatek", "VAT od remanentu", uzasadnienie, (VAT_14_4,))
    r.termin("vat.remanent_zwolnienie_dostawy", dzien)
    r.ustal("miejsce_wykazania", "Gdzie wykazać podatek", miejsce, "Miejsce wykazania zależy od roku.", (VAT_14_5,))
    return r.wynik(podatek_razem, podstawa_razem, *wyniki)


def _bezczynnosc(r: Rachunek, d: DaneSpisu, miejsce: str) -> Obliczenie:
    przepisy = (VAT_14_3,)
    if d.zawieszona:
        # Zawieszenie działalności wyłącza obowiązek z bezczynności (ust. 3 zdanie drugie).
        return _bez_obowiazku(r, "Działalność jest zawieszona, więc bezczynność nie rodzi obowiązku.", przepisy)
    if d.ostatnia_czynnosc is None:
        raise Odmowa(
            kod="vat.brak_ostatniej_czynnosci",
            komunikat="Brakuje dnia ostatniej sprzedaży.",
            co_dalej="Wpisz dzień ostatniej sprzedaży opodatkowanej.",
            pole="ostatnia_czynnosc",
        )
    ile = r.przepis("vat.remanent_bezczynnosc")
    prog = r.przesun("prog_bezczynnosci", "Koniec bezczynności z 10 miesiącami", d.ostatnia_czynnosc, ile, przepisy)
    trwa = r.porownaj_dni(
        "bezczynnosc_trwa", "Bezczynność trwa co najmniej 10 miesięcy", r.dzien, Relacja.NIE_MNIEJSZE, prog, przepisy
    )
    if not trwa:
        return _bez_obowiazku(r, "Bezczynność nie trwa jeszcze 10 miesięcy.", przepisy)
    # Bezczynność liczy opodatkowanie od dnia progu, a nie od dnia badania (ust. 3 i 6).
    return _rozlicz(r, d, prog, miejsce)


def _jdg(r: Rachunek, d: DaneSpisu, miejsce: str, sprawdz_wniosek: bool) -> Obliczenie:
    if d.powod is PowodSpisu.ROZWIAZANIE_SPOLKI:
        raise _odmowa_powodu()
    if d.powod is PowodSpisu.BEZCZYNNOSC:
        return _bezczynnosc(r, d, miejsce)
    if sprawdz_wniosek:
        # Od 1.01.2027 wniosek do CEIDG znosi obowiązek zgłoszenia zaprzestania, więc program pyta o niego wprost.
        if d.wniosek_ceidg is None:
            raise Odmowa(
                kod="vat.brak_odpowiedzi_o_wniosku",
                komunikat="Nie wiadomo, czy złożono wniosek o wykreślenie firmy z rejestru.",
                co_dalej="Zaznacz, czy wniosek do CEIDG albo KRS jest złożony.",
                pole="wniosek_ceidg",
            )
        if d.wniosek_ceidg:
            raise Odmowa(
                kod="vat.remanent_po_wniosku_ceidg",
                komunikat="Program nie rozstrzyga VAT od remanentu, gdy wykreślenie firmy zgłoszono w CEIDG.",
                co_dalej="Zapytaj urząd skarbowy albo księgową, czy rozliczyć VAT od remanentu.",
                pole="wniosek_ceidg",
            )
    return _rozlicz(r, d, r.dzien, miejsce)


def _spolka(r: Rachunek, d: DaneSpisu, miejsce: str) -> Obliczenie:
    # Spółka cywilna rozlicza remanent tylko przy rozwiązaniu, bo zaprzestanie dotyczy osób fizycznych.
    if d.powod is not PowodSpisu.ROZWIAZANIE_SPOLKI:
        raise _odmowa_powodu()
    return _rozlicz(r, d, r.dzien, miejsce)


def remanent_jdg_2026(r: Rachunek, d: DaneSpisu) -> Obliczenie:
    return _jdg(r, d, _MIEJSCE_2026, sprawdz_wniosek=False)


def remanent_jdg(r: Rachunek, d: DaneSpisu) -> Obliczenie:
    return _jdg(r, d, _MIEJSCE_OD_2027, sprawdz_wniosek=True)


def remanent_spolki_cywilnej_2026(r: Rachunek, d: DaneSpisu) -> Obliczenie:
    return _spolka(r, d, _MIEJSCE_2026)


def remanent_spolki_cywilnej(r: Rachunek, d: DaneSpisu) -> Obliczenie:
    return _spolka(r, d, _MIEJSCE_OD_2027)


_BRAK_SPOLKA_ZOO = Brak(
    gdy=Gdy(forma=(Forma.SPOLKA_ZOO,), vat=(StatusVat.CZYNNY,)),
    stan=Stan.NIE_DOTYCZY,
    kod="vat.remanent_spolka_zoo",
    komunikat="Spółka z o.o. nie rozlicza VAT od remanentu likwidacyjnego.",
    co_dalej="Sprzedaż majątku w likwidacji rozlicz zwykłymi fakturami.",
    okno=Okno(OD, None),
    przepisy=(VAT_14_1_PKT_1,),
)

_BRAK_ZWOLNIONY = Brak(
    gdy=Gdy(vat=(StatusVat.ZWOLNIONY,)),
    stan=Stan.NIE_DOTYCZY,
    kod="vat.remanent_zwolniony",
    komunikat="Firma zwolniona z VAT nie rozlicza VAT od remanentu likwidacyjnego.",
    co_dalej="Sporządź remanent do podatku dochodowego.",
    okno=Okno(OD, None),
    przepisy=(VAT_14_2,),
)

WYBOR_REMANENT = Wybor(
    klucz="vat.remanent_likwidacyjny",
    od=OD,
    wiersze=(
        Wiersz(gdy=Gdy(forma=(Forma.JDG,), vat=(StatusVat.CZYNNY,)), regula=remanent_jdg_2026, okno=Okno(OD, _KONIEC_2026)),
        Wiersz(gdy=Gdy(forma=(Forma.JDG,), vat=(StatusVat.CZYNNY,)), regula=remanent_jdg, okno=Okno(OD_2027, None)),
        Wiersz(
            gdy=Gdy(forma=(Forma.SPOLKA_CYWILNA,), vat=(StatusVat.CZYNNY,)),
            regula=remanent_spolki_cywilnej_2026,
            okno=Okno(OD, _KONIEC_2026),
        ),
        Wiersz(
            gdy=Gdy(forma=(Forma.SPOLKA_CYWILNA,), vat=(StatusVat.CZYNNY,)),
            regula=remanent_spolki_cywilnej,
            okno=Okno(OD_2027, None),
        ),
        _BRAK_SPOLKA_ZOO,
        _BRAK_ZWOLNIONY,
    ),
)

WYBORY: tuple[Wybor[DaneSpisu], ...] = (WYBOR_REMANENT,)
