"""Audit current-wrapper fetch parcel evidence for the Ziccif placement review."""
import json
import re

from sim_runner import ROOT, dump, sha, source_inputs


def load_model(path):
    record = json.loads((ROOT / path).read_bytes())
    model = record.get('model', record)
    assert record['passed'] and model['passed']
    assert sha(ROOT / model['binary']) == model['binary_sha256']
    assert source_inputs(model['inputs']) == model['inputs']
    expected_rtl = source_inputs((ROOT / 'rtl/filelist.f').read_text().splitlines())
    assert all(model['inputs'].get(name) == digest for name, digest in expected_rtl.items())
    assert 'rtl/soc/rv23_core.sv' in model['inputs']
    run = record['run']
    log = ROOT / run['log']
    assert run['passed'] and run['exit_code'] == 0 and sha(log) == run['log_sha256']
    return record, log.read_text(encoding='utf-8')


def main():
    fetch_path = 'out/regression/rv23_instruction_fetch_atomic_tb/report.json'
    ooo_path = 'out/rva23/rv64_ooo/report.json'
    _, fetch = load_model(fetch_path)
    ooo, _ = load_model(ooo_path)
    cases = [tuple(map(int, entry)) for entry in re.findall(
        r'^IFETCH_ATOMIC offset=(\d+) old=(\d+) new=(\d+) refill_overlaps=(\d+)$', fetch, re.M)]
    assert [off for off, *_ in cases] == list(range(0, 64, 4))
    assert all(old and new and overlaps for _, old, new, overlaps in cases)
    count = sum(entry[3] for entry in cases)
    assert f'PASS rv23_instruction_fetch_atomic_tb offsets=16 refill_overlaps={count}' in fetch
    banks = ooo['cache_banks']
    assert banks['instruction_pairs'] > 0 and banks['sram_reads'] > 0

    # A naturally aligned instruction lies wholly in one 64-bit read at
    # every 64-byte line placement. Compressed instructions use one parcel.
    placements = {}
    for size in (2, 4):
        offsets = list(range(0, 64, size))
        assert all(off // 8 == (off + size - 1) // 8 for off in offsets)
        placements[str(size)] = len(offsets)

    dump(ROOT / 'out/rva23/fetch_parcel_review.json', dict(
        passed=True, complete_profile_validation=False,
        scope='Ziccif naturally aligned placement, current RV64 H/V resident pair and concurrent-refill evidence',
        audit_sha256=sha(__file__), inputs=source_inputs([fetch_path, ooo_path]),
        static_placements=placements, concurrent_word_cases=len(cases),
        refill_overlaps=count, resident_instruction_pairs=banks['instruction_pairs']))
    print(f'PASS fetch placement review: {count} refill overlaps, {banks["instruction_pairs"]} resident pairs')


if __name__ == '__main__':
    main()
