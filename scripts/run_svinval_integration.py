"""Verify Svinval remapping, operand scope and the conservative standalone flush."""
import csv
import json

from sim_runner import GCC, ROOT, Simulator, dump, sha, source_inputs


FOLDER = ROOT / 'out/rva23/svinval'
SOURCE = 'sw/tests/rv64_sv39.S'
LINKER = 'sw/benchmarks/coremark/rv32_tim.ld'
SCOPES = (('zero', 'zero'), ('s4', 'zero'), ('zero', 's5'), ('s4', 's5'), ('s4', 's5'))
EXPECTED_FAULTS = [(15,0x40004000), (13,0x40005000), (13,0x40006000),
                   (12,0x40007000), (13,0x40008000), (13,0x40009000),
                   (12,0x40008000)]


def fixture(control=False):
    lines = []
    for line in (ROOT / SOURCE).read_text(encoding='utf-8').splitlines():
        if line.strip().startswith('sfence.vma'):
            operands = line.split('#')[0].split('sfence.vma', 1)[1].strip() or 'zero,zero'
            lines.extend(['  sfence.w.inval', f'  sinval.vma {operands}', '  sfence.inval.ir'])
        else:
            lines.append(line)
    source = '\n'.join(lines) + '\n'
    anchor = '  lui t0,0x10000\n  li t1,0x53563339'
    assert source.count(anchor) == 1
    added = ['  li s5,0x52', '  csrr t0,satp', '  slli t1,s5,44', '  or t0,t0,t1',
             '  csrw satp,t0', '  csrr t1,satp', '  bne t0,t1,fail',
             '  li s4,0x40003000', '  la s6,level0']
    for index, (address, asid) in enumerate(SCOPES):
        old, new = (0x5566, 0x3344) if index % 2 == 0 else (0x3344, 0x5566)
        physical = 0x80032000 if index % 2 == 0 else 0x80033000
        added += ['  ld s8,0(s4)', f'  li t0,{old}', '  bne s8,t0,fail',
                  f'  li t1,{(physical >> 2) | 0xc7:#x}', '  sd t1,24(s6)']
        standalone = index == len(SCOPES) - 1
        added.append('  fence rw,rw' if standalone else '  sfence.w.inval')
        added.append('  nop' if standalone and control else f'  sinval.vma {address},{asid}')
        if not standalone:
            added.append('  sfence.inval.ir')
        added += ['  ld s8,0(s4)', f'  li t0,{new}', '  bne s8,t0,fail']
    return source.replace(anchor, '\n'.join(added) + '\n' + anchor, 1)


def verify_trace(path, control):
    with path.open(newline='', encoding='utf-8') as stream:
        rows = [row for row in csv.DictReader(stream) if int(row['pc'], 16) >= 0x40000000]
    faults = [row for row in rows if row['trap'] == '1']
    assert [(int(row['cause']), int(row['tval'], 16)) for row in faults] == EXPECTED_FAULTS
    events = []
    for row in rows:
        word = int(row['instruction'], 16)
        if word == 0x000a3c03:  # ld s8,0(s4)
            assert row['trap'] == '0' and row['rd_write'] == '1' and int(row['rd']) == 24
            events.append(('load', int(row['wdata'], 16)))
        elif events and word in (0x18000073, 0x18100073, 0x0330000f):
            assert row['trap'] == '0'
            events.append(('fence', word))
        elif events and word & 0xfe007fff == 0x16000073:
            assert row['trap'] == '0'
            events.append(('inval', word))
    expected = []
    registers = {'zero':0, 's4':20, 's5':21}
    for index, (address, asid) in enumerate(SCOPES):
        old, new = (0x5566, 0x3344) if index % 2 == 0 else (0x3344, 0x5566)
        expected.append(('load',old))
        standalone = index == len(SCOPES) - 1
        expected.append(('fence', 0x0330000f if standalone else 0x18000073))
        if not (standalone and control):
            expected.append(('inval', 0x16000073 | registers[address] << 15 | registers[asid] << 20))
        if not standalone:
            expected.append(('fence', 0x18100073))
        expected.append(('load', old if standalone and control else new))
    assert events == expected, events
    return events, [{key:row[key] for key in ('pc','instruction','cause','tval')} for row in faults]


def main():
    model_path = ROOT / 'out/rva23/hypervisor_integration/model.json'
    if not model_path.exists():
        model_path = ROOT / 'out/rva23/scalar/model.json'
    model = json.loads(model_path.read_bytes())
    assert {'-GXLEN=64','-GHAS_MMU=1','-GHAS_SVINVAL=1'} <= set(model['params'])
    rtl = source_inputs((ROOT / 'rtl/filelist.f').read_text(encoding='utf-8').splitlines())
    assert all(model['inputs'].get(path) == digest for path, digest in rtl.items())
    runtime = source_inputs((SOURCE, LINKER, 'tb/fixtures/bootrom/bootrom_host_jump64.hex'))
    inputs = {**model['inputs'], **runtime, model['binary']:model['binary_sha256']}
    assert source_inputs(inputs) == inputs
    results = {}
    with Simulator() as sim:
        for control in (False, True):
            folder = FOLDER / 'without_sinval' if control else FOLDER
            folder.mkdir(parents=True, exist_ok=True)
            source, elf, trace = (folder / name for name in ('test.S','test.elf','commit.csv'))
            source.write_text(fixture(control),encoding='utf-8')
            compile_run, _ = sim.run([GCC / 'riscv-none-elf-gcc.exe','-march=rv64imfc_svinval_zicsr_zifencei',
                '-mabi=lp64f','-nostdlib','-nostartfiles','-Wl,--no-relax','-Wl,--build-id=none',
                '-T',LINKER,source,'-o',elf],folder / 'compile.log',60)
            run, log = sim.run([ROOT / model['binary'],f'+elf={elf.relative_to(ROOT).as_posix()}',
                f'+trace_file={trace.relative_to(ROOT).as_posix()}','+quiet_commit','+timeout_cycles=100000',
                f'+expected_exit_code={int(control)}'],folder / 'simulation.log',120)
            assert 'PASS rv32_program_tb' in log and f'[host-finish code={int(control)}]' in log
            if not control:
                assert 'data=0x53563339' in log
            events, traps = verify_trace(trace, control)
            results[control] = dict(run=run, compile=compile_run, events=events, traps=traps,
                elf=elf.relative_to(ROOT).as_posix(), elf_sha256=sha(elf),
                source_sha256=sha(source), trace_sha256=sha(trace))
    assert source_inputs(inputs) == inputs
    dump(FOLDER / 'report.json', dict(passed=True, generator_sha256=sha(__file__),
        scope='Svinval Sv39 remaps across operand forms and standalone conservative flush',
        model_inputs=model['inputs'], binary=model['binary'], binary_sha256=model['binary_sha256'],
        original_source_sha256=sha(ROOT / SOURCE), runtime_inputs=runtime,
        without_sinval=results[True], **results[False]))
    print('PASS Svinval: four scoped batches, standalone flush, seven Sv39 faults, stale no-SINVAL control',flush=True)


if __name__ == '__main__':
    main()
