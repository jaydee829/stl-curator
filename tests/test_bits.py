"""Regression examples for finding modular equipment."""

from pathlib import Path

from stl_curator.bits import find_bits, review_bits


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


def test_release_context_requires_modular_evidence_and_keeps_pose_paths() -> None:
    pack = "Folk/Blue Vale/Standalone Weapons/Sword.stl"
    kit = "Folk/Blue Vale/Riders/Pose A/Open_Hand_R.stl"
    guide = "Folk/Blue Vale/Modular Usage.txt"
    files = {
        pack: "Weapons",
        kit: "Riders",
        "Folk/Blue Vale/Cart/Wheel_R.stl": "Cart",
        "Folk/Blue Vale II/Riders/Open_Hand_R.stl": "Other",
        "Folk/Blue Vale/Shrine/Base.stl": "Shrine",
    }
    rows = review_bits(files, [guide, "Folk/Blue Vale/cover.png", "Folk/Other/cover.png"])
    assert [(r["model"], r["basis"]) for r in rows] == [("Riders", "shared folder")]
    assert rows[0]["examples"] == [pack, kit]
    assert rows[0]["references"] == [guide, "Folk/Blue Vale/cover.png"]


def test_detached_family_and_exact_part_survive_disorganized_folders() -> None:
    files = {
        "Bits/Standalone Stormguard Weapons/Stormguard_Axe.stl": "Pack",
        "Misc/Modular Stormguard Knights/Closed_Fist_L.stl": "Family",
        "Misc/Unsorted/Stormguard_Axe_R.stl": "Rider",
        "Misc/Stormguardians/Hand_L.stl": "False",
        "Bits/Empty Modular Hands/Open_Hand_L.stl": "Generic",
    }
    rows = review_bits(files, [])
    assert [(r["model"], r["basis"]) for r in rows] == [
        ("Family", "named range"),
        ("Rider", "equipment"),
    ]
    assert rows[-1]["parts"] == find_bits(files)["Pack"]["Rider"]
    assert rows == review_bits(dict(reversed(list(files.items()))), [])


def test_category_and_opposite_side_are_not_release_evidence() -> None:
    files = {
        "Humanoids/Orcs/Standalone Ironclad Weapons/Ironclad_Axe_L.stl": "Kit",
        "Humanoids/Orcs/Other Tribe/Hand_R.stl": "Other",
        "Humanoids/Orcs/Ironclad Guard/Ironclad_Axe_R.stl": "Wrong",
    }
    assert not review_bits(files, [])


def test_character_token_must_be_distinctive_and_backed_by_a_model_file() -> None:
    files = {
        "Bits/Standalone Arms/Elara_Axe.stl": "Arms",
        "Bits/Standalone Arms/Warden_Blade.stl": "Arms",
        "Figures/Elara_Warden.stl": "Elara Warden",
        "Figures/Elara_Temple.stl": "Temple",
        "Figures/Warden_Throne.stl": "Warden Throne",
        "Bits/Standalone Arms/Warden_Staff.stl": "Arms",
    }
    rows = review_bits(files, [])
    assert [(r["model"], r["basis"]) for r in rows] == [("Elara Warden", "named character")]
    assert rows[0]["examples"] == ["Bits/Standalone Arms/Elara_Axe.stl", "Figures/Elara_Warden.stl"]


def test_named_gear_with_duplicate_character_names_stays_unassigned() -> None:
    files = {
        "Bits/Elara_Axe.stl": "Gear",
        "One/Elara_Archer.stl": "Elara Archer",
        "Two/Elara_Rider.stl": "Elara Rider",
    }
    assert not review_bits(files, [])


def test_review_surfaces_nested_renders_and_retains_exact_evidence() -> None:
    files = {"Blue Vale/Weapons/River_Bow.stl": "Gear", "Blue Vale/Hero/River_Bow_R.stl": "Hero"}
    art = "Blue Vale/0Renders/Square/Hero.png"
    result = review_bits(files, [art, "Blue Vale/Another Set/Secret.png"])
    assert result[0]["references"] == [art]
    assert result[0]["parts"] == find_bits(files)["Gear"]["Hero"]


def test_named_bits_subfolder_and_ancestor_art() -> None:
    files = {
        "Bits/Sunward/Hand_L.stl": "Kit",
        "Figures/Modular Sunward Guard/Pose A/Fist_L.stl": "Guard",
    }
    art = "Figures/Modular Sunward Guard/Assembly.png"
    rows = review_bits(files, [art])
    assert rows[0]["basis"] == "named range"
    assert rows[0]["references"] == [art]


def test_no_context_inference_from_broad_species_folder() -> None:
    files = {
        "Figures/Elves and Dwarves/Standalone Weapons/Hammer.stl": "Pack",
        "Figures/Elves and Dwarves/Other Release/Casting_Hand_L.stl": "Mage",
    }
    assert not review_bits(files, [])


def test_context_cli_reads_inventory_without_changing_map(tmp_path: Path) -> None:
    import json

    from typer.testing import CliRunner

    from stl_curator.cli import app

    raw = json.dumps({"Sun Release/Bits/Axe.stl": "Pack", "Sun Release/Body/Hand_L.stl": "Model"})
    mapping = tmp_path / "map.json"
    mapping.write_text(raw)
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text(json.dumps({"path": "Sun Release/cover.png"}))
    result = CliRunner().invoke(app, ["bits", str(mapping), "--inventory", str(inventory)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["references"] == ["Sun Release/cover.png"]
    assert mapping.read_text() == raw


def test_side_is_preserved_before_export_suffixes() -> None:
    pack = "Blue Release/Weapons/Iron_Fist_L_Standalone_Supported.stl"
    files = {pack: "Pack", "Blue Release/Hero/Iron_Fist_R.stl": "Hero"}
    assert not find_bits(files)
    assert not review_bits(files, [])
    files["Blue Release/Ally/Iron_Fist_Left.stl"] = "Ally"
    assert list(find_bits(files)["Pack"]) == ["Ally"]
    assert [row["model"] for row in review_bits(files, [])] == ["Ally"]


def test_partial_category_overlap_cannot_promote_a_named_pack() -> None:
    files = {
        "Humanoids/Orcs/Standalone Orcs Ironclad Weapons/Ironclad_Axe_L.stl": "Kit",
        "Humanoids/Orcs/Other Tribe/Hand_L.stl": "Other",
        "Humanoids/Orcs/Ironclad/Hand_L.stl": "Guard",
    }
    rows = review_bits(files, [])
    assert [(r["model"], r["basis"]) for r in rows] == [("Guard", "named range")]
