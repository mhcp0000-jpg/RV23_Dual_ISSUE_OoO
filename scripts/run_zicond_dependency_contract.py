"""Verify both Zicond source dependencies on the production RV64 OoO model."""
import csv
import re

from audit_instruction_fetch_parcels import load_model
from sim_runner import GCC, ROOT, Simulator, dump, sha, source_inputs


def issue_cycle(rows, pc):
    row, = [row for row in rows if row['event'] == 'issue' and int(row['pc'], 16) == pc]
    return int(row['cycle'])


def read_csv(path):
    with path.open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def main():
    baseline = ROOT / 'out/rva23/rv64_ooo'
    baseline_files = [baseline / name for name in ('report.json', 'test.S', 'pipeline.csv')]
    report, _ = load_model(baseline_files[0])
    model = report['model']
    source = baseline_files[1].read_text(encoding='utf-8')
    baseline_rows = read_csv(baseline_files[2])
    assert sha(baseline_files[1]) == report['source_sha256']
    assert sha(baseline_files[2]) == report['pipeline_sha256']
    symbols = report['symbols']
    producer, consumer = symbols['ooo_div'], symbols['ooo_dep']
    baseline_gap = issue_cycle(baseline_rows, consumer) - issue_cycle(baseline_rows, producer)
    assert baseline_gap > 1

    results = []
    goal = ROOT / 'out/rva23/zicond_dependencies'
    linker = 'sw/benchmarks/coremark/rv32_tim.ld'
    runtime = {**report['runtime_inputs'],
        **source_inputs(path.relative_to(ROOT).as_posix() for path in baseline_files)}
    plan = (
        ('eqz_rs1', 'czero.eqz s1,s0,zero', 0),
        ('nez_rs1', 'czero.nez s1,s0,t1', 0),
        ('eqz_rs2', 'czero.eqz s1,t0,s0', 0xf123456789abcdef),
        ('nez_rs2', 'czero.nez s1,t0,s0', 0),
        ('independent_control', 'czero.eqz s1,t0,zero', 0),
    )
    for path, digest in runtime.items():
        assert sha(ROOT / path) == digest, path

    with Simulator() as sim:
        for name, instruction, expected in plan:
            folder = goal / name
            folder.mkdir(parents=True, exist_ok=True)
            asm, elf = folder / 'test.S', folder / 'test.elf'
            pipeline, commit = folder / 'pipeline.csv', folder / 'commit.csv'
            assert source.count('ooo_dep:\nadd s1,s0,t2\n') == 1
            variant = source.replace('ooo_dep:\nadd s1,s0,t2\n', f'ooo_dep:\n{instruction}\n')
            # Keep the comparison at the same PC without changing code layout.
            expected_reg = 't0' if expected else 'zero'
            assert variant.count('bne s1,t3,fail') == 1
            variant = variant.replace('bne s1,t3,fail', f'bne s1,{expected_reg},fail')
            asm.write_text(variant, encoding='utf-8')
            compile_run, _ = sim.run([GCC / 'riscv-none-elf-gcc.exe', '-march=rv64gcvh_zicond',
                '-mabi=lp64d', '-nostdlib', '-nostartfiles', '-Wl,--no-relax', '-Wl,--build-id=none',
                '-T', linker, asm, '-o', elf], folder / 'compile.log', 60)
            args = [f'+ooo_{key[4:]}_pc={value:x}' for key, value in symbols.items()]
            is_control = name == 'independent_control'
            early_issue_failure = 'Missing RV64 OoO coverage issued='
            run, log = sim.run([ROOT / model['binary'], f'+elf={elf.relative_to(ROOT).as_posix()}',
                f'+trace_file={commit.relative_to(ROOT).as_posix()}',
                f'+ooo_trace={pipeline.relative_to(ROOT).as_posix()}',
                '+quiet_commit', '+timeout_cycles=1000000', '+expected_exit_code=0', *args],
                folder / 'simulation.log', 240,
                expected_failure=early_issue_failure if is_control else None)
            if is_control:
                order = re.search(r'order=(\d+)/(\d+)/(\d+)', log)
                assert order
                div_issue, younger_issue, czero_issue = map(int, order.groups())
                assert 0 <= czero_issue - div_issue < baseline_gap and czero_issue <= younger_issue
                control = dict(div_issue=div_issue, independent_issue=younger_issue,
                    conditional_issue=czero_issue, compile=compile_run, run=run,
                    artifacts=source_inputs(path.relative_to(ROOT).as_posix() for path in (asm, elf)))
                print(f'PASS control: independent conditional issued at {czero_issue}', flush=True)
                continue
            assert 'RV64 OOO PASS' in log and 'PASS rv32_program_tb' in log
            pipeline_rows = read_csv(pipeline)
            div_issue = issue_cycle(pipeline_rows, producer)
            czero_issue = issue_cycle(pipeline_rows, consumer)
            younger_issue = issue_cycle(pipeline_rows, symbols['ooo_first'])
            assert div_issue < younger_issue < czero_issue
            assert czero_issue - div_issue == baseline_gap
            retire, = [row for row in read_csv(commit) if int(row['pc'], 16) == consumer]
            assert (retire['trap'], retire['rd_write'], retire['rd_fp'], retire['rd']) == ('0', '1', '0', '9')
            word = int(retire['instruction'], 16)
            assert word & 0xfe00707f == (0x0e005033 if name.startswith('eqz') else 0x0e007033)
            assert int(retire['wdata'], 16) == expected
            results.append(dict(name=name, instruction=instruction, expected=expected,
                div_issue=div_issue, independent_issue=younger_issue, conditional_issue=czero_issue,
                artifacts=source_inputs(path.relative_to(ROOT).as_posix()
                    for path in (asm, elf, pipeline, commit)), compile=compile_run, run=run))
            print(f'PASS Zicond {name}: div {div_issue}, independent {younger_issue}, conditional {czero_issue}',
                  flush=True)
    assert source_inputs(runtime) == runtime
    load_model(baseline_files[0])
    dump(goal / 'report.json', dict(passed=True, generator_sha256=sha(__file__),
        scope='RV64 H/V issue cycles and retirement with delayed Zicond source 1 or 2',
        baseline_issue_gap=baseline_gap, runtime_inputs=runtime, results=results, early_issue_control=control))


if __name__ == '__main__':
    main()
