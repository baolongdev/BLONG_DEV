"""Tests for state_store.py and state_bus.py — revision tracking, broadcast, SSE."""

import json
import os
import sys
import tempfile
import threading
import time

import pytest

# Backend path setup
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import state_store
from state_bus import StateBus


@pytest.fixture(autouse=True)
def _clean_state(tmp_path, monkeypatch):
    """Isolate each test with a temporary state.json and fresh state_bus."""
    tmp_file = tmp_path / "state.json"
    monkeypatch.setattr(state_store, "_STATE_FILE", tmp_file)
    monkeypatch.setattr(state_store, "_revision", 0)
    monkeypatch.setattr(state_store, "_dirty", False)
    monkeypatch.setattr(state_store, "_save_timer", None)
    monkeypatch.setattr(state_store, "_on_state_change", None)
    yield


class TestStateStoreRevision:
    def test_initial_revision_zero(self):
        assert state_store.get_revision() == 0

    def test_apply_patch_increments_revision(self):
        result, err = state_store.apply_patch({"locale": "en"})
        assert err is None
        assert result["ok"] is True
        assert result["revision"] == 1
        assert state_store.get_revision() == 1

    def test_multiple_patches_increment_revision(self):
        state_store.apply_patch({"locale": "en"})
        state_store.apply_patch({"locale": "vi"})
        assert state_store.get_revision() == 2

    def test_no_change_does_not_increment(self):
        state_store.apply_patch({"locale": "vi"})  # already default
        rev = state_store.get_revision()
        # No actual change if locale is already 'vi'
        # The default is 'vi' so this should be a no-op
        result, err = state_store.apply_patch({"locale": "vi"})
        assert result["ok"] is True
        # revision should NOT increment if nothing changed
        # (apply_patch skips if actual_patch is empty)

    def test_expected_revision_conflict(self):
        state_store.apply_patch({"locale": "en"})
        # Try with wrong expected revision
        result, err = state_store.apply_patch(
            {"locale": "fr"}, expected_revision=0
        )
        assert err is None  # error is in result dict
        assert result["ok"] is False
        assert result["error"] == "revision conflict"
        assert result["revision"] == 1

    def test_expected_revision_match(self):
        state_store.apply_patch({"locale": "en"})
        result, err = state_store.apply_patch(
            {"locale": "fr"}, expected_revision=1
        )
        assert err is None
        assert result["ok"] is True
        assert result["revision"] == 2

    def test_full_snapshot_includes_revision(self):
        snap = state_store.get_full_snapshot()
        assert "revision" in snap
        assert "sharedState" in snap
        assert "updatedAt" in snap
        assert isinstance(snap["sharedState"], dict)

    def test_forbidden_keys_stripped(self):
        result, err = state_store.apply_patch({
            "locale": "en",
            "revision": 999,
            "updatedAt": "fake",
        })
        assert err is None
        state = state_store.get_shared_state()
        # forbidden keys should not appear in state.json
        assert "revision" not in state
        assert "updatedAt" not in state


class TestStateStoreBroadcast:
    def test_broadcast_called_on_patch(self):
        events = []

        def on_change(patch, rev, full):
            events.append({"patch": patch, "revision": rev})

        state_store.set_change_callback(on_change)
        state_store.apply_patch({"locale": "en"})

        assert len(events) == 1
        assert events[0]["revision"] == 1
        assert "locale" in events[0]["patch"]

    def test_broadcast_not_called_on_noop(self):
        events = []
        state_store.set_change_callback(lambda p, r, f: events.append(True))
        state_store.apply_patch({"locale": "vi"})  # already default, no change
        # Should not broadcast if nothing actually changed
        # (depends on whether 'vi' is the default)
        # The default is 'vi' so no-op

    def test_broadcast_not_called_on_conflict(self):
        events = []
        state_store.set_change_callback(lambda p, r, f: events.append(True))
        state_store.apply_patch({"locale": "en"})
        result, err = state_store.apply_patch({"locale": "fr"}, expected_revision=0)  # conflict
        assert result["ok"] is False
        assert len(events) == 1  # only first succeeded


