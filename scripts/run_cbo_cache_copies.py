"""Observe CBO.CLEAN, INVAL and FLUSH using both cache copies of a SRAM block."""
import csv
import json
import re
import subprocess

from sim_runner import GCC, ROOT, Simulator, dump, sha, source_inputs


SOURCE = 'sw/tests/rv64_cbo_cache_copies.S'
LINKER = 'sw/benchmarks/coremark/rv32_tim.ld'
PLAN = {'nop': 0x00000013, 'clean': 0x0014a00f, 'inval': 0x0004a00f, 'flush': 0x0024a00f}


def verify_bus(log, target, probe_pc, invalidates):
    stats = re.search(r'^CACHE_PERF .*full_i_discard=(\d+) full_d_discard=(\d+)$', log, re.M)
    assert stats
    discarded = tuple(map(int, stats.groups()))
    retire, = re.findall(r'^\[COMMIT\]\[(\d+)\].*\bpc=0*' + f'{probe_pc:x}' + r'\b', log, re.M)
    rows = re.findall(r'^BUSDBG t=(\d+) AR=(\d/\d) id=[\da-f]+ addr=([\da-f]+) '
                      r'len=([\da-f]+) size=([\da-f]+)[^\n]*\n'
                      r'BUSIN I=(\d/\d) id=[\da-f]+ addr=([\da-f]+) '
                      r'D=(\d/\d) id=[\da-f]+ addr=([\da-f]+)', log, re.M)
    assert rows
    refill_times = []
    for port in (5, 7):
        times = []
        for row in rows:
            if row[port] == '1/1' and int(row[port + 1], 16) == target:
                assert row[1] == '1/1' and int(row[2], 16) == target
                assert int(row[3], 16) == 7 and int(row[4], 16) == 3
                times.append(int(row[0]))
        assert len(times) == (2 if invalidates else 1), (times, discarded)
        assert times[0] < int(retire)
        if invalidates:
            assert int(retire) < times[1]
        refill_times.append(times)
    assert all(value > 0 if invalidates else value == 0 for value in discarded)
    return dict(i_refill_times_ps=refill_times[0], d_refill_times_ps=refill_times[1],
                probe_retire_ps=int(retire), i_discarded=discarded[0], d_discarded=discarded[1])


def main():
    integration = ROOT / 'out/rva23/hypervisor_integration/report.json'
    record = json.loads(integration.read_bytes())
    model = record['model']
    assert record['passed'] and {'-GXLEN=64', '-GHAS_H=1', '-GHAS_V=1', '-GHAS_CBO=1'} <= set(model['params'])
    runtime = source_inputs((integration.relative_to(ROOT).as_posix(), SOURCE, LINKER,
                             'tb/fixtures/bootrom/bootrom_host_jump64.hex'))
    rtl = source_inputs((ROOT / 'rtl/filelist.f').read_text(encoding='utf-8').splitlines())
    assert all(model['inputs'].get(path) == digest for path, digest in rtl.items())
    inputs = {**model['inputs'], **runtime, model['binary']: model['binary_sha256']}
    assert source_inputs(inputs) == inputs
    folder = ROOT / 'out/rva23/cbo_cache_copies'
    cases = {}
    target = None
    with Simulator() as sim:
        for name, word in PLAN.items():
            case = folder / name
            case.mkdir(parents=True, exist_ok=True)
            elf, trace = case / 'test.elf', case / 'commit.csv'
            compile_run, _ = sim.run([GCC / 'riscv-none-elf-gcc.exe', '-march=rv64gcvh_zicbom',
                '-mabi=lp64d', '-nostdlib', '-nostartfiles', '-Wl,--no-relax', '-Wl,--build-id=none',
                f'-DCMO_WORD={word:#x}', '-T', LINKER, SOURCE, '-o', elf], case / 'compile.log', 60)
            symbols = subprocess.check_output([str(GCC / 'riscv-none-elf-nm.exe'), str(elf)], text=True)
            addresses = {parts[2]:int(parts[0], 16) for line in symbols.splitlines()
                         if len(parts := line.split()) == 3}
            line = addresses['cache_target']
            assert line % 64 == 0 and (target is None or line == target)
            target = line
            run, log = sim.run([ROOT / model['binary'], f'+elf={elf.relative_to(ROOT).as_posix()}',
                f'+trace_file={trace.relative_to(ROOT).as_posix()}', '+bus_debug',
                '+timeout_cycles=1000000', '+expected_exit_code=0'], case / 'simulation.log', 240)
            assert 'data=0x43424f32' in log and 'PASS rv32_program_tb' in log
            with trace.open(newline='', encoding='utf-8') as stream:
                rows = list(csv.DictReader(stream))
            probes = [row for row in rows if int(row['pc'], 16) == addresses['cbo_probe']]
            assert len(probes) == 1 and int(probes[0]['instruction'], 16) == word and probes[0]['trap'] == '0'
            assert sum(int(row['pc'], 16) == target and row['trap'] == '0' for row in rows) == 2
            outcome = verify_bus(log, target, addresses['cbo_probe'], name in ('inval', 'flush'))
            cases[name] = dict(outcome=outcome, compile=compile_run, run=run,
                artifacts=source_inputs(path.relative_to(ROOT).as_posix() for path in (elf, trace)))
            print(f'PASS CBO {name}: {outcome}', flush=True)
    assert source_inputs(inputs) == inputs
    dump(folder / 'report.json', dict(passed=True, generator_sha256=sha(__file__),
        scope='M-mode Bare write-through coherent I/D cache copies in the production single-hart SoC',
        target=target, runtime_inputs=runtime, model=model, cases=cases))


if __name__ == '__main__':
    main()
