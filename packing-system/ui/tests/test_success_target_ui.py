import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import yaml
import pytest
from PyQt5 import QtWidgets

import realtime_dashboard_v3_clean as dashboard


def test_header_offers_index_and_custom_fill_target(tmp_path, monkeypatch):
    monkeypatch.setattr(
        dashboard,
        "_start_local_wcs_receiver",
        lambda _project, _log: None,
    )
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = dashboard.IndustrialPackingWorkbenchClean(tmp_path)
    try:
        labels = [
            window.cmb_success_target.itemText(index)
            for index in range(window.cmb_success_target.count())
        ]
        values = [
            window.cmb_success_target.itemData(index)
            for index in range(window.cmb_success_target.count())
        ]
        assert labels == ["指数 192", "装箱率"]
        assert values == [("index",192.0),("fill_rate",0.85)]
        assert window.current_success_target() == {
            "mode": "index",
            "threshold": 192.0,
        }
        assert [
            window.cmb_shape_polish.itemText(index)
            for index in range(window.cmb_shape_polish.count())
        ] == ["快速", "标准", "强力"]
        assert window.current_shape_polish_level() == "standard"
    finally:
        window.close()
        app.processEvents()


def test_excel_temp_config_records_selected_success_target(tmp_path):
    project = tmp_path / "packing-system"
    project.mkdir()
    data_dir = tmp_path / "packing-workspace" / "data" / "ui_inputs"
    data_dir.mkdir(parents=True)
    excel = data_dir / "input.xlsx"
    excel.write_bytes(b"placeholder")
    base = project / "config" / "packing_config.yaml"
    base.parent.mkdir(parents=True)
    base.write_text("run_mode: normal\n", encoding="utf-8")

    generated = dashboard._write_ui_config(
        project,
        base,
        excel,
        "normal",
        success_target={"mode": "fill_rate", "threshold": 0.85},
        shape_polish_level="strong",
    )

    config = yaml.safe_load(generated.read_text(encoding="utf-8"))
    assert config["success_target"] == {
        "mode": "fill_rate",
        "threshold": 0.85,
        "loading_mode": "maximize",
    }
    assert config["constraints"]["shape_polish_level"] == "strong"
    assert config["constraints"]["shape_polish_seconds_per_pallet"] == 8.0


@pytest.mark.parametrize("max_ratio", [1.7, None])
def test_offline_config_records_height_ratio_override(tmp_path, max_ratio):
    project = tmp_path / "packing-system"
    project.mkdir()
    base = project / "packing_config.yaml"
    base.write_text("constraints:\n  max_box_height_ratio: 1.5\n", encoding="utf-8")

    generated = dashboard._write_orientation_config(
        project, base, ("LWH", "WLH"), max_box_height_ratio=max_ratio,
    )

    assert dashboard._load_yaml(generated)["constraints"] == {
        "allowed_box_orientations": ["LWH", "WLH"],
        "max_box_height_ratio": max_ratio,
    }
    assert dashboard._load_yaml(base)["constraints"]["max_box_height_ratio"] == 1.5
