"""Compare RV64 M/VS software context save and restore against Sail."""
from run_hv_sail_fixture import run_fixture
from run_sail_event_comparison import compare, read_csv
from sim_runner import ROOT


def verify_traces(sail_trace, rtl_trace):
    rows = read_csv(rtl_trace)
    events, mismatch = compare(read_csv(sail_trace), rows)
    assert mismatch is None, mismatch
    traps = [row for row in rows if row['trap'] == '1' and int(row['pc'], 16) >= 0x80000000]
    assert [int(row['cause']) for row in traps] == [2, 2, 2, 10, 10]
    for row, csr in zip(traps[:3], (0xc20, 0xc21, 0xc22), strict=True):
        assert int(row['tval'], 16) == int(row['instruction'], 16) == csr << 20 | 0x1073
        assert row['rd_write'] == '0'
    observed = [int(row['wdata'], 16) for row in rows
                if row['trap'] == '0' and row['rd_write'] == '1'
                and row['instruction'] == '0002b303']  # ld t1,0(t0)
    expected = [base + index for base in (0x123456789abc0000, 0xfedcba9876540000)
                for index in range(64)]
    assert observed == expected
    return dict(matched_events=events, restored_words=len(observed), readonly_traps=3, guest_ecalls=2)


def main():
    source = ROOT / 'sw/tests/rv64_vector_context_switch.S'
    folder = ROOT / 'out/rva23/vector_context_switch'
    results = run_fixture(source, folder, __file__, verify_traces)
    print('PASS vector M/VS context switch', results, flush=True)


if __name__ == '__main__':
    main()
