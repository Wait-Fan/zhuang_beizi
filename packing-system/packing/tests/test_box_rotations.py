from itertools import permutations

import pytest

from run_packing import build_workflow
from src.config import ConstraintConfig
from src.packing import BeamSearchPacker, build_centered_single_box_solution


AXES = ("length", "width", "height")
INPUT_SIZE = (40, 60, 100)


def _box():
    return dict(zip(AXES, INPUT_SIZE), id="box-1", weight=1.0,
                min_pack_multiple=1.0)


@pytest.mark.parametrize("size", list(permutations(INPUT_SIZE)))
def test_beam_and_single_box_fallback_consider_every_orientation(size):
    pallet = dict(zip(AXES, (size[0] + 2, size[1] + 2, size[2])))
    box = _box()
    config = ConstraintConfig(
        allow_box_rotation_3d=True, suction_reachability_enabled=False,
    )
    packer = BeamSearchPacker(pallet, constraint_config=config)
    packed, rest = packer.pack([box], num_restarts=1, random_seed=42)
    centered = build_centered_single_box_solution([box], pallet, constraint_config=config)

    assert rest == []
    for placement in (packed[0], centered[0]):
        assert tuple(placement[f"raw_{axis}"] for axis in AXES) == size
        assert tuple(placement[axis] for axis in AXES) == (
            size[0] + 2, size[1] + 2, size[2],
        )
    assert tuple(box[axis] for axis in AXES) == INPUT_SIZE


def test_rotation_disabled_keeps_fixed_beam_orientation():
    pallet = {"length": 102, "width": 62, "height": 40}
    box = _box()
    config = ConstraintConfig(suction_reachability_enabled=False)
    packed, rest = BeamSearchPacker(pallet, constraint_config=config).pack([box])
    assert packed == []
    assert rest == [box]


@pytest.mark.parametrize("orientation", ["LWH", "LHW", "WLH", "WHL", "HLW", "HWL"])
def test_selected_orientation_reaches_workflow_and_single_box_fallback(orientation):
    source = dict(zip("LWH", INPUT_SIZE))
    expected = tuple(source[axis] for axis in orientation)
    pallet = dict(zip(AXES, (expected[0] + 2, expected[1] + 2, expected[2])))
    box = dict(_box(), pallet_type="TEST", sales_order_no="ORDER", pallet_dims=pallet)
    config = ConstraintConfig.from_dict({
        "allowed_box_orientations": [orientation],
        "suction_reachability_enabled": False,
        "shape_polish_enabled": False,
    })
    assert config.allowed_box_orientations == (orientation,)
    packed, rest = BeamSearchPacker(pallet, constraint_config=config).pack([box])
    centered = build_centered_single_box_solution([box], pallet, constraint_config=config)
    workflow = build_workflow(constraint_config=config)
    workflow._report_persister = None
    report = workflow.run_with_boxes([box])
    assert rest == []
    for placement in (packed[0], centered[0], report["pallets"][0]["packed_items"][0]):
        assert tuple(placement[f"raw_{axis}"] for axis in AXES) == expected


def test_orientation_selection_survives_repack_and_equal_edges():
    from src.utils.dimensions import box_orientations
    from src.utils.helpers import repack_ready_item

    box = dict(length=40, width=40, height=60, id="box-1", weight=1.0)
    pallet = dict(length=100, width=100, height=100)
    config = ConstraintConfig.from_dict({
        "allowed_box_orientations": ["WHL", "LHW"],
        "suction_reachability_enabled": False,
    })
    assert list(box_orientations(box, allowed_orientations=config.allowed_box_orientations)) == [
        dict(length=40, width=60, height=40),
    ]
    first = build_centered_single_box_solution([box], pallet, constraint_config=config)[0]
    second = build_centered_single_box_solution(
        [repack_ready_item(first)], pallet, constraint_config=config
    )[0]
    assert tuple(second[f"raw_{axis}"] for axis in AXES) == (40, 60, 40)