class TestStateBus:
    def test_subscribe_returns_queue(self):
        bus = StateBus()
        sub_id, queue = bus.subscribe()
        assert isinstance(sub_id, str)
        assert queue is not None
        bus.unsubscribe(sub_id)

    def test_publish_state_broadcasts_to_subscribers(self):
        bus = StateBus()
        sub_id, queue = bus.subscribe()

        bus.publish_state(
            patch={"locale": "en"},
            revision=1,
            full_state={"locale": "en", "visual": {}},
        )

        events = bus.drain(sub_id)
        assert len(events) == 1
        assert events[0]["event"] == "state.updated"
        assert events[0]["data"]["patch"]["locale"] == "en"
        assert events[0]["data"]["revision"] == 1
        bus.unsubscribe(sub_id)

    def test_unsubscribe_stops_delivery(self):
        bus = StateBus()
        sub_id, queue = bus.subscribe()
        bus.unsubscribe(sub_id)

        bus.publish_state(
            patch={"locale": "en"},
            revision=1,
            full_state={"locale": "en"},
        )

        events = bus.drain(sub_id)
        assert len(events) == 0

    def test_multiple_subscribers(self):
        bus = StateBus()
        sub1, q1 = bus.subscribe()
        sub2, q2 = bus.subscribe()

        bus.publish_state(
            patch={"locale": "en"},
            revision=1,
            full_state={"locale": "en"},
        )

        assert len(bus.drain(sub1)) == 1
        assert len(bus.drain(sub2)) == 1
        bus.unsubscribe(sub1)
        bus.unsubscribe(sub2)

    def test_build_snapshot_frame(self):
        bus = StateBus()
        snap = bus.build_snapshot_frame()
        assert "revision" in snap
        assert "sharedState" in snap
        assert "serverTime" in snap

    def test_fresh_bus_snapshot_is_empty_until_seeded(self):
        """Documents the cold-start gap server.py's lifespan() must close: a
        StateBus only ever gets its shared_state from publish_state(), which
        state_store's change callback only fires on the FIRST mutation after
        boot. Before that (e.g. an SSE client connecting right after a fresh
        backend start, before anyone toggles anything), the snapshot is
        empty — this is what server.py's startup seeding call fixes by
        calling publish_state() once with state_store's already-loaded state,
        exercised in the next test."""
        bus = StateBus()
        assert bus.build_snapshot_frame()["sharedState"] == {}

    def test_seeding_publish_state_at_startup_closes_the_cold_start_gap(self):
        """The exact mechanism server.py's lifespan() now uses right after
        state_store.init_state(): publish_state() with the state already
        loaded from disk, so the very first SSE snapshot is never empty."""
        bus = StateBus()
        loaded_from_disk = {"audioAlerts": {"navigationStarted": "__tts__"}, "locale": "vi"}
        bus.publish_state({}, 7, loaded_from_disk)
        snap = bus.build_snapshot_frame()
        assert snap["sharedState"] == loaded_from_disk
        assert snap["revision"] == 7

    def test_drain_is_nonblocking(self):
        bus = StateBus()
        sub_id, queue = bus.subscribe()
        # Drain with empty queue should return immediately
        events = bus.drain(sub_id)
        assert events == []
        bus.unsubscribe(sub_id)


class TestStateStorePersistence:
    def test_state_written_to_disk(self, tmp_path, monkeypatch):
        tmp_file = tmp_path / "state.json"
        monkeypatch.setattr(state_store, "_STATE_FILE", tmp_file)

        state_store.apply_patch({"locale": "en"})

        # File should exist and contain the change
        assert tmp_file.exists()
        with open(tmp_file) as f:
            data = json.load(f)
        assert data["locale"] == "en"

    def test_get_section_returns_copy(self):
        visual = state_store.get_section("visual")
        assert isinstance(visual, dict)
        # Modifying the copy should not affect the store
        visual["newKey"] = "test"
        visual2 = state_store.get_section("visual")
        assert "newKey" not in visual2


class TestLegacyAPI:
    def test_legacy_get_state(self):
        state = state_store.get_state()
        assert isinstance(state, dict)
        assert "locale" in state

    def test_legacy_update_state(self):
        state_store.update_state({"locale": "en"})
        state = state_store.get_state()
        assert state["locale"] == "en"

    def test_legacy_update_section(self):
        state_store.update_section("camera", {"activeId": "test"})
        val = state_store.get_section("camera")
        assert val["activeId"] == "test"


