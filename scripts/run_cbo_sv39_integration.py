"""Execute real S-mode virtual memory with precise pre-commit page faults."""
import csv,json
from sim_runner import ROOT,Simulator,GCC,sha,dump,source_inputs
folder=ROOT/'out/rva23/cbo_sv39';folder.mkdir(parents=True,exist_ok=True)
model_path=ROOT/'out/rva23/hypervisor_integration/model.json'
if not model_path.exists():
    model_path=ROOT/'out/rva23/scalar/model.json'
model=json.loads(model_path.read_bytes())
assert {'-GXLEN=64','-GHAS_MMU=1','-GHAS_CBO=1'} <= set(model['params'])
rtl=source_inputs((ROOT/'rtl/filelist.f').read_text(encoding='utf-8').splitlines())
assert all(model['inputs'].get(name)==digest for name,digest in rtl.items())
rom='tb/fixtures/bootrom/bootrom_host_jump64.hex'
def fresh():
    for p,h in model['inputs'].items():assert sha(ROOT/p)==h,p
    assert sha(ROOT/model['binary'])==model['binary_sha256']
fresh()
with Simulator() as sim:
    elf=folder/'test.elf';trace=folder/'commit.csv'
    sim.run([GCC/'riscv-none-elf-gcc.exe','-march=rv64imafc_zicbom_zicboz_zicsr_zifencei','-mabi=lp64f',
        '-nostdlib','-nostartfiles','-Wl,--no-relax','-Wl,--build-id=none',
        '-T','sw/benchmarks/coremark/rv32_tim.ld','sw/tests/rv64_cbo_sv39.S','-o',elf],folder/'compile.log',60)
    run,text=sim.run([ROOT/model['binary'],f'+elf={elf.relative_to(ROOT).as_posix()}',
        f'+trace_file={trace.relative_to(ROOT).as_posix()}','+quiet_commit',
        '+timeout_cycles=2000000','+expected_exit_code=0'],folder/'simulation.log',180)
    fresh();assert 'PASS rv32_program_tb' in text and 'data=0x43425639' in text
    with trace.open(newline='') as stream:rows=list(csv.DictReader(stream))
    traps=[r for r in rows if r['trap']=='1' and int(r['pc'],16)>=0x80000000 or
           (r['trap']=='1' and 0x40000000<=int(r['pc'],16)<0x50000000)]
    opcodes=[funct12 << 20 | 0x4a00f for funct12 in (0,1,2,4)]
    expected=[
        (15,0x40004003),(15,0x40005003),
        *[(15,0x40006003)]*4,*[(7,0x40007003)]*4,
        (7,0x40009003),*[(7,0x4000a003)]*4,(7,0x4000b003),(9,0),
        *[(2,word) for word in opcodes],
    ]
    actual=[(int(row['cause']),int(row['tval'],16)) for row in traps]
    assert actual==expected,actual
    for first in (2,6,11,17):
        assert [int(row['instruction'],16) for row in traps[first:first+4]]==opcodes
    report={'passed':True,'scope':'Integrated CBO envcfg priority, Sv39, block PMP and physical PMA',
        'generator_sha256':sha(__file__), 'model_inputs':model['inputs'],'binary':model['binary'],'binary_sha256':model['binary_sha256'],
        'elf':elf.relative_to(ROOT).as_posix(),'elf_sha256':sha(elf),'source_sha256':sha(ROOT/'sw/tests/rv64_cbo_sv39.S'),
        'runtime_inputs':{rom:sha(ROOT/rom)},'run':run,'trace_sha256':sha(trace),
        'traps':[{k:r[k] for k in ['pc','instruction','cause','tval']} for r in traps]}
    dump(folder/'report.json',report)
    print('PASS RV64 CBO: 20 precise faults across envcfg, Sv39, PMP and PMA',flush=True)
