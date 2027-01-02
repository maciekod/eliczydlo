"""Przykłady operacji modułu zus dla wspólnego testu wejść.

Operacje ZUS tylko liczą przepisy i zwracają ślad obliczenia, którego nie da się porównać z wynikiem w przykładzie.
Dlatego każdy przykład ma kod odmowy, a wynik sprawdza test reguły. Firma JDG z przykładów nie ma wiersza w bazie,
a żadna z tych operacji go nie czyta, więc przykłady nie przygotowują stanu.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from eliczydlo.moduly.rdzen.dane_osoby import Adres, Rola, ZapiszOsobe
from eliczydlo.moduly.rdzen.usluga_osoby import zapisz_osobe
from eliczydlo.moduly.zus import usluga_kartoteka
from eliczydlo.moduly.zus.dane_kartoteka import RodzajWspolnika, WynikZapisu, ZapiszOkresWspolnika, ZmianaPodstawy
from eliczydlo.silnik import potwierdzenie
from eliczydlo.silnik.kontekst import Kontekst
from tests.operacje.przyklad import PrzykladOperacji


def _bez_stanu(k: Kontekst) -> None:
    """Operacja liczy tylko z przepisów, więc przykład nie przygotowuje stanu firmy."""


_BRAK_ADRESU = Adres(None, None, None, None, None, None, None, None)


def _wlasciciel(k: Kontekst) -> None:
    """Właściciel JDG z id 1, którego zmiana etapu składek ma dane właśnie z niego."""
    zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie="Jan",
            nazwisko="Testowy",
            pesel="85030700009",
            data_urodzenia=None,
            kobieta=False,
            nip="5260250274",
            rola=Rola.WLASCICIEL,
            adres=_BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _wspolnik_anna(k: Kontekst) -> None:
    """Wspólnik spółki z id 1, którego okresy wspólnika biorą operacje kroku 9."""
    zapisz_osobe(
        k,
        ZapiszOsobe(
            id=None,
            imie="Anna",
            nazwisko="Testowa",
            pesel="85030700009",
            data_urodzenia=None,
            kobieta=True,
            nip="5260250274",
            rola=Rola.WSPOLNIK,
            adres=_BRAK_ADRESU,
            kod_urzedu_skarbowego=None,
        ),
    )


def _wspolnik_z_okresem(k: Kontekst) -> None:
    """Wspólnik z okresem od 16.04.2026, żeby odmowa tytułu dotyczyła zakresu okresu."""
    _wspolnik_anna(k)
    p = ZapiszOkresWspolnika(
        id=None,
        osoba_id=1,
        rodzaj=RodzajWspolnika.SPOLKA_OSOBOWA,
        kod_tytulu="0510",
        od=date(2026, 4, 16),
        do=None,
        trwa=True,
        zgloszono=None,
        chorobowa=False,
        wniosek_er=False,
        zmiana_podstawy=ZmianaPodstawy.BEZ_ZMIAN,
        podstawa_deklarowana=None,
    )
    podglad = usluga_kartoteka.podglad_zapisz_okres_wspolnika(k, p)
    usluga_kartoteka.zapisz_okres_wspolnika(replace(k, potwierdzony_podglad=potwierdzenie.skrot(podglad)), p)


PRZYKLADY: tuple[PrzykladOperacji, ...] = (
    PrzykladOperacji(
        klucz="zus.korekta_sprawdz",
        opis="Deklarowana podstawa obniżona za ten sam miesiąc: odmowa, korekty nie da się tak zrobić.",
        przygotuj=_bez_stanu,
        teksty=(
            ("przyczyna", "WLASNA"),
            ("dzien", "2026-12-31"),
            ("podstawa_deklarowana", "nie"),
            ("obnizenie_deklarowanej", "tak"),
            ("tylko_deklaracja", "nie"),
        ),
        wynik=None,
        kod_odmowy="zus.deklarowana_bez_korekty",
    ),
    PrzykladOperacji(
        klucz="zus.przedawnienie_pokaz",
        opis="Dwa zawieszenia biegu nachodzą na siebie w czerwcu: odmowa, okresy nie są łączone po cichu.",
        przygotuj=_bez_stanu,
        teksty=(
            ("rodzaj", "SKLADKI"),
            ("dzien_odniesienia", "2026-02-20"),
            ("na_dzien", "2026-12-31"),
            ("zawieszenia.0.od", "2026-03-01"),
            ("zawieszenia.0.do", "2026-06-30"),
            ("zawieszenia.1.od", "2026-06-01"),
            ("zawieszenia.1.do", "2026-09-30"),
            ("zabezpieczona", "nie"),
        ),
        wynik=None,
        kod_odmowy="zus.zawieszenia_nakladaja_sie",
    ),
    PrzykladOperacji(
        klucz="zus.zwrot_pokaz",
        opis="Składki opłacone w maju 2024, a pytanie o 2030 rok: prawo do zwrotu już się przedawniło, więc odmowa.",
        przygotuj=_bez_stanu,
        teksty=(
            ("oplacono", "2024-05-10"),
            ("zawieszenia.0.od", "2024-01-01"),
            ("zawieszenia.0.do", "2024-02-29"),
            ("na_dzien", "2030-01-01"),
        ),
        wynik=None,
        kod_odmowy="zus.zwrot_przedawniony",
    ),
    PrzykladOperacji(
        klucz="zus.reczna_zapisz",
        opis="Kwota za miesiąc wpisana i dla osoby, i dla wspólnika: odmowa, wpis ma jednego adresata.",
        przygotuj=_bez_stanu,
        teksty=(
            ("osoba_id", "1"),
            ("wspolnik_id", "2"),
            ("miesiac", "2026-06"),
            ("rodzaj", "SPOLECZNE"),
            ("kwota", "100.00"),
        ),
        wynik=None,
        kod_odmowy="zus.reczna_czyja",
    ),
    PrzykladOperacji(
        klucz="zus.reczna_zapisz",
        opis="Fundusz Pracy i FGŚP wpisany ręcznie: odmowa, te składki nie wpisują się ręcznie.",
        przygotuj=_bez_stanu,
        teksty=(
            ("osoba_id", "1"),
            ("miesiac", "2026-06"),
            ("rodzaj", "FP_FS"),
            ("kwota", "100.00"),
        ),
        wynik=None,
        kod_odmowy="zus.reczna_fp_fs",
    ),
    PrzykladOperacji(
        klucz="zus.reczna_cofnij",
        opis="Cofnięcie wpisu bez powodu: odmowa, wpis zostaje w historii tylko z powodem.",
        przygotuj=_bez_stanu,
        teksty=(("id", "1"), ("powod", " ")),
        wynik=None,
        kod_odmowy="zus.reczna_powod_brak",
    ),
    PrzykladOperacji(
        klucz="zus.wspolnik_zapisz",
        opis="Okres wspólnika bez końca i bez wykreślenia: odmowa, trzeba wybrać jedno z tych dwóch.",
        przygotuj=_wspolnik_anna,
        teksty=(
            ("osoba_id", "1"),
            ("rodzaj", "SPOLKA_OSOBOWA"),
            ("od", "2026-04-16"),
            ("trwa", "nie"),
            ("zmiana_podstawy", "BEZ_ZMIAN"),
        ),
        wynik=None,
        kod_odmowy="zus.wspolnik_koniec_okresu",
    ),
    PrzykladOperacji(
        klucz="zus.wspolnik_tytul",
        opis="Tytuł od 1.03.2026 przy okresie od 16.04.2026: odmowa, tytuł zaczyna się w okresie.",
        przygotuj=_wspolnik_z_okresem,
        teksty=(("okres_wspolnika_id", "1"), ("od", "2026-03-01"), ("tytul", "WSPOLNIK")),
        wynik=None,
        kod_odmowy="zus.tytul_poza_okresem",
    ),
    PrzykladOperacji(
        klucz="zus.wspolnik_decyzja_cofnij",
        opis="Cofnięcie decyzji bez powodu: odmowa, cofnięcie zostaje opisane powodem.",
        przygotuj=_bez_stanu,
        teksty=(("tabela", "CHOROBOWA"), ("wiersz_id", "1"), ("powod", " ")),
        wynik=None,
        kod_odmowy="zus.brak_powodu",
    ),
    PrzykladOperacji(
        klucz="zus.okno_wycofaj",
        opis="Wycofanie okresu wspólnika bez powodu: odmowa, powód jest wymagany.",
        przygotuj=_bez_stanu,
        teksty=(("tabela", "OKRES_WSPOLNIKA"), ("wiersz_id", "1"), ("powod", " ")),
        wynik=None,
        kod_odmowy="zus.brak_powodu",
    ),
    PrzykladOperacji(
        klucz="zus.etap_zmien",
        opis="Pełne składki od 1.12.2026 z chorobowym, zgłoszone tego dnia: okres zostaje otwarty z kodem 0510.",
        przygotuj=_wlasciciel,
        teksty=(
            ("osoba_id", "1"),
            ("etap", "PELNE"),
            ("od", "2026-12-01"),
            ("zgloszono", "2026-12-01"),
            ("chorobowe", "tak"),
            ("podstawa_zdrowotnej", "DOCHOD"),
            ("poczatek_dzialalnosci", "2026-10-01"),
            ("pierwsza_dzialalnosc", "tak"),
            ("byly_pracodawca", "nie"),
            ("rolnik_art_5a", "nie"),
            ("emerytura_renta", "0"),
            ("niepelnosprawnosc", "0"),
        ),
        wynik=WynikZapisu(id=1, do_korekty=(), uwagi=()),
    ),
    PrzykladOperacji(
        klucz="zus.etap_zmien",
        opis="Ulga na start od 1.10.2026 bez statusu emerytury i renty: odmowa, nie ma z czego ustalić zdrowotnej.",
        przygotuj=_wlasciciel,
        teksty=(
            ("osoba_id", "1"),
            ("etap", "ULGA_NA_START"),
            ("od", "2026-10-01"),
            ("chorobowe", "nie"),
            ("podstawa_zdrowotnej", "DOCHOD"),
            ("poczatek_dzialalnosci", "2026-10-01"),
            ("pierwsza_dzialalnosc", "tak"),
            ("byly_pracodawca", "nie"),
            ("rolnik_art_5a", "nie"),
        ),
        wynik=None,
        kod_odmowy="zus.brak_prawa_do_swiadczenia",
    ),
)
