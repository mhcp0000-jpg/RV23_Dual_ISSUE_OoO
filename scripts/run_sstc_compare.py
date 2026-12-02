"""Observe unsigned CLINT-backed Sstc comparison and delegated delivery."""
import csv
import json

from sim_runner import GCC, ROOT, Simulator, dump, sha, source_inputs


SOURCE = 'sw/tests/rv64_sstc_compare.S'
LINKER = 'sw/benchmarks/coremark/rv32_tim.ld'
FOLDER = ROOT / 'out/rva23/sstc_compare'


def verify_trace(trace):
    with trace.open(newline='', encoding='utf-8') as stream:
        rows = [row for row in csv.DictReader(stream) if int(row['pc'], 16) >= 0x80000000]
    pending = [int(row['wdata'], 16) & 0x20 for row in rows
               if row['instruction'] == '144027f3' and row['rd_write'] == '1']
    assert pending == [0, 0x20, 0, 0x20, 0, 0x20, 0, 0]
    traps = [row for row in rows if row['trap'] == '1']
    assert [(int(row['cause']), int(row['instruction'], 16)) for row in traps] == [(5, 0)]
    causes = [int(row['wdata'], 16) for row in rows
              if row['instruction'] == '14202773' and row['rd_write'] == '1']
    assert causes == [0x8000000000000005]
    return dict(sip_pending=pending, interrupt_cause=causes[0], traps=traps)


def main():
    FOLDER.mkdir(parents=True, exist_ok=True)
    source, elf, trace = ROOT / SOURCE, FOLDER / 'test.elf', FOLDER / 'commit.csv'
    model = json.loads((ROOT / 'out/rva23/hypervisor_integration/model.json').read_bytes())
    assert {'-GXLEN=64', '-GHAS_H=1', '-GHAS_SMODE=1'} <= set(model['params'])
    rtl = source_inputs((ROOT / 'rtl/filelist.f').read_text(encoding='utf-8').splitlines())
    assert all(model['inputs'].get(name) == digest for name, digest in rtl.items())
    runtime = source_inputs((SOURCE, LINKER, 'tb/fixtures/bootrom/bootrom_host_jump64.hex'))
    inputs = {**model['inputs'], **runtime, model['binary']: model['binary_sha256']}
    assert source_inputs(inputs) == inputs
    with Simulator() as sim:
        compile_run, _ = sim.run([GCC / 'riscv-none-elf-gcc.exe', '-march=rv64gcvh_sstc', '-mabi=lp64d',
            '-nostdlib', '-nostartfiles', '-Wl,--no-relax', '-Wl,--build-id=none', '-T', LINKER, source,
            '-o', elf], FOLDER / 'compile.log', 60)
        run, log = sim.run([ROOT / model['binary'], f'+elf={elf.relative_to(ROOT).as_posix()}',
            f'+trace_file={trace.relative_to(ROOT).as_posix()}', '+quiet_commit',
            '+timeout_cycles=100000', '+expected_exit_code=0'], FOLDER / 'simulation.log', 120)
    assert source_inputs(inputs) == inputs
    assert 'data=0x53544331' in log and 'PASS rv32_program_tb' in log
    outcomes = verify_trace(trace)
    dump(FOLDER / 'report.json', dict(passed=True, model=model, runtime_inputs=runtime,
        generator_sha256=sha(__file__), elf_sha256=sha(elf), trace_sha256=sha(trace),
        compile=compile_run, run=run, outcomes=outcomes))
    print('PASS Sstc host: unsigned comparator, mtime wrap, STIP clear and delegated delivery', flush=True)


if __name__ == '__main__':
    main()
