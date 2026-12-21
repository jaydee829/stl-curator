"""Private source metadata must stay separate from download and ownership decisions."""

from stl_curator.source_recovery import recover


def test_guest_maker_and_competing_sources() -> None:
    name = "Elven Archer Sultry.stl"
    local = {"A": {"Elves/" + name: 42, "Elves/Base.stl": 10}}
    gift = {"creator": "AVG", "guest": "Guest Studio", "name": name.lower(), "bytes": 42}
    assert recover(local, [gift])["A"]["credits"] == {"Guest Studio": ["Elves/" + name]}
    assert recover(local, [gift, dict(gift, guest="AG")])["A"]["conflict"]
    assert (
        recover(local, [dict(gift, guest="AG"), dict(gift, guest="Artisan Guild")])["A"]["conflict"]
        is False
    )


def test_shared_parts_and_size_collisions_do_not_identify_models() -> None:
    names = [
        "Base.stl",
        "Round Base 32mm.stl",
        "Arm Left Supported.stl",
        "Elven Archer.lys",
        "Elven Archer.stl",
    ]
    local = {"A": dict.fromkeys(names, 42)}
    refs = [
        {"creator": "AG", "name": n, "bytes": 42}
        for n in names[:3] + ["Other Sculpt.stl", "Elven Archer.obj"]
    ]
    assert recover(local, refs) == {}
    assert recover(local, [dict(refs[0], name=names[-1], bytes=0)]) == {}


def test_pose_pairs_require_same_model_and_note() -> None:
    a = "Folk/Elf Archer_Adventuring.stl"
    b = "Folk/Supported/Elf_Archer_Storytelling_supported.lys"
    assert recover({"A": {a: 1}, "B": {b: 1}}, []) == {}
    assert recover({"A": {a: 1, b.replace("Elf", "Orc"): 2}}, []) == {}
    result = recover({"A": {a: 1, b: 2}}, [])["A"]
    assert result["paired_poses"] == {"elf archer": [a, b]}
    assert result["credits"] == {}
