"""What somebody sees first: the guided tour, the layers and the advice on a change."""

import pytest

from codeatlas.analysis.report import verdict
from codeatlas.indexing.samples import SAMPLES, read
from codeatlas.views.architecture import architecture, tiers
from codeatlas.views.tour import tour


@pytest.fixture(scope="module")
def graphs(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CODEATLAS_DATA", str(tmp_path_factory.mktemp("data")))
        yield {
            name: read(SAMPLES[name])
            for name in ("sample-carddemo", "sample-shop", "sample-payroll")
        }


def test_a_file_has_one_layer_everywhere(graphs):
    """CardDemo's screens were called business logic by the city alone."""
    graph = graphs["sample-carddemo"]
    layers = tiers(graph)
    assert layers["cbl/COSGN00C.cbl"] == "interface"
    assert layers["cbl/CBACT04C.cbl"] == "service"
    drawn = {
        graph.nodes[c.node_id].path: c.tier
        for c in architecture(graph, full=True).components
        if c.tier in ("interface", "service", "data", "shared")
        and c.node_id in graph.nodes
        and graph.nodes[c.node_id].path
    }
    assert drawn
    assert all(layers[path] == tier for path, tier in drawn.items())


@pytest.mark.parametrize("name", ["sample-carddemo", "sample-shop", "sample-payroll"])
def test_the_tour_starts_at_a_door_and_ends_at_the_data(graphs, name):
    graph = graphs[name]
    stops = tour(graph)
    assert 3 <= len(stops) <= 5
    assert len({s.id for s in stops}) == len(stops)
    assert graph.nodes[stops[0].id].is_entry_point
    assert graph.nodes[stops[-1].id].kind in ("table", "datafile")
    assert all(s.title and s.note.endswith(".") for s in stops)
    assert not [s for s in stops if graph.nodes[s.id].layer == "test"]


def test_advice_on_simple_code_says_how_much_relies_on_it():
    alone = verdict("Low", 0, 0, 1)
    few = verdict("Low", 2, 0, 1)
    many = verdict("Low", 135, 0, 3)
    assert len({alone, few, many}) == 3
    assert "135" in many and "ittle depends" not in many
    assert "ittle depends" in few