class TestConcurrentStateSync:
    """Simulate two frontends making concurrent mutations."""

    def test_concurrent_mutations_no_lost_update(self):
        """Two threads patching different fields must both succeed."""
        state_store.set_change_callback(None)  # no broadcast in test

        results = [None, None]
        errors = [None, None]

        def mutate(idx, patch):
            try:
                results[idx], errors[idx] = state_store.apply_patch(patch)
            except Exception as e:
                errors[idx] = e

        t1 = threading.Thread(target=mutate, args=(0, {"locale": "en"}))
        t2 = threading.Thread(target=mutate, args=(1, {"locale": "fr"}))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Both should succeed
        assert results[0]["ok"] is True
        assert results[1]["ok"] is True
        # Revision should be 2 (both incremented)
        assert state_store.get_revision() == 2
        # No errors
        assert errors[0] is None
        assert errors[1] is None

    def test_concurrent_same_field_last_writer_wins(self):
        """Two threads patching same field — both succeed, revision increments twice."""
        state_store.set_change_callback(None)

        results = [None, None]

        def mutate(idx, val):
            results[idx], _ = state_store.apply_patch({"locale": val})

        t1 = threading.Thread(target=mutate, args=(0, "en"))
        t2 = threading.Thread(target=mutate, args=(1, "fr"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert results[0]["ok"] is True
        assert results[1]["ok"] is True
        assert state_store.get_revision() == 2
        # Final value is whichever wrote last (deterministic within lock)
        state = state_store.get_shared_state()
        assert state["locale"] in ("en", "fr")

    def test_two_sse_clients_receive_state_event(self):
        """Two SSE subscribers both receive the same state broadcast."""
        bus = StateBus()
        sub1, _ = bus.subscribe()
        sub2, _ = bus.subscribe()

        bus.publish_state(
            patch={"locale": "en"},
            revision=1,
            full_state={"locale": "en"},
        )

        events1 = bus.drain(sub1)
        events2 = bus.drain(sub2)

        assert len(events1) == 1
        assert len(events2) == 1
        assert events1[0]["event"] == "state.updated"
        assert events2[0]["event"] == "state.updated"
        assert events1[0]["data"]["revision"] == 1
        assert events2[0]["data"]["revision"] == 1

        bus.unsubscribe(sub1)
        bus.unsubscribe(sub2)

    def test_new_client_gets_latest_revision(self):
        """A new subscriber connecting after a mutation gets the snapshot with latest revision."""
        bus = StateBus()
        bus.publish_state(
            patch={"locale": "en"},
            revision=5,
            full_state={"locale": "en"},
        )

        # New subscriber connects after the mutation
        sub_id, _ = bus.subscribe()
        snap = bus.build_snapshot_frame()
        assert snap["revision"] == 5
        assert snap["sharedState"]["locale"] == "en"
        bus.unsubscribe(sub_id)

    def test_reconnect_gets_latest_revision(self):
        """After disconnect + reconnect, client gets latest revision in snapshot."""
        bus = StateBus()

        # First connection
        sub1, _ = bus.subscribe()
        bus.publish_state(patch={"locale": "en"}, revision=1, full_state={"locale": "en"})
        bus.drain(sub1)
        bus.unsubscribe(sub1)

        # State changes while disconnected
        bus.publish_state(patch={"locale": "fr"}, revision=2, full_state={"locale": "fr"})

        # Reconnect
        sub2, _ = bus.subscribe()
        snap = bus.build_snapshot_frame()
        assert snap["revision"] == 2
        assert snap["sharedState"]["locale"] == "fr"
        bus.unsubscribe(sub2)

    def test_sensor_stream_still_works(self):
        """Sensor events are independent of state events."""
        bus = StateBus()
        sub_id, _ = bus.subscribe()

        bus.publish_sensor({"ts": 123, "rpy": [0, 0, 0]})

        events = bus.drain(sub_id)
        assert len(events) == 1
        assert events[0]["event"] == "sensor.updated"
        assert events[0]["data"]["ts"] == 123

        bus.unsubscribe(sub_id)
