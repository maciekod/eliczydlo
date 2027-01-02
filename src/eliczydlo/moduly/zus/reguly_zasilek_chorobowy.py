"""Reguła zasiłku chorobowego właściciela: prawo od dnia, dni płatne, zadłużenie, podstawa wymiaru i kwota."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import assert_never

from eliczydlo.moduly.zus.dane_zasilek_chorobowy import DaneZasilkuWlasciciela, MiesiacZasilku, PrzyczynaZasilku
from eliczydlo.silnik.kwoty import Jednostka, Zaokraglenie
from eliczydlo.silnik.odmowa import Odmowa
from eliczydlo.silnik.okres import Okno, Okres
from eliczydlo.silnik.podstawa import Podstawa
from eliczydlo.silnik.rachunek import Rachunek, Relacja
from eliczydlo.silnik.slad import Kwota, Obliczenie
from eliczydlo.silnik.wybor import Gdy, Wiersz, Wybor

OD_ZASILKU = date(2026, 6, 17)
# Tyle pełnych miesięcy liczy art. 48 ust. 1: przy krótszym ubezpieczeniu podstawę ustala art. 48a.
PELNYCH_MIESIECY = 12

KOD_BEZ_CHOROBOWEGO = "zus.zasilek_bez_chorobowego"
KOD_POZA_UBEZPIECZENIEM = "zus.zasilek_poza_ubezpieczeniem"
KOD_BRAK_ZADLUZENIA = "zus.zasilek_brak_zadluzenia"
KOD_POPRZEDNI_TYTUL = "zus.zasilek_poprzedni_tytul"
KOD_BRAK_PODSTAWY = "zus.zasilek_brak_podstawy"
KODY_ZASILKU_CHOROBOWEGO: tuple[str, ...] = (
    KOD_BEZ_CHOROBOWEGO,
    KOD_POZA_UBEZPIECZENIEM,
    KOD_BRAK_ZADLUZENIA,
    KOD_POPRZEDNI_TYTUL,
    KOD_BRAK_PODSTAWY,
)

ZAS_2A_1 = Podstawa("DU/1999/636", "art. 2a ust. 1")
ZAS_2A_2 = Podstawa("DU/1999/636", "art. 2a ust. 2")
ZAS_3_4 = Podstawa("DU/1999/636", "art. 3 pkt 4")
ZAS_4_1_2 = Podstawa("DU/1999/636", "art. 4 ust. 1 pkt 2")
ZAS_4_2 = Podstawa("DU/1999/636", "art. 4 ust. 2")
ZAS_4_3_1 = Podstawa("DU/1999/636", "art. 4 ust. 3 pkt 1")
ZAS_4_3_2 = Podstawa("DU/1999/636", "art. 4 ust. 3 pkt 2")
ZAS_8_1 = Podstawa("DU/1999/636", "art. 8 ust. 1")
ZAS_9_1 = Podstawa("DU/1999/636", "art. 9 ust. 1")
ZAS_11_1 = Podstawa("DU/1999/636", "art. 11 ust. 1")
ZAS_11_2 = Podstawa("DU/1999/636", "art. 11 ust. 2")
ZAS_11_4 = Podstawa("DU/1999/636", "art. 11 ust. 4")
ZAS_11_5 = Podstawa("DU/1999/636", "art. 11 ust. 5")
ZAS_36_3 = Podstawa("DU/1999/636", "art. 36 ust. 3")
ZAS_38_1 = Podstawa("DU/1999/636", "art. 38 ust. 1")
ZAS_43 = Podstawa("DU/1999/636", "art. 43")
ZAS_48_1 = Podstawa("DU/1999/636", "art. 48 ust. 1")
ZAS_48A_1 = Podstawa("DU/1999/636", "art. 48a ust. 1")
ZAS_48A_5 = Podstawa("DU/1999/636", "art. 48a ust. 5")
ZAS_49_1_1 = Podstawa("DU/1999/636", "art. 49 ust. 1 pkt 1")
ZAS_50 = Podstawa("DU/1999/636", "art. 50")


def zasilek_wlasciciela(r: Rachunek, d: DaneZasilkuWlasciciela) -> Obliczenie:
    o = d.odpowiedzi
    zero = r.zero("zero", "Zero", "Brak dni z prawem do zasiłku.", (), jednostka=Jednostka.DNI)
    prawo_od, przepisy_prawa = _prawo_od(r, d)
    r.ustal(
        "prawo_od", "Prawo do zasiłku od", prawo_od,
        "Pierwszy dzień z prawem do zasiłku, po wyczekiwaniu i dniach z innego tytułu.", przepisy_prawa,
    )
    dni_platne = _dni_platne(r, d, prawo_od, zero)
    if dni_platne.wartosc == 0:
        brak = r.zero(
            "zasilek", "Zasiłek chorobowy brutto", "Brak dni z prawem do zasiłku w tym okresie.", (ZAS_11_1,),
        )
        return r.wynik(brak)
    wstrzymany = _zadluzenie(r, o.zadluzenie, prawo_od)
    if wstrzymany:
        r.termin("zus.splata_dla_zasilku", prawo_od)
        r.ustal(
            "uwaga_zadluzenia", "Uwaga o zadłużeniu",
            "ZUS wypłaci zasiłek po spłacie całego zadłużenia. Po 6 miesiącach prawo się przedawnia.",
            "Zadłużenie składek przekracza próg z ustawy, więc wypłata czeka na spłatę.", (ZAS_2A_1, ZAS_2A_2),
        )
    podstawa = _podstawa(r, d)
    stawka = _stawka(r, o.przyczyna)
    iloczyn = r.iloczyn("zasilek_podstawa_stawka", "Podstawa razy stawka", podstawa, stawka, przepisy=(ZAS_11_1, ZAS_11_2))
    dni_miesiaca = r.przepis("place.dni_miesiaca_zasilkowego")
    za_dni = r.proporcja(
        "zasilek_za_dni", "Zasiłek za dni przed zaokrągleniem", iloczyn, dni_platne, dni_miesiaca, (ZAS_11_4, ZAS_11_5),
    )
    zasilek = r.zaokraglij("zasilek", "Zasiłek chorobowy brutto", za_dni, Zaokraglenie.GROSZ_OD_POLOWY, (ZAS_36_3,))
    r.ustal(
        "uwaga_pit", "Uwaga o zaliczce na PIT",
        "Kwota jest przed zaliczką na PIT, którą potrąci ZUS.",
        "Zasiłek podlega zaliczce na PIT, a ZUS potrąca ją przy wypłacie.", (),
    )
    return r.wynik(podstawa, zasilek)


def _prawo_od(r: Rachunek, d: DaneZasilkuWlasciciela) -> tuple[date, tuple[Podstawa, ...]]:
    # Absolwent i wypadek w drodze dostają zasiłek od pierwszego dnia ubezpieczenia, bez wyczekiwania.
    if d.odpowiedzi.bez_wyczekiwania:
        return d.od, (ZAS_4_3_1,)
    if d.odpowiedzi.przyczyna is PrzyczynaZasilku.WYPADEK_W_DRODZE:
        return d.od, (ZAS_4_3_2,)
    wyczekiwanie = r.przepis("place.wyczekiwanie_dobrowolne")
    poprzednie = r.dana(
        "poprzednie_dni_ubezpieczenia", "Dni z innego tytułu ubezpieczenia",
        Decimal(d.odpowiedzi.poprzednie_dni_ubezpieczenia), Jednostka.DNI,
    )
    zero = r.zero("zero_wyczekiwania", "Zero wyczekiwania", "Dni z innego tytułu zastąpiły wyczekiwanie.", (ZAS_4_2,), jednostka=Jednostka.DNI)
    netto = r.roznica(
        "wyczekiwanie_po_poprzednich", "Wyczekiwanie po zaliczeniu dni z innego tytułu", wyczekiwanie, poprzednie,
        przepisy=(ZAS_4_2,),
    )
    netto_od_zera = r.wieksza("wyczekiwanie_od_zera", "Wyczekiwanie nie mniej niż zero", netto, zero, przepisy=(ZAS_4_2,))
    po_wyczekiwaniu = r.przesun(
        "pierwszy_dzien_po_wyczekiwaniu", "Dzień po wyczekiwaniu", d.chorobowe_od, netto_od_zera, (ZAS_4_1_2,),
    )
    # Prawo nie zaczyna się przed dniem, w którym powstało ubezpieczenie, więc bierzemy późniejszy.
    return max(d.od, po_wyczekiwaniu), (ZAS_4_1_2, ZAS_4_2)


def _dni_platne(r: Rachunek, d: DaneZasilkuWlasciciela, prawo_od: date, zero: Kwota) -> Kwota:
    # Po prawie od dnia, który wypadł po końcu okresu, nie ma już dni do zapłaty.
    if prawo_od > d.do:
        return r.zero("dni_platne", "Dni zasiłku chorobowego", "Prawo zaczyna się po końcu niezdolności.", (ZAS_8_1,), jednostka=Jednostka.DNI)
    okres_zasilkowy = r.przepis(_klucz_okresu(d.odpowiedzi.przyczyna))
    wykorzystane = r.dana(
        "dni_wykorzystane", "Dni wykorzystanego okresu zasiłkowego",
        Decimal(d.odpowiedzi.dni_wykorzystane), Jednostka.DNI,
    )
    zostalo = r.roznica(
        "dni_okresu_zostalo", "Dni okresu zasiłkowego do wykorzystania", okres_zasilkowy, wykorzystane, przepisy=(ZAS_8_1,),
    )
    zostalo_od_zera = r.wieksza("dni_okresu_od_zera", "Dni okresu nie mniej niż zero", zostalo, zero, przepisy=(ZAS_8_1,))
    od_prawa = r.dni("dni_od_prawa", "Dni od prawa do końca niezdolności", Okres(prawo_od, d.do), (ZAS_9_1,))
    return r.mniejsza("dni_platne", "Dni zasiłku chorobowego", od_prawa, zostalo_od_zera, przepisy=(ZAS_8_1, ZAS_9_1))


def _klucz_okresu(przyczyna: PrzyczynaZasilku) -> str:
    match przyczyna:
        case PrzyczynaZasilku.CIAZA | PrzyczynaZasilku.GRUZLICA:
            return "place.okres_zasilkowy_dluzszy"
        case PrzyczynaZasilku.CHOROBA | PrzyczynaZasilku.DAWCA | PrzyczynaZasilku.WYPADEK_W_DRODZE:
            return "place.okres_zasilkowy"
        case _:
            assert_never(przyczyna)


def _zadluzenie(r: Rachunek, zadluzenie: Decimal | None, prawo_od: date) -> bool:
    if zadluzenie is None:
        raise Odmowa(
            KOD_BRAK_ZADLUZENIA,
            "Nie wiadomo, czy w dniu powstania prawa były zaległe składki.",
            "Wpisz kwotę zaległości, także gdy wynosi zero.",
            pole="odpowiedzi.zadluzenie",
        )
    kwota = r.dana("zadluzenie", "Zadłużenie składek w dniu powstania prawa", zadluzenie, Jednostka.ZL)
    minimalne = r.przepis("rdzen.minimalne_wynagrodzenie", prawo_od)
    udzial = r.przepis("zus.zasilek_zadluzenie_udzial", prawo_od)
    prog = r.iloczyn("prog_zadluzenia", "Próg zadłużenia: udział minimalnego wynagrodzenia", minimalne, udzial, przepisy=(ZAS_2A_1,))
    return r.porownaj(
        "wstrzymany", "Zadłużenie przekracza próg, więc prawo wstrzymane do spłaty",
        kwota, Relacja.WIEKSZE, prog, (ZAS_2A_1,),
    )


def _podstawa(r: Rachunek, d: DaneZasilkuWlasciciela) -> Kwota:
    o = d.odpowiedzi
    if o.poprzednia_podstawa is not None:
        # Art. 43: podstawa z poprzedniego zasiłku zostaje, gdy przerwa była krótsza niż miesiąc, więc nie przelicza się jej ponownie.
        poprzednia = r.dana("poprzednia_podstawa", "Podstawa z poprzedniego zasiłku", o.poprzednia_podstawa, Jednostka.ZL)
        jeden = r.dana("jeden", "Jeden", Decimal(1), Jednostka.ULAMEK)
        return r.iloczyn("podstawa_wymiaru", "Podstawa wymiaru: z poprzedniego zasiłku", poprzednia, jeden, przepisy=(ZAS_43,))
    if o.poprzednie_dni_ubezpieczenia > 0 and len(d.miesiace) < PELNYCH_MIESIECY:
        raise Odmowa(
            KOD_POPRZEDNI_TYTUL,
            "Podstawa zależy od składek z poprzedniego tytułu, których program nie zna.",
            "Kwotę ustali ZUS.",
            pole="odpowiedzi.poprzednie_dni_ubezpieczenia",
        )
    wspolczynnik = _wspolczynnik_odliczenia(r)
    if not d.miesiace:
        najnizsza = r.dana(
            "najnizsza_miesiaca_prawa", "Najniższa podstawa za miesiąc powstania prawa", d.najnizsza_miesiaca_prawa, Jednostka.ZL,
        )
        return r.iloczyn("podstawa_wymiaru", "Podstawa wymiaru po odliczeniu", najnizsza, wspolczynnik, przepisy=(ZAS_49_1_1, ZAS_3_4))
    uzyte = _po_art_50(d.miesiace)
    if any(m.dni_niezdolnosci > 0 for m in d.miesiace):
        r.ustal(
            "uwaga_miesiecy", "Uwaga o miesiącach z chorobą",
            "ZUS może dopełnić przychód za miesiące z chorobą inaczej.",
            "Miesiąc z niezdolnością zostaje w podstawie bez dopełnienia, tak jak przepis go opisuje.", (ZAS_50,),
        )
    if len(d.miesiace) == PELNYCH_MIESIECY:
        return _srednia_z_miesiecy(r, uzyte, wspolczynnik)
    return _podstawa_krotsza(r, d, uzyte, wspolczynnik)


def _wspolczynnik_odliczenia(r: Rachunek) -> Kwota:
    odliczenie = r.przepis("place.zasilek_odliczenie_od_przychodu")
    jeden = r.dana("jeden", "Jeden", Decimal(1), Jednostka.ULAMEK)
    return r.roznica("wspolczynnik_odliczenia", "Współczynnik po odliczeniu", jeden, odliczenie, przepisy=(ZAS_3_4,))


def _po_art_50(miesiace: tuple[MiesiacZasilku, ...]) -> tuple[MiesiacZasilku, ...]:
    # Art. 50 ust. 1 pkt 1: miesiąc, w którym ubezpieczony pracował przez mniej niż połowę miesiąca, nie wchodzi do podstawy. Niezdolność zajmuje te dni, więc pracy nie liczy się inaczej niż jako dni poza niezdolnością (założenie). Gdyby wypadły wszystkie, zostają wszystkie.
    zostaja = tuple(m for m in miesiace if 2 * m.dni_niezdolnosci <= _dni_miesiaca(m))
    return zostaja if zostaja else miesiace


def _dni_miesiaca(m: MiesiacZasilku) -> int:
    return (m.miesiac.do - m.miesiac.od).days + 1


def _srednia_z_miesiecy(r: Rachunek, miesiace: tuple[MiesiacZasilku, ...], wspolczynnik: Kwota) -> Kwota:
    # Średnia tylko z miesięcy z kwotą większą od zera, bo zero oznacza brak składki, a nie podstawę.
    z_kwota = tuple(m for m in miesiace if m.podstawa_chorobowa > 0)
    if not z_kwota:
        raise Odmowa(
            KOD_BRAK_PODSTAWY,
            "Za pełne miesiące nie ma podstawy chorobowej większej od zera.",
            "Kwotę ustali ZUS.",
            pole="od",
        )
    kwoty = tuple(_po_odliczeniu(r, m.miesiac.od, "podstawa", m.podstawa_chorobowa, wspolczynnik, (ZAS_38_1,)) for m in z_kwota)
    suma = r.suma("suma_podstaw", "Suma podstaw po odliczeniu", *kwoty, przepisy=(ZAS_38_1,))
    liczba = r.dana("liczba_miesiecy_z_podstawa", "Miesiące z podstawą", Decimal(len(z_kwota)), Jednostka.SZTUKI)
    return r.iloraz("podstawa_wymiaru", "Podstawa wymiaru zasiłku", suma, liczba, przepisy=(ZAS_48_1,))


def _podstawa_krotsza(r: Rachunek, d: DaneZasilkuWlasciciela, miesiace: tuple[MiesiacZasilku, ...], wspolczynnik: Kwota) -> Kwota:
    # Art. 48a ust. 1: najniższa podstawa za pełne miesiące plus nadwyżka zadeklarowanej kwoty za liczbę miesięcy, w dwunastych częściach.
    n = len(miesiace)
    liczba = r.dana("liczba_miesiecy", "Liczba pełnych miesięcy ubezpieczenia", Decimal(n), Jednostka.SZTUKI)
    dwanascie = r.dana("dwanascie_miesiecy", "Dwanaście miesięcy", Decimal(PELNYCH_MIESIECY), Jednostka.SZTUKI)
    najnizsze = tuple(
        _po_odliczeniu(r, m.miesiac.od, "najnizsza", m.najnizsza_podstawa, wspolczynnik, (ZAS_48A_1,)) for m in miesiace
    )
    zadeklarowane = tuple(
        _po_odliczeniu(r, m.miesiac.od, "zadeklarowana", m.podstawa_chorobowa, wspolczynnik, (ZAS_48A_1,)) for m in miesiace
    )
    srednia_najnizsza = r.iloraz(
        "srednia_najnizsza", "Przeciętna najniższa podstawa",
        r.suma("suma_najnizszych", "Suma najniższych podstaw", *najnizsze, przepisy=(ZAS_48A_1,)),
        liczba, przepisy=(ZAS_48A_1,),
    )
    srednia_zadeklarowana = r.iloraz(
        "srednia_zadeklarowana", "Przeciętna kwota zadeklarowana",
        r.suma("suma_zadeklarowanych", "Suma zadeklarowanych podstaw", *zadeklarowane, przepisy=(ZAS_48A_1,)),
        liczba, przepisy=(ZAS_48A_1,),
    )
    if d.zawsze_od_pelnej:
        prognoza = r.przepis("rdzen.prognozowane_wynagrodzenie")
        udzial = r.przepis("zus.pelna_podstawa_udzial")
        pelna = r.iloczyn(
            "pelna_podstawa", "Pełna podstawa: prognoza razy udział, po odliczeniu", prognoza, udzial, wspolczynnik,
            przepisy=(ZAS_48A_5,),
        )
        srednia_najnizsza = r.wieksza(
            "najnizsza_nie_nizsza_od_pelnej", "Najniższa podstawa nie niższa niż pełna", srednia_najnizsza, pelna,
            przepisy=(ZAS_48A_5,),
        )
    nadwyzka = r.roznica(
        "nadwyzka_zadeklarowana", "Nadwyżka zadeklarowanej kwoty nad najniższą",
        srednia_zadeklarowana, srednia_najnizsza, przepisy=(ZAS_48A_1,),
    )
    czesc = r.proporcja(
        "nadwyzka_za_miesiace", "Nadwyżka za miesiące ubezpieczenia", nadwyzka, liczba, dwanascie, (ZAS_48A_1,),
    )
    return r.suma("podstawa_wymiaru", "Podstawa wymiaru zasiłku", srednia_najnizsza, czesc, przepisy=(ZAS_48A_1,))


def _po_odliczeniu(
    r: Rachunek, miesiac: date, nazwa: str, kwota: Decimal, wspolczynnik: Kwota, przepisy: tuple[Podstawa, ...],
) -> Kwota:
    # Każda kwota miesiąca wchodzi do średniej już po odliczeniu, bo odliczenie dotyczy każdego miesiąca.
    surowa = r.dana(f"{nazwa}_{miesiac:%Y_%m}", f"Kwota {nazwa} za {miesiac:%m.%Y}", kwota, Jednostka.ZL)
    return r.iloczyn(f"{nazwa}_po_odliczeniu_{miesiac:%Y_%m}", f"Kwota {nazwa} po odliczeniu", surowa, wspolczynnik, przepisy=przepisy)


def _stawka(r: Rachunek, przyczyna: PrzyczynaZasilku) -> Kwota:
    match przyczyna:
        case PrzyczynaZasilku.CHOROBA | PrzyczynaZasilku.GRUZLICA:
            return r.przepis("place.zasilek_chorobowy_stopa")
        case PrzyczynaZasilku.CIAZA | PrzyczynaZasilku.DAWCA | PrzyczynaZasilku.WYPADEK_W_DRODZE:
            return r.przepis("place.zasilek_chorobowy_stopa_100")
        case _:
            assert_never(przyczyna)


WYBOR_ZASILKU_CHOROBOWEGO: Wybor[DaneZasilkuWlasciciela] = Wybor(
    klucz="zus.zasilek_chorobowy",
    od=OD_ZASILKU,
    wiersze=(Wiersz(gdy=Gdy(), regula=zasilek_wlasciciela, okno=Okno(OD_ZASILKU, None)),),
)
