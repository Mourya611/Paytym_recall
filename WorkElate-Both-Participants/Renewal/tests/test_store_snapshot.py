"""Unit tests for RecordStore and Snapshot access/time gates."""
import unittest

from renewal.models import Access, Document, Question, Staff, Task
from renewal.snapshot import build_snapshot
from renewal.store import RecordStore
from renewal.timeutil import parse_ts


def _make_base_store() -> RecordStore:
    store = RecordStore()
    store.apply(
        "staff",
        Staff(
            id="s_lead",
            org="TW",
            name="Leena",
            email="leena@tw.example",
            role="lead",
            active=True,
        ),
    )
    store.apply(
        "staff",
        Staff(
            id="s_buyer",
            org="TW",
            name="Arjun",
            email="arjun@tw.example",
            role="buyer",
            active=True,
        ),
    )
    store.apply(
        "tasks",
        Task(
            id="t1",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T10:00+05:30"),
            source="d_src",
            origin="m0",
            owner="s_buyer",
            due=parse_ts("2026-12-14T15:30+05:30"),
            title="Keep buses",
            summary="Summary",
        ),
    )
    store.apply(
        "documents",
        Document(
            id="d_src",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T09:00+05:30"),
            kind="agreement",
            title="Base",
            author="s_buyer",
            docket="dk1",
            parent=None,
            status="signed",
            effective=parse_ts("2026-12-14T09:00+05:30"),
            text="Schedule PN-N12.",
        ),
    )
    return store


class StoreAndSnapshotTests(unittest.TestCase):
    def test_access_grant_revoke_and_regrant(self):
        store = _make_base_store()
        store.apply("access", Access("a1", "TW", "r1", parse_ts("2026-12-14T11:00+05:30"), "s_lead", "grant"))
        store.apply("access", Access("a2", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"), "s_lead", "revoke"))
        store.apply("access", Access("a3", "TW", "r1", parse_ts("2026-12-14T13:00+05:30"), "s_lead", "grant"))

        # Before grant
        snap0 = build_snapshot(store, Question("q0", "TW", "s_lead", "t1", parse_ts("2026-12-14T10:59+05:30"), "?"))
        self.assertFalse(snap0.granted)
        self.assertIsNone(snap0.task)

        # At exact grant instant (inclusive)
        snap1 = build_snapshot(store, Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T11:00+05:30"), "?"))
        self.assertTrue(snap1.granted)

        # At exact revoke instant (exclusive -> denied!)
        snap2 = build_snapshot(store, Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:00+05:30"), "?"))
        self.assertFalse(snap2.granted)
        self.assertIsNone(snap2.task)
        self.assertEqual(snap2.documents, ())

        # At re-grant instant
        snap3 = build_snapshot(store, Question("q3", "TW", "s_lead", "t1", parse_ts("2026-12-14T13:00+05:30"), "?"))
        self.assertTrue(snap3.granted)

    def test_future_records_invisible_and_exact_instant_visible(self):
        store = _make_base_store()
        store.apply("access", Access("a1", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "s_lead", "grant"))
        store.apply(
            "documents",
            Document(
                id="d_future",
                org="TW",
                room="r1",
                at=parse_ts("2026-12-14T14:00+05:30"),
                kind="amendment",
                title="Future",
                author=None,
                docket="dk2",
                parent="d_src",
                status="signed",
                effective=parse_ts("2026-12-14T14:00+05:30"),
                text="Standby vehicles | INR 10,000 | month",
                series="B",
            ),
        )
        # Future record hidden at 13:59
        snap_before = build_snapshot(store, Question("q1", "TW", "s_lead", "t1", parse_ts("2026-12-14T13:59+05:30"), "?"))
        self.assertEqual([d.id for d in snap_before.documents], ["d_src"])

        # Visible at exact instant 14:00 (and via +00:00 offset)
        snap_exact = build_snapshot(store, Question("q2", "TW", "s_lead", "t1", parse_ts("2026-12-14T08:30+00:00"), "?"))
        self.assertEqual([d.id for d in snap_exact.documents], ["d_src", "d_future"])

    def test_other_org_with_same_ids_isolated(self):
        store = _make_base_store()
        store.apply("access", Access("a1", "TW", "r1", parse_ts("2026-12-14T10:00+05:30"), "s_lead", "grant"))
        # Same task id, room id, doc id in another org ZZ
        store.apply(
            "tasks",
            Task(
                id="t1",
                org="ZZ",
                room="r1",
                at=parse_ts("2026-12-14T09:00+05:30"),
                source="d_src",
                origin="m0",
                owner="s_other",
                due=parse_ts("2026-12-14T15:30+05:30"),
                title="Other org",
                summary="Other",
            ),
        )
        store.apply(
            "documents",
            Document(
                id="d_zz",
                org="ZZ",
                room="r1",
                at=parse_ts("2026-12-14T09:30+05:30"),
                kind="agreement",
                title="ZZ Base",
                author=None,
                docket="dk_zz",
                parent=None,
                status="signed",
                effective=parse_ts("2026-12-14T09:30+05:30"),
                text="Schedule ZZ-1.",
            ),
        )
        snap_tw = build_snapshot(store, Question("q_tw", "TW", "s_lead", "t1", parse_ts("2026-12-14T12:00+05:30"), "?"))
        self.assertTrue(snap_tw.granted)
        self.assertEqual([d.id for d in snap_tw.documents], ["d_src"])
        # Viewer from TW has no grant in ZZ
        snap_zz = build_snapshot(store, Question("q_zz", "ZZ", "s_lead", "t1", parse_ts("2026-12-14T12:00+05:30"), "?"))
        self.assertFalse(snap_zz.granted)

    def test_duplicate_and_conflicting_apply(self):
        store = _make_base_store()
        dup_doc = Document(
            id="d_src",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T09:00+05:30"),
            kind="agreement",
            title="Base",
            author="s_buyer",
            docket="dk1",
            parent=None,
            status="signed",
            effective=parse_ts("2026-12-14T09:00+05:30"),
            text="Schedule PN-N12.",
        )
        out_dup = store.apply("documents", dup_doc)
        self.assertEqual(out_dup.status, "duplicate")
        self.assertEqual(store.duplicate_count, 1)

        conflict_doc = Document(
            id="d_src",
            org="TW",
            room="r1",
            at=parse_ts("2026-12-14T09:00+05:30"),
            kind="agreement",
            title="Tampered",
            author="s_buyer",
            docket="dk1",
            parent=None,
            status="signed",
            effective=parse_ts("2026-12-14T09:00+05:30"),
            text="Schedule PN-N12.",
        )
        out_conf = store.apply("documents", conflict_doc)
        self.assertEqual(out_conf.status, "conflict")
        self.assertEqual(store.conflict_count, 1)
        # Original record not overwritten
        docs = store.query_room_until("documents", "TW", "r1", parse_ts("2026-12-14T12:00+05:30"))
        self.assertEqual(docs[0].title, "Base")


if __name__ == "__main__":
    unittest.main()
