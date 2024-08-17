"""Actor registry bootstrap, admin rules and strict-mode enforcement."""

from __future__ import annotations

import unittest

from railora import actors, network
from railora.errors import ConflictError, ValidationError
from railora_fixtures import RailoraTestCase


class ActorTests(RailoraTestCase):
    def test_bootstrap_must_be_self_admin(self) -> None:
        with self.assertRaises(ValidationError):
            actors.register_actor(self.store, "sam", "pat", role="admin")
        with self.assertRaises(ValidationError):
            actors.register_actor(self.store, "sam", "sam", role="operator")
        admin = actors.register_actor(self.store, "sam", "sam", role="admin")
        self.assertEqual(admin.role, "admin")

    def test_registry_changes_need_admin(self) -> None:
        actors.register_actor(self.store, "sam", "sam", role="admin")
        actors.register_actor(self.store, "sam", "pat", role="operator")
        with self.assertRaises(ValidationError):
            actors.register_actor(self.store, "pat", "kim", role="viewer")
        with self.assertRaises(ConflictError):
            actors.register_actor(self.store, "sam", "pat", role="viewer")
        self.assertEqual(
            [a.name for a in actors.list_actors(self.store)], ["pat", "sam"]
        )

    def test_strict_mode_blocks_unregistered_and_viewers(self) -> None:
        actors.register_actor(self.store, "sam", "sam", role="admin")
        actors.register_actor(self.store, "sam", "vic", role="viewer")
        actors.set_strict_actors(self.store, "sam", enabled=True)
        with self.assertRaises(ValidationError) as caught:
            network.add_station(self.store, "mallory", "ALP", "Alpine", platforms=2)
        self.assertEqual(caught.exception.code, "actor_not_registered")
        with self.assertRaises(ValidationError) as caught:
            network.add_station(self.store, "vic", "ALP", "Alpine", platforms=2)
        self.assertEqual(caught.exception.code, "actor_read_only")
        station = network.add_station(self.store, "sam", "ALP", "Alpine", platforms=2)
        self.assertEqual(station.code, "ALP")
        actors.set_strict_actors(self.store, "sam", enabled=False)
        network.add_station(self.store, "mallory", "BRK", "Brookfield", platforms=1)

    def test_actor_identity_is_canonical(self) -> None:
        admin = actors.register_actor(self.store, " Sam ", "SAM", role="admin")
        self.assertEqual(admin.name, "sam")
        self.assertEqual(actors.get_actor(self.store, " sAm ").name, "sam")
        with self.assertRaises(ConflictError):
            actors.register_actor(self.store, "sam", "Sam", role="viewer")

    def test_case_variant_cannot_bypass_strict_or_segregation(self) -> None:
        from railora.errors import second_person

        actors.register_actor(self.store, "sam", "sam", role="admin")
        actors.register_actor(self.store, "sam", "vic", role="viewer")
        actors.set_strict_actors(self.store, "SAM", enabled=True)
        with self.assertRaises(ValidationError) as caught:
            network.add_station(self.store, "VIC", "ALP", "Alpine", platforms=2)
        self.assertEqual(caught.exception.code, "actor_read_only")
        network.add_station(self.store, " Sam ", "ALP", "Alpine", platforms=2)
        audit = self.store.fetchone(
            "SELECT actor FROM audit_log WHERE entity_id = 'ALP' ORDER BY id DESC"
        )
        self.assertIsNotNone(audit)
        self.assertEqual(audit["actor"], "sam")
        with self.assertRaises(ConflictError):
            second_person("SAM", "sam", "self-approval")

    def test_strict_mode_needs_admin_first(self) -> None:
        with self.assertRaises(ValidationError):
            actors.set_strict_actors(self.store, "sam", enabled=True)


if __name__ == "__main__":
    unittest.main()
