import time
from drivers import nav2_dds

def test_get_plan_returns_none_when_no_publisher():
    nav2_dds._plan, nav2_dds._plan_ts = None, 0.0
    assert nav2_dds.get_plan() is None

def test_get_plan_returns_fresh_data():
    nav2_dds._plan = {"frame_id": "map", "poses": [{"x": 1.0, "y": 2.0, "yaw": 0.0}]}
    nav2_dds._plan_ts = time.monotonic()
    out = nav2_dds.get_plan()
    assert out["frame_id"] == "map"
    assert out["poses"][0]["x"] == 1.0
    assert out["stale"] is False

def test_get_plan_marks_stale_past_threshold():
    nav2_dds._plan = {"frame_id": "map", "poses": []}
    nav2_dds._plan_ts = time.monotonic() - (nav2_dds.STALE_S + 1)
    out = nav2_dds.get_plan()
    assert out["stale"] is True

def test_get_navigation_health_reports_each_stream():
    nav2_dds._plan_ts = 0.0
    nav2_dds._costmap_ts = {"global": 0.0, "local": 0.0}
    nav2_dds._pose_ts = 0.0
    health = nav2_dds.get_navigation_health()
    assert health["plan"]["available"] is False
    assert health["pose"]["available"] is False
    assert health["global_costmap"]["available"] is False
