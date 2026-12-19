import pytest

from strassennamen.names import search_form, split_name


def test_search_form_matches_shared_cases(search_cases):
    for name, expected in search_cases:
        assert search_form(name) == expected, name


@pytest.mark.parametrize(("name", "generic", "specific"), [
    ("Berliner Straße", "straße", "Berliner"),
    ("Eisenbahnstraße", "straße", "Eisenbahn"),
    ("Hauptstr.", "straße", "Haupt"),
    ("Karl-Marx-Allee", "allee", "Karl-Marx"),
    ("Kurfürstendamm", "damm", "Kurfürsten"),
    ("Alexanderplatz", "platz", "Alexander"),
    ("Unter den Linden", "präposition", "Unter den Linden"),
    ("Alt-Moabit", "präposition", "Alt-Moabit"),
    ("Tiergarten", "garten", "Tier"),
    ("Spreeufer", "ufer", "Spree"),
    ("Mitte", "sonstige", "Mitte"),
])
def test_split_name(name, generic, specific):
    assert split_name(name) == (generic, specific)
