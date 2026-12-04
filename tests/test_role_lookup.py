"""Tests for resolving roles and principals of EntraID role assignments.

Regression: an active assignment whose role definition is not in the PIM role
catalogue (roleManagement/directory/roleDefinitions) raised a KeyError and
aborted the whole audit run. A null `principal` (deleted principal behind
expand=principal) is the same failure mode one line further on. Both must
degrade with a warning instead of crashing.
"""

import asyncio
from types import SimpleNamespace

from Audit_EntraID import audit_assignments, resolve_role_name
from functions.functions import get_assignments
from msgraph.generated.models.group import Group


ROLE_ID = "00cf5c54-4693-4f59-a0ac-ab79ef0a974d"
ROLE_DICT = {"11111111-1111-1111-1111-111111111111": {"display_name": "Global Reader"}}


class _FakeGraph:
    """Minimal stand-in for GraphAPI: only the fallback lookup is used here."""

    def __init__(self, objects=None):
        self.objects = objects or {}
        self.calls = []

    async def get_directory_object(self, object_id):
        self.calls.append(object_id)
        return self.objects.get(object_id)

    async def get_group_members_batch(self, group_ids, concurrency=5):
        return {}


def _assignment(role_definition_id, user="Alice"):
    return SimpleNamespace(
        role_definition_id=role_definition_id,
        principal=SimpleNamespace(display_name=user),
    )


# --- resolve_role_name ----------------------------------------------------


def test_known_role_comes_from_catalogue_without_graph_call():
    graph = _FakeGraph()
    name = asyncio.run(
        resolve_role_name(
            role_definition_id="11111111-1111-1111-1111-111111111111",
            role_dict=ROLE_DICT,
            graph_client=graph,
        )
    )
    assert name == "Global Reader"
    assert graph.calls == []


def test_unknown_role_falls_back_to_directory_object():
    graph = _FakeGraph(
        {ROLE_ID: SimpleNamespace(display_name="Microsoft 365 Support Engineer")}
    )
    name = asyncio.run(
        resolve_role_name(
            role_definition_id=ROLE_ID, role_dict=ROLE_DICT, graph_client=graph
        )
    )
    assert name == "Microsoft 365 Support Engineer"
    assert graph.calls == [ROLE_ID]


def test_unresolvable_role_falls_back_to_raw_id():
    graph = _FakeGraph()
    name = asyncio.run(
        resolve_role_name(
            role_definition_id=ROLE_ID, role_dict=ROLE_DICT, graph_client=graph
        )
    )
    assert name == ROLE_ID


# --- audit_assignments ----------------------------------------------------


def test_audit_survives_unknown_role_and_keeps_the_row():
    """The actual failure shape: one assignment with a role outside the catalogue."""
    graph = _FakeGraph(
        {ROLE_ID: SimpleNamespace(display_name="Microsoft 365 Support Engineer")}
    )
    assignments = [
        _assignment("11111111-1111-1111-1111-111111111111", user="Alice"),
        _assignment(ROLE_ID, user="Partner Technician"),
    ]
    table = asyncio.run(
        audit_assignments(
            assignments=assignments,
            role_dict=ROLE_DICT,
            graph_client=graph,
            pim_assignment_dict={},
        )
    )
    assert table == [
        {"Benutzer": "Alice", "Rolle": "Global Reader"},
        {"Benutzer": "Partner Technician", "Rolle": "Microsoft 365 Support Engineer"},
    ]
    # one fallback call per role id, not per assignment
    assert graph.calls == [ROLE_ID]


def test_unresolvable_role_reaches_the_table_as_raw_id():
    graph = _FakeGraph()
    table = asyncio.run(
        audit_assignments(
            assignments=[_assignment(ROLE_ID, user="Alice")],
            role_dict=ROLE_DICT,
            graph_client=graph,
            pim_assignment_dict={},
        )
    )
    assert table == [{"Benutzer": "Alice", "Rolle": ROLE_ID}]


def test_null_principal_is_recorded_by_id_instead_of_crashing():
    assignment = SimpleNamespace(
        role_definition_id="11111111-1111-1111-1111-111111111111",
        principal=None,
        principal_id="0227f7ea-251f-48bd-89ac-e95fbb65dc3f",
    )
    table = asyncio.run(
        audit_assignments(
            assignments=[assignment],
            role_dict=ROLE_DICT,
            graph_client=_FakeGraph(),
            pim_assignment_dict={},
        )
    )
    assert table == [
        {
            "Benutzer": "0227f7ea-251f-48bd-89ac-e95fbb65dc3f",
            "Rolle": "Global Reader",
        }
    ]


# --- get_assignments (the PIM side of the same audit) ---------------------


class _FakePim:
    def __init__(self, assignments):
        self._assignments = assignments

    async def get_role_eligibility_schedules(self):
        return self._assignments

    async def get_group_members_batch(self, group_ids, concurrency=5):
        return {}


def _pim_assignment(principal, role, role_definition_id="11111111-1111-1111-1111-111111111111"):
    role_definition = (
        None if role is None else SimpleNamespace(display_name=role)
    )
    return SimpleNamespace(
        principal=principal,
        role_definition=role_definition,
        role_definition_id=role_definition_id,
        principal_id=getattr(principal, "id", None),
    )


def test_get_assignments_skips_unresolvable_entries():
    group = Group()
    group.id = "g1"
    group.display_name = "Team"
    assignments = [
        _pim_assignment(group, "Owner"),
        _pim_assignment(None, "Owner"),
        _pim_assignment(SimpleNamespace(id="u2", display_name="Carol"), None),
    ]
    result = asyncio.run(get_assignments(_FakePim(assignments)))
    assert result == {"Owner": []}
