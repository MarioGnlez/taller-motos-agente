from taller_agent import drafts
from taller_agent.demo import clear_demo, seed_demo
from taller_agent.schemas import Estado


def test_seed_demo_creates_drafts_in_every_state(tmp_path):
    count = seed_demo(tmp_path)
    states = {row["estado"] for row in drafts.list_drafts(tmp_path)}
    assert count == 6
    assert {Estado.PENDIENTE_REVISION, Estado.APROBADO, Estado.EDITADO, Estado.RECHAZADO} <= {
        Estado(s) for s in states
    }


def test_seed_demo_is_idempotent_and_keeps_real_drafts(tmp_path):
    seed_demo(tmp_path)
    seed_demo(tmp_path)
    assert len(drafts.list_drafts(tmp_path)) == 6
    assert clear_demo(tmp_path) == 6
    assert drafts.list_drafts(tmp_path) == []
