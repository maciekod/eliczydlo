"""Dane pliku JPK_PKPIR za rok z księgi KPiR: okres, P_1 do P_4, spisy i wiersze.

Usługa niczego nie zapisuje. Wszystko, co może odmówić, odmawia tutaj, zanim powstanie XML.
"""

from __future__ import annotations

from decimal import Decimal

from eliczydlo.moduly.kpir import usluga_dochod, usluga_ksiega, usluga_spis
from eliczydlo.moduly.kpir.dane_jpk import CelZlozenia, DaneJpk, WierszJpk
from eliczydlo.moduly.kpir.dane_ksiega import WierszKsiegi
from eliczydlo.moduly.kpir.dane_spis import RodzajSpisu
from eliczydlo.moduly.kpir.dane_wpis import KolumnaKpir, RodzajDowodu, ZrodloWpisu
from eliczydlo.moduly.pit.usluga_kasowa import metoda_kasowa
from eliczydlo.moduly.rdzen.dane_firma import AdresFirmy, DanePodatnika
from eliczydlo.moduly.rdzen.usluga_firma import dane_podatnika, urzad_firmy
from eliczydlo.moduly.rdzen.usluga_kontrahent import kontrahent_po_identyfikatorze
from eliczydlo.silnik.firma import Ksiega
from eliczydlo.silnik.kontekst import Kontekst
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okres

# Spisy otwierające i zamykające wybiera się jak w dochodzie rocznym, bo P_1 i P_2 muszą zgadzać się z P_3 i P_4.
_OTWIERAJACE = (RodzajSpisu.POCZATEK_ROKU, RodzajSpisu.ROZPOCZECIE, RodzajSpisu.UTRATA_RYCZALTU)
_ZAMYKAJACE = (RodzajSpisu.KONIEC_ROKU, RodzajSpisu.LIKWIDACJA)
# Wiersze bez kontrahenta: spis i odpis nie mają dokumentu od drugiej strony, a raport i dowód wewnętrzny też nie.
_ZRODLA_BEZ_KONTRAHENTA = frozenset({ZrodloWpisu.SPIS, ZrodloWpisu.ODPIS})
_DOWODY_BEZ_KONTRAHENTA = frozenset({RodzajDowodu.RAPORT_FISKALNY, RodzajDowodu.DOWOD_WEWNETRZNY})
# Długość pola tekstowego w schemacie. Dłuższy opis i uwagi przycina się, żeby długi tekst nie zatrzymywał pliku.
MAKS_TEKST = 256


def zbierz_dane_jpk(k: Kontekst, rok: int, cel: CelZlozenia, rolnik: bool) -> DaneJpk:
    if rolnik:
        raise Odmowa(
            "kpir.jpk_rolnik",
            "Program nie prowadzi księgi rolnika z § 2 ust. 2 rozporządzenia.",
            "Przygotuj plik w innym programie.",
        )
    otwarte = usluga_ksiega.miesiace_niezamkniete(k, rok)
    if otwarte:
        lista = ", ".join(f"{miesiac.od:%m.%Y}" for miesiac in otwarte)
        raise Odmowa(
            "kpir.jpk_otwarte_miesiace",
            f"Nie wszystkie miesiące roku są zamknięte: {lista}.",
            "Zamknij wymienione miesiące.",
        )
    czesci = [czesc for czesc in k.firma.podziel(Okres.rok(rok)) if czesc.cechy.ksiega is Ksiega.KPIR]
    if not czesci:
        raise Odmowa(
            "kpir.brak_ksiegi",
            "W tym roku firma nie prowadziła KPiR.",
            "Wybierz rok, w którym firma prowadziła KPiR.",
            pole="rok",
        )
    # Plik obejmuje tylko dni z KPiR, bo księga zaczyna się dniem rozpoczęcia, a nie 1 stycznia.
    od = czesci[0].okno.od
    do = czesci[-1].okno.do
    spisy = usluga_spis.spisy_roku(k, rok)
    zamykajacy = next((s for s in reversed(spisy) if s.rodzaj in _ZAMYKAJACE), None)
    if zamykajacy is None:
        raise Odmowa(
            "kpir.jpk_brak_spisu",
            "Brakuje spisu z natury na koniec roku albo na dzień likwidacji.",
            "Wpisz spis, także o wartości 0.",
        )
    otwierajacy = next((s for s in spisy if s.rodzaj in _OTWIERAJACE), None)
    if otwierajacy is None:
        raise Odmowa(
            "kpir.brak_spisu_poczatkowego",
            f"Rok {rok} nie ma spisu początkowego.",
            "Zapisz go, także gdy wartość to zero.",
            pole="rok",
        )
    obliczenie = usluga_dochod.dochod_roku(k, rok)
    kasowy = metoda_kasowa(k, rok)
    if kasowy is None:
        raise Odmowa(
            "kpir.jpk_metoda_kasowa",
            "Nie wiadomo, czy w tym roku stosujesz metodę kasową PIT.",
            "Odpowiedz w ustawieniach PIT.",
        )
    urzad = urzad_firmy(k, do)
    if urzad is None:
        raise Odmowa(
            "kpir.jpk_brak_urzedu",
            "Nie ustawiono urzędu skarbowego.",
            "Ustaw urząd w danych firmy.",
        )
    podatnik = dane_podatnika(k, do)
    wpisy = usluga_ksiega.wiersze_ksiegi(k, rok, do_wydruku=True)
    if not wpisy:
        raise Odmowa(
            "kpir.jpk_pusta_ksiega",
            "Księga za ten rok nie ma żadnego wpisu.",
            "Sprawdź rok.",
        )
    wiersze = tuple(_wiersz(k, rok, wpis, podatnik) for wpis in wpisy)
    return DaneJpk(
        rok=rok,
        od=od,
        do=do,
        cel=cel,
        kod_urzedu=urzad.kod,
        podatnik=podatnik,
        kasowy_pit=kasowy,
        spis_poczatkowy=otwierajacy.wartosc,
        spis_koncowy=zamykajacy.wartosc,
        koszty=obliczenie.kwota("koszty_razem").wartosc,
        dochod=obliczenie.kwota("dochod").wartosc,
        spisy_w_roku=tuple(s for s in spisy if s.id not in (otwierajacy.id, zamykajacy.id)),
        wiersze=wiersze,
        suma_przychodow=sum((w.k9 or Decimal(0) for w in wiersze), Decimal(0)),
    )


