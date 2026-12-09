"""The gate's Cypher (rules/*.cypher, run unchanged by the daemon) on an embedded Relate store."""
from lanes.graph import rule


def seed(run, b_status="active"):
    run("CREATE (:Lane {name:'lane-a', status:'active'}), (:Lane {name:'lane-b', status:$s}), "
        "(:Lane {name:'lane-c', status:'active'})", s=b_status)
    run("CREATE (:Def {key:'sink::RouteSink', name:'RouteSink', unique:true}), (:Def {key:'route::Route', name:'Route', unique:true})")
    run("MATCH (b:Lane {name:'lane-b'}), (d:Def {key:'sink::RouteSink'}) "
        "CREATE (b)-[:CHANGES {kind:'rename', to:'sink::MatchedSink', file:'sink.rs'}]->(d)")
    run("MATCH (c:Lane {name:'lane-c'}), (d:Def {key:'route::Route'}) CREATE (c)-[:USES {file:'x.rs'}]->(d)")


def gate(run, lane, uses=(), changes=(), stale=()):
    return run(rule("collisions"), lane=lane, uses=list(uses), changes=list(changes), stale=list(stale))


def test_using_a_renamed_definition_is_a_collision(store):
    seed(store)
    rows = gate(store, "lane-a", uses=["sink::RouteSink"])
    assert [(r["other"], r["kind"], r["change"], r["to"]) for r in rows] == \
        [("lane-b", "uses-changed", "rename", "sink::MatchedSink")]


def test_changing_what_another_lane_uses_is_a_collision(store):
    seed(store)
    rows = gate(store, "lane-a", changes=["route::Route"])
    assert [(r["other"], r["kind"]) for r in rows] == [("lane-c", "changes-used")]


def test_both_lanes_changing_one_definition_collide(store):
    seed(store)
    assert [r["kind"] for r in gate(store, "lane-a", changes=["sink::RouteSink"])] == ["both-change"]


def test_no_overlap_no_collision(store):
    seed(store)
    assert gate(store, "lane-a", uses=["route::Route"]) == []
    assert gate(store, "lane-b", uses=["sink::RouteSink"]) == []   # a lane never collides with itself


def test_a_landed_lane_counts_only_until_you_rebase_onto_it(store):
    seed(store, b_status="landed")
    assert gate(store, "lane-a", uses=["sink::RouteSink"]) == []
    assert len(gate(store, "lane-a", uses=["sink::RouteSink"], stale=["lane-b"])) == 1


def test_deadlock_is_a_waits_for_cycle(store):
    seed(store)
    store("MATCH (a:Lane {name:'lane-a'}), (b:Lane {name:'lane-b'}) CREATE (a)-[:WAITS_FOR {hold:'h1'}]->(b)")
    assert store(rule("deadlock"), lane="lane-a") == []
    store("MATCH (a:Lane {name:'lane-a'}), (b:Lane {name:'lane-b'}) CREATE (b)-[:WAITS_FOR {hold:'h2'}]->(a)")
    assert store(rule("deadlock"), lane="lane-a")[0]["cycle"] == ["lane-a", "lane-b", "lane-a"]


def test_claim_key_is_unique(store):
    store("CREATE (:Claim {key:'sink::RouteSink', lane:'lane-a'})")
    try:
        store("CREATE (:Claim {key:'sink::RouteSink', lane:'lane-b'})")
    except Exception as e:  # Relate refuses the second claim
        assert "onstraint" in str(e) or "exists" in str(e) or "unique" in str(e).lower()
    else:
        raise AssertionError("a second Claim on the same key was accepted")
