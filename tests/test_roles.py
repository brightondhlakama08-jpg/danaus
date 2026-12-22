# SPDX-License-Identifier: GPL-2.0-or-later
"""Layer roles, Colour points by and the sensitive places warning."""

from pathlib import Path

import pytest
from qgis.core import QgsProject, QgsRasterLayer, QgsVectorLayer

from danaus import roles

PRACTICE = Path(__file__).resolve().parent / "fixtures" / "rukato"
CSV = PRACTICE / "data" / "water_points.csv"


def points_from_csv():
    uri = (
        f"file:///{CSV.as_posix()}?delimiter=,&xField=_gps_longitude&yField=_gps_latitude"
        "&crs=EPSG:4326"
    )
    layer = QgsVectorLayer(uri, "water_points", "delimitedtext")
    assert layer.isValid()
    return layer


def memory(kind, name, fields=""):
    return QgsVectorLayer(f"{kind}?crs=EPSG:4326{fields}", name, "memory")


@pytest.mark.parametrize(
    ("kind", "name", "role"),
    [
        ("Polygon", "rukato_wards", roles.BOUNDARY),
        ("Polygon", "District", roles.BOUNDARY),
        ("Polygon", "flood_zone", roles.ZONE),
        ("Polygon", "Wetland", roles.ZONE),
        ("LineString", "monitoring_trip", roles.ROUTE),
        ("LineString", "rivers", roles.LINES),
        ("Point", "water_points", roles.POINTS),
        ("MultiPolygon", "Project area", roles.BOUNDARY),
    ],
)
def test_suggest_from_geometry_and_name(qgis_app, kind, name, role):
    assert roles.suggest_role(memory(kind, name)) == role


def test_xyz_and_wms_layers_are_background(qgis_app):
    xyz = QgsRasterLayer("type=xyz&url=https://tile.example/{z}/{x}/{y}.png", "Basemap", "wms")
    assert roles.suggest_role(xyz) == roles.BACKGROUND


def test_a_table_gets_no_role(qgis_app):
    assert roles.suggest_role(QgsVectorLayer("None", "table", "memory")) == ""


def test_suggestions_match_the_practice_project(qgis_app):
    """The practice project already stores roles. Suggestions must agree with them."""
    project = QgsProject()
    assert project.read(str(PRACTICE / "rukato_practice.qgz"))
    stored = {}
    for layer in project.mapLayers().values():
        stored[layer.name()] = roles.role_of(layer)
        assert roles.suggest_role(layer) == stored[layer.name()], layer.name()
    assert stored == {
        "services": "Points", "roads": "Lines", "rivers": "Lines",
        "rukato_wards": "Boundary", "district": "Boundary", "OpenStreetMap": "Background",
    }


def test_one_layer_one_role_and_only_known_roles(qgis_app):
    layer = memory("Point", "a")
    roles.set_role(layer, roles.POINTS)
    roles.set_role(layer, roles.ZONE)
    assert roles.role_of(layer) == roles.ZONE
    with pytest.raises(ValueError):
        roles.set_role(layer, "Pins")
    layer.setCustomProperty("danaus/role", "nonsense")
    assert roles.role_of(layer) == ""


def test_assign_missing_keeps_the_authors_choice(qgis_app):
    mine = memory("Point", "a")
    roles.set_role(mine, roles.ZONE)
    blank = memory("Point", "b")
    changed = roles.assign_missing([mine, blank])
    assert changed == [blank]
    assert roles.role_of(mine) == roles.ZONE and roles.role_of(blank) == roles.POINTS


def test_role_is_saved_with_the_project(project, tmp_path):
    layer = memory("Point", "a")
    project.addMapLayer(layer)
    roles.set_role(layer, roles.ROUTE)
    path = tmp_path / "p.qgz"
    project.write(str(path))
    project.clear()
    project.read(str(path))
    assert roles.role_of(next(iter(project.mapLayers().values()))) == roles.ROUTE