def test_unselected_orientation_cannot_be_used_to_fit_a_box():
    pallet = dict(length=102, width=62, height=40)
    config = ConstraintConfig(
        allowed_box_orientations=("LWH", "WLH"), suction_reachability_enabled=False,
    )
    box = _box()
    packed, rest = BeamSearchPacker(pallet, constraint_config=config).pack([box])
    assert packed == []
    assert rest == [box]
    assert build_centered_single_box_solution([box], pallet, constraint_config=config) == []


@pytest.mark.parametrize("selection", [[], ["XXX"], "LWH"])
def test_invalid_orientation_selection_is_reported(selection):
    with pytest.raises(ValueError, match="allowed_box_orientations"):
        ConstraintConfig.from_dict({"allowed_box_orientations": selection})


def test_workflow_outputs_side_placement_with_original_configured_main_packer():
    pallet = {"length": 102, "width": 62, "height": 40}
    box = dict(_box(), pallet_type="TEST", sales_order_no="ORDER", pallet_dims=pallet)
    config = ConstraintConfig(
        main_packer="gcp", allow_box_rotation_3d=True,
        suction_reachability_enabled=False, shape_polish_enabled=False,
    )
    workflow = build_workflow(constraint_config=config)
    workflow._report_persister = None
    report = workflow.run_with_boxes([box])
    items = [item for plan in report["pallets"] for item in plan["packed_items"]]
    assert [item["id"] for item in items] == [box["id"]]
    assert tuple(items[0][f"raw_{axis}"] for axis in AXES) == (100, 60, 40)
    assert tuple(items[0][axis] for axis in AXES) == (102, 62, 40)


def test_narrow_beam_keeps_first_box_orientations():
    pallet = dict(zip(AXES, (120, 100, 100)))
    boxes = [dict(zip(AXES, (100, 80, 60)), id=f"box-{i}", weight=1.0)
             for i in range(2)]
    config = ConstraintConfig(
        allow_box_rotation_3d=True, suction_reachability_enabled=False,
        xy_tolerance=0,
    )
    packed, rest = BeamSearchPacker(pallet, constraint_config=config).pack(
        boxes, num_restarts=1, beam_width=1, candidate_limit=1, random_seed=42,
    )
    assert rest == []
    assert len(packed) == 2


def test_rotating_a_box_does_not_bypass_heavier_below_constraint():
    from src.geometry.constraint_validator import validate_pallet_constraints
    from src.packing.incremental_gate import incremental_pallet_ok

    pallet = dict(zip(AXES, (100, 100, 200)))
    light = dict(zip(AXES, (100, 90, 100)), id="light", weight=1.0,
                 position={"x": 0, "y": 0, "z": 0})
    heavy = dict(zip(AXES, (100, 100, 90)), id="heavy", weight=2.0,
                 position={"x": 0, "y": 0, "z": 100})
    config = ConstraintConfig(
        allow_box_rotation_3d=True, suction_reachability_enabled=False,
        xy_tolerance=0,
    )
    result = validate_pallet_constraints(
        {"packed_items": [light, heavy]}, pallet, constraint_config=config,
    )
    assert any(v["type"] == "same_size_heavier_below" for v in result["violations"])
    assert not incremental_pallet_ok(heavy, [light], pallet, constraint_config=config)


def test_incremental_repacking_does_not_add_tolerance_twice():
    from src.incremental.service import run_incremental_packing

    pallet = {"length": 102, "width": 62, "height": 40}
    box = dict(_box(), pallet_type="MH423C", sales_order_no="ORDER", pallet_dims=pallet)
    config = ConstraintConfig(
        allow_box_rotation_3d=True, suction_reachability_enabled=False,
        shape_polish_enabled=False,
    )

    def workflow_factory():
        workflow = build_workflow(constraint_config=config)
        workflow._report_persister = None
        return workflow

    result = run_incremental_packing([box], [], workflow_factory)
    assert result.initial_repack_box_count == 1
    (item,) = [item for plan in result.report["pallets"] for item in plan["packed_items"]]
    assert tuple(item[axis] for axis in AXES) == (102, 62, 40)


