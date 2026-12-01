"""Audit accepted-store snoop, refill and synchronized instruction visibility evidence."""
import json

from audit_hv_sail_fixture import check_fixture
from audit_instruction_fetch_parcels import load_model
from run_fencei_selfmod_contract import FOLDER, cases, fixture, verifier
from sim_runner import ROOT, dump, sha, source_inputs


def main():
    fixture_path = 'scripts/run_fencei_selfmod_contract.py'
    fence_report = (FOLDER / 'report.json').relative_to(ROOT).as_posix()
    atomic_report = 'out/regression/rv23_instruction_fetch_atomic_tb/report.json'
    memory_report = 'out/verification.json'
    memory_log = 'out/rv23_memory_tb_simulation.log'
    expected_rtl = source_inputs((ROOT / 'rtl/filelist.f').read_text().splitlines())

    fence = json.loads((ROOT / fence_report).read_bytes())
    assert all(fence['model']['inputs'].get(path) == digest for path, digest in expected_rtl.items())
    plan = cases()
    patched = check_fixture(FOLDER, ROOT / fixture_path, fixture(plan), verifier(plan, FOLDER))
    assert patched == fence['outcomes']
    assert patched['halfword_line_positions'] == list(range(0, 64, 2))
    assert patched['word_line_positions'] == list(range(0, 64, 4))

    _, atomic_log = load_model(atomic_report)
    assert 'PASS rv23_instruction_fetch_atomic_tb offsets=16 ' in atomic_log

    memory = json.loads((ROOT / memory_report).read_bytes())
    assert memory['requested_passed'] and memory['source_sha256'] == expected_rtl
    case = next(result for result in memory['results'] if result['top'] == 'rv23_memory_tb')
    assert case['passed']
    assert sha(ROOT / 'tb/rv23_memory_tb.sv') == case['test_sha256']
    assert sha(ROOT / 'out/rv23_memory_tb/Vrv23_memory_tb.exe') == case['binary_sha256']
    log = (ROOT / memory_log).read_text(encoding='utf-8').splitlines()
    for marker in (
        case['summary'],
        'I PAIR RACES PASS final-beat FENCE.I, code snoop/refill, held response',
        'SYSTEM SNOOP PASS CPU/debug alias retention, racing refill, zero byte mask',
    ):
        assert marker in log, marker

    dump(ROOT / 'out/rva23/fetch_visibility_review.json', dict(
        passed=True, audit_sha256=sha(__file__),
        scope='Single hart execution from coherent SoC SRAM, including debug as a writer',
        inputs=source_inputs([fence_report, atomic_report, memory_report, memory_log]),
        self_modifying=patched, debug_word_positions=16, memory_summary=case['summary'],
    ))
    print(f"PASS fetch visibility review: {patched['matched_events']} matching events, 16 debug word positions")


if __name__ == '__main__':
    main()