def _wiersz(k: Kontekst, rok: int, wpis: WierszKsiegi, podatnik: DanePodatnika) -> WierszJpk:
    nazwa, adres = _kontrahent(k, wpis, podatnik)
    kod_kraju, nr_id = _identyfikator_podatkowy(wpis.kontrahent_identyfikator)
    k7 = _kwota(wpis, KolumnaKpir.SPRZEDAZ)
    k8 = _kwota(wpis, KolumnaKpir.POZOSTALE_PRZYCHODY)
    k12 = _kwota(wpis, KolumnaKpir.WYNAGRODZENIA)
    k13 = _kwota(wpis, KolumnaKpir.POZOSTALE_WYDATKI)
    return WierszJpk(
        lp=wpis.lp,
        data=wpis.data_ujecia,
        nr_dowodu=wpis.numer_dowodu or wpis.numer_ksef or f"KPIR/{rok}/{wpis.lp}",
        nr_ksef=wpis.numer_ksef,
        kod_kraju=kod_kraju,
        nr_id=nr_id,
        nazwa=nazwa,
        adres=adres,
        opis=_przytnij(wpis.opis),
        k7=k7,
        k8=k8,
        # Przychód razem pojawia się tylko tam, gdzie jest przychód z kolumny 7 albo 8.
        k9=wpis.razem_przychod if k7 is not None or k8 is not None else None,
        k10=_kwota(wpis, KolumnaKpir.ZAKUP_TOWAROW),
        k11=_kwota(wpis, KolumnaKpir.KOSZTY_UBOCZNE),
        k12=k12,
        k13=k13,
        # Razem wydatki pojawia się tylko tam, gdzie jest wynagrodzenie albo pozostały wydatek.
        k14=wpis.razem_wydatki if k12 is not None or k13 is not None else None,
        k15=_kwota(wpis, KolumnaKpir.INNE),
        opis_br=wpis.opis_br or None,
        k16b=_kwota(wpis, KolumnaKpir.BADANIA_ROZWOJ),
        uwagi=_przytnij(wpis.uwagi) if wpis.uwagi else None,
    )


def _kwota(wpis: WierszKsiegi, kolumna: KolumnaKpir) -> Decimal | None:
    kwoty = [kw.kwota for kw in wpis.kwoty if kw.kolumna is kolumna]
    return sum(kwoty, Decimal(0)) if kwoty else None


def _kontrahent(k: Kontekst, wpis: WierszKsiegi, podatnik: DanePodatnika) -> tuple[str, str]:
    if wpis.zrodlo in _ZRODLA_BEZ_KONTRAHENTA or wpis.rodzaj_dowodu in _DOWODY_BEZ_KONTRAHENTA:
        if podatnik.adres is None:
            raise Odmowa(
                "kpir.jpk_brak_kontrahenta",
                f"Brakuje adresu podatnika w pozycji {wpis.lp}.",
                "Uzupełnij adres firmy.",
            )
        return podatnik.nazwa, _adres_tekst(podatnik.adres)
    # Nazwa i adres zapisane w wierszu są tym, co stoi w księdze, więc idą przed kartoteką kontrahentów.
    if wpis.kontrahent_nazwa and wpis.kontrahent_adres:
        return wpis.kontrahent_nazwa, wpis.kontrahent_adres
    if wpis.kontrahent_identyfikator is not None:
        kontrahent = kontrahent_po_identyfikatorze(k, wpis.kontrahent_identyfikator)
        if kontrahent is not None and kontrahent.nazwa and kontrahent.adres:
            return kontrahent.nazwa, kontrahent.adres
    raise Odmowa(
        "kpir.jpk_brak_kontrahenta",
        f"Brakuje nazwy albo adresu kontrahenta w pozycji {wpis.lp}.",
        "Uzupełnij kartotekę kontrahenta.",
    )


def _identyfikator_podatkowy(identyfikator: str | None) -> tuple[str | None, str | None]:
    # Osoba bez numeru ma w identyfikatorze znak zastępczy, którego schemat nie przyjmuje, więc pola idą puste.
    if identyfikator is None or len(identyfikator) <= 2 or not identyfikator[2:].isalnum():
        return None, None
    return identyfikator[:2], identyfikator[2:]


def _adres_tekst(adres: AdresFirmy) -> str:
    # Ten sam zapis co na karcie firmy, żeby plik i ekran podawały adres tak samo.
    ulica = " ".join(czesc for czesc in (adres.ulica, adres.nr_domu) if czesc)
    if adres.nr_lokalu:
        ulica = f"{ulica}/{adres.nr_lokalu}"
    miejsce = f"{adres.kod_pocztowy} {adres.miejscowosc}"
    return ", ".join(czesc for czesc in (ulica, miejsce) if czesc)


def _przytnij(tekst: str) -> str:
    return tekst[:MAKS_TEKST]
