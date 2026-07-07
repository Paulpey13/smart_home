from assistant.home.registry import HomeRegistry, normalize

DEVICES = {
    "prise_salon": {
        "name": "Prise du salon",
        "aliases": ["la prise", "la lampe", "la lumiere du salon"],
        "room": "salon",
    },
    "ampoule_chambre": {
        "name": "Ampoule de la chambre",
        "aliases": ["la lumiere de la chambre"],
        "room": "chambre",
    },
}

SCENES = {
    "cinema": {"name": "Mode cinema", "aliases": ["mode cinema", "soiree film"]},
}


def test_normalize_strips_accents():
    assert normalize("Lumière Éteinte") == "lumiere eteinte"


def test_exact_alias():
    reg = HomeRegistry(DEVICES, SCENES)
    assert reg.find_device("la lampe") == "prise_salon"


def test_alias_with_accents():
    reg = HomeRegistry(DEVICES, SCENES)
    assert reg.find_device("la lumière du salon") == "prise_salon"


def test_substring_match():
    reg = HomeRegistry(DEVICES, SCENES)
    assert reg.find_device("allume la lumiere de la chambre") == "ampoule_chambre"


def test_unknown_device():
    reg = HomeRegistry(DEVICES, SCENES)
    assert reg.find_device("le grille-pain") is None


def test_scene_alias():
    reg = HomeRegistry(DEVICES, SCENES)
    assert reg.find_scene("soiree film") == "cinema"
