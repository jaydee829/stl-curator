"""Regression examples for finding modular equipment."""

from stl_curator.bits import find_bits


def test_detached_pack_preserves_side_and_alternatives() -> None:
    pack = "Bits/Standalone Lake Weapons/Standalone_Lake_Spear (repaired).stl"
    right = "Riders/Pose B/LYS_Lake_Spear_R_Supported.lys"
    left = "Riders/Pose A/Lake_Spear_Left.stl"
    files = {
        pack: "Pack",
        right: "Rider",
        left: "Rider",
        "Riders/Pose A/Lake_Spear_R_small.stl": "Rider",
        "Riders/Pose A/Lake_Spear_R.stl": "Rider",
    }
    assert find_bits(files) == {
        "Pack": {
            "Rider": {"lake spear": sorted([pack, right, left, "Riders/Pose A/Lake_Spear_R.stl"])}
        }
    }


def test_no_gear_from_racks_bases_or_generic_weapons() -> None:
    files = {
        "Bits/Weapons/Sword_R.stl": "Loose",
        "Models/Sword.stl": "Hero",
        "Bits/Kit/Base_Monk.stl": "Kit",
        "Models/Base_Monk.stl": "Hero",
        "Props/Weapon Racks/Iron_Axe.stl": "Prop",
        "Models/Iron_Axe_R.stl": "Hero",
    }
    assert not find_bits(files)


def test_side_specific_and_embedded_options() -> None:
    files = {
        "Guard/Interchangeable Hands/Iron_Fist_L.stl": "Kit",
        "Guard/Iron_Fist_R.stl": "Right",
        "Guard/Iron_Fist_Left.stl": "Left",
        "Guard/Interchangeable Hands/Iron_Fist_Left.stl": "Kit",
    }
    assert set(find_bits(files)["Kit"]) == {"Left"}


def test_embedded_hands_are_not_an_external_pack() -> None:
    assert not find_bits(
        {
            "Folk/Weapons/L/Wood_Bow_L.stl": "Folk",
            "Folk/Folk_Body.stl": "Folk",
            "Other/Wood_Bow_L.stl": "Other",
        }
    )


def test_hand_side_can_be_a_folder() -> None:
    assert not find_bits({"Bits/L/Iron_Fist.stl": "Hands", "Model/Iron_Fist_R.stl": "Figure"})


def test_ancillary_evidence_does_not_hide_a_pack() -> None:
    files = {"Release/Weapons/Iron_Fist_L.stl": "Pack", "Hero/Iron_Fist_L.stl": "Hero"}
    expected = find_bits(files)
    assert expected
    assert (
        find_bits({**files, "Release/Assembly.pdf": "Pack", "Release/cover.jpg": "Pack"})
        == expected
    )
