import asyncio

import pytest

from backend.tests.graph.test_writing import ledger as sample_ledger
from backend.tests.sync.test_sync import two_backends
from verstehen.graph.deletion import delete_node_traces
from verstehen.graph.model import get_graph
from verstehen.graph.writing import EditIdea, MergeIdeas, edit_idea, merge_ideas
from verstehen.store.graph import GraphNode, GraphStore
from verstehen.store.sync import SyncChange


def test_two_devices_converge_after_edit_and_merge_with_kept_identity_first(tmp_path):
    async def run():
        async with two_backends(tmp_path) as (server, laptop, token):
            sync = laptop.state.sync_service
            await sync.configure("http://server.local", token)
            local, remote = (
                GraphStore(laptop.state.database),
                GraphStore(server.state.database),
            )
            async with local.transaction() as graph:
                sample = sample_ledger()
                graph.nodes, graph.chains = sample.nodes, sample.chains
            await sync.sync_now()
            async with local.transaction() as graph:
                edit_idea(
                    graph,
                    EditIdea(
                        kind="edit_idea", node_id="n_a", statement="Edited identity"
                    ),
                )
                merge_ideas(
                    graph,
                    MergeIdeas(kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"]),
                )
            await sync.sync_now()
            await sync.sync_now()
            left, right = await local.read(), await remote.read()
            assert {n.id: n for n in get_graph(left).nodes} == {
                n.id: n for n in get_graph(right).nodes
            }
            assert get_graph(left).chains == get_graph(right).chains
            kept = next(n for n in right.nodes if n.id == "n_a")
            assert kept.statement == "Edited identity" and kept.name == "A"
            assert (
                "Second"
                in next(n for n in get_graph(right).nodes if n.id == "n_a").aliases
            )
            async with laptop.state.database.read() as connection:
                async with connection.execute(
                    "SELECT entity, op FROM sync_log WHERE entity IN ('graph_nodes', 'graph_node_links')"
                ) as cursor:
                    changes = [tuple(row) for row in await cursor.fetchall()]
            assert ("graph_nodes", "delete") in changes and (
                "graph_node_links",
                "upsert",
            ) in changes

    asyncio.run(run())


@pytest.mark.parametrize("operation", ["merge", "delete"])
def test_late_peer_link_can_recreate_a_removed_half_node_current_protocol_limitation(
    tmp_path,
    operation,
):
    async def run():
        async with two_backends(tmp_path) as (server, laptop, token):
            sync = laptop.state.sync_service
            await sync.configure("http://server.local", token)
            local = GraphStore(laptop.state.database)
            async with local.transaction() as graph:
                graph.nodes = sample_ledger().nodes
            await sync.sync_now()
            async with local.transaction() as graph:
                if operation == "merge":
                    merge_ideas(
                        graph,
                        MergeIdeas(
                            kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"]
                        ),
                    )
                else:
                    delete_node_traces(graph, "n_b")
            await sync.sync_now()
            link = GraphNode(
                id="n_b", name="Late wording", statement="A delayed assertion"
            )
            change = SyncChange(
                change_seq=0,
                origin_device_id="offline-peer",
                origin_seq=1,
                entity="graph_node_links",
                entity_id="late-link",
                op="upsert",
                payload={
                    "sync_id": "late-link",
                    "payload": link.model_dump(mode="json"),
                },
                created_at="2026-12-11T00:00:00Z",
            )
            await server.state.sync_store.apply_server_push(
                [change], origin_device_id="offline-peer"
            )
            await sync.sync_now()
            assert "n_b" in {n.id for n in get_graph(await local.read()).nodes}

    asyncio.run(run())