@pytest.mark.parametrize(
    "size,pallet_size,expected",
    [
        ((40, 100, 60), (42, 62, 100), None),  # side ratio 2.5
        ((60, 90, 80), (82, 62, 90), (80, 60, 90)),  # side ratio 1.5
        ((40, 60, 100), (42, 62, 100), None),  # original height also exceeds limit
    ],
)
def test_box_orientation_ratio_limit(size, pallet_size, expected):
    box = dict(zip(AXES, size), id="box-1", weight=1.0)
    pallet = dict(zip(AXES, pallet_size))
    config = ConstraintConfig(
        allow_box_rotation_3d=True, max_box_height_ratio=1.5,
        suction_reachability_enabled=False,
    )

    packer = BeamSearchPacker(pallet, constraint_config=config)
    packed, rest = packer.pack([box], num_restarts=1, random_seed=42)
    centered = build_centered_single_box_solution([box], pallet, constraint_config=config)
    assert rest == ([box] if expected is None else [])

    for result in (packed, centered):
        actual = tuple(result[0][f"raw_{axis}"] for axis in AXES) if result else None
        assert actual == expected


def test_workflow_lays_flat_a_box_with_a_tall_original_orientation():
    pallet = dict(zip(AXES, (1440, 2240, 720)))
    box = dict(zip(AXES, (140, 440, 580)), id=1030, weight=1.0,
               min_pack_multiple=1.0, pallet_type="TEST",
               sales_order_no="ORDER", pallet_dims=pallet)
    config = ConstraintConfig(
        allow_box_rotation_3d=True, max_box_height_ratio=1.5,
        suction_reachability_enabled=False, shape_polish_enabled=False,
    )
    workflow = build_workflow(constraint_config=config)
    workflow._report_persister = None

    report = workflow.run_with_boxes([box])

    (placement,) = [item for pallet in report["pallets"] for item in pallet["packed_items"]]
    assert placement["id"] == 1030
    assert placement["raw_height"] == 140
    assert sorted(placement[f"raw_{axis}"] for axis in AXES[:2]) == [440, 580]


def test_height_ratio_is_a_final_and_incremental_constraint():
    from src.geometry.constraint_validator import validate_pallet_constraints
    from src.packing.incremental_gate import incremental_pallet_ok

    pallet = dict(zip(AXES, (1440, 2240, 720)))
    box = dict(zip(AXES, (142, 442, 580)), id=1030, weight=1.0,
               raw_length=140, raw_width=440, raw_height=580,
               position={"x": 0, "y": 0, "z": 0})
    config = ConstraintConfig(
        max_box_height_ratio=1.5, suction_reachability_enabled=False,
    )

    result = validate_pallet_constraints(
        {"packed_items": [box]}, pallet, constraint_config=config,
    )

    assert any(v["type"] == "box_height_ratio" for v in result["violations"])
    assert not incremental_pallet_ok(box, [], pallet, constraint_config=config)



def test_beam_candidate_limit_preserves_ranking_with_fewer_geometry_checks(monkeypatch):
    import random

    pallet = dict(zip(AXES, (300, 300, 200)))
    config = ConstraintConfig(
        allow_box_rotation_3d=True, max_box_height_ratio=1.5,
        suction_reachability_enabled=False, xy_tolerance=0,
    )
    packer = BeamSearchPacker(pallet, constraint_config=config)
    placed = [dict(zip(AXES, (80, 80, 80)), id="base", weight=1.0,
                   position={"x": 0, "y": 0, "z": 0})]
    count = 0
    bounds_check = packer.placement_validator.is_within_bounds

    def counted_bounds(point, dims):
        nonlocal count
        count += 1
        return bounds_check(point, dims)

    monkeypatch.setattr(packer.placement_validator, "is_within_bounds", counted_bounds)
    full = packer._generate_feasible_candidates(_box(), placed, random.Random(7))
    full_count, count = count, 0
    limited = packer._generate_feasible_candidates(
        _box(), placed, random.Random(7), candidate_limit=1,
    )

    assert len(full) > 1
    assert limited == sorted(full, key=lambda candidate: candidate["score"])[:1]
    assert count < full_count