def test_colour_points_by_status_keeps_meaning(qgis_app):
    layer = points_from_csv()
    assert roles.colour_points_by(layer, "status") == 3
    renderer = layer.renderer()
    pairs = {c.value(): c.symbol().color().name().upper() for c in renderer.categories()}
    assert pairs == {"working": "#6E9A44", "needs_repair": "#E3B23C", "broken": "#B7441D"}
    assert [c.label() for c in renderer.categories()] == ["Working", "Needs repair", "Broken"]


def test_more_values_than_colours_share_one_grey(qgis_app):
    layer = points_from_csv()
    count = roles.colour_points_by(layer, "wp_name", roles.DEFAULT_PALETTE)
    colours = [c.symbol().color().name().upper() for c in layer.renderer().categories()]
    assert count == len(roles.DEFAULT_PALETTE) + 1
    assert colours[-1] == roles.OTHER_COLOUR
    assert len(set(colours)) == len(colours)  # no colour reused


def test_unknown_field_is_refused(qgis_app):
    with pytest.raises(ValueError):
        roles.colour_points_by(points_from_csv(), "nope")


@pytest.mark.parametrize("name", ["GBV shelters", "safe_house_list", "Survivor support"])
def test_sensitive_points_layer_warns(qgis_app, name):
    layer = memory("Point", name)
    roles.set_role(layer, roles.POINTS)
    assert "Zone at ward level" in roles.sensitive_warning(layer)


def test_sensitive_field_name_warns(qgis_app):
    layer = memory("Point", "services", "&field=is_safe_house:integer")
    roles.set_role(layer, roles.POINTS)
    assert roles.sensitive_warning(layer)


def test_shown_as_a_zone_there_is_no_warning(qgis_app):
    layer = memory("Polygon", "Shelter catchment")
    roles.set_role(layer, roles.ZONE)
    assert roles.sensitive_warning(layer) == ""
    plain = memory("Point", "water_points")
    roles.set_role(plain, roles.POINTS)
    assert roles.sensitive_warning(plain) == ""


def test_panel_lists_layers_sets_roles_and_colours(qgis_parent, project):
    from danaus.ui.roles_panel import RolesPanel

    wards = memory("Polygon", "rukato_wards")
    points = points_from_csv()
    project.addMapLayers([wards, points])
    panel = RolesPanel(project, qgis_parent)
    assert panel.toggle.text() == "Layer roles"
    assert panel.combos[wards.id()].currentData() == roles.BOUNDARY
    assert panel.combos[points.id()].currentData() == roles.POINTS
    assert panel.colour_label.text() == "Colour points by"

    combo = panel.combos[wards.id()]
    combo.setCurrentIndex(combo.findData(roles.ZONE))
    panel._set(wards, combo)
    assert roles.role_of(wards) == roles.ZONE

    panel.colour_by.setCurrentIndex(panel.colour_by.findData("status"))
    panel._colour()
    assert points.renderer().classAttribute() == "status"
    assert panel.colour_by.findData("_uuid") < 0  # Kobo system fields aren't offered
    panel.disconnect_project()


def test_panel_shows_the_sensitive_warning(qgis_parent, project):
    from danaus.ui.roles_panel import RolesPanel

    project.addMapLayer(memory("Point", "Safe house"))
    panel = RolesPanel(project, qgis_parent)
    assert not panel.warning.isHidden()
    assert "Zone at ward level" in panel.warning.text()
    panel.disconnect_project()


def test_a_layer_added_later_gets_a_role_straight_away(qgis_app, project):
    from qgis.core import QgsVectorLayer

    from danaus.ui.roles_panel import RolesPanel

    panel = RolesPanel(project)
    layer = QgsVectorLayer("Point?crs=EPSG:4326", "Taps", "memory")
    project.addMapLayer(layer)
    assert layer.id() in panel.combos
    assert roles.role_of(layer) == roles.POINTS
    panel.disconnect_project()
