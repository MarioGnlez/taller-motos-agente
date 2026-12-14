from taller_agent.data_check import run_checks


def test_data_files_are_valid():
    assert run_checks() == []
