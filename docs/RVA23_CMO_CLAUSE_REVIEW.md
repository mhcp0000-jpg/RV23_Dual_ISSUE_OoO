# CMO 1.0 절별 검토

기준은 [CMO 1.0](https://docs.riscv.org/reference/isa/v20260120/unpriv/cmo.html)이다.
현재 단일 hart·write-through L1·공유 SRAM 구조의 동작과 검증 범위를 연결한다.
임의의 다중 hart·외부 비일관성 DMA 환경으로 결과를 확대하지 않는다.

| 조항·계약 | 구현 연결 | 실행 근거와 범위 |
|---|---|---|
| block 형상 | `rv23_pkg`와 cache는 64바이트 block을 사용한다. CBO head는 `[31:6]`으로 block을 정렬한다. | CBO.ZERO의 비정렬 rs1에서 같은 block의 8개 word와 앞뒤 guard를 검사한다. Zic64b 형상 및 기존 component/integration 근거다. |
| CLEAN | `rv_backend`가 ROB head와 `lsu_memory_idle`을 기다린 후 `rv23_cbo_head`를 시작한다. 이전 write-through 응답이 끝났으므로 별도 dirty writeback 없이 완료한다. | 현재 H/V replay 및 permission matrix의 허용된 CLEAN, fence의 외부 응답 순서 검사. 모든 버스 backpressure 스케줄의 증명은 아니다. |
| INVAL / FLUSH | 권한·주소 검사 이후 cache invalidate handshake를 기다린다. clean 상태에서 FLUSH는 invalidate로 완료할 수 있다. | 기존 실제 discard 카운터 및 Svpbmt alias의 flush/refill 검사를 연결한다. NOP decode만으로 통과했다고 간주하지 않는다. |
| ZERO | 주소·번역·block-wide PMP 검사 후 8개 64비트 쓰기를 응답마다 진행한다. 마지막 응답 이후 완료한다. | 기존 CBO 값·guard 검사와 debug 쓰기를 첫/마지막 beat 사이에 넣은 fence-order 검사를 연결한다. block 전체 원자성을 주장하지 않는다. |
| envcfg 권한 | CBIE/CBCFE/CBZE와 M/HS/U/VS/VU 상태를 검사하고 illegal/virtual cause를 선택한다. | `run_cbo_permission_matrix.py`의 255개 조합 중 허용 128건, illegal 96건, virtual 31건이다. 정확한 instruction tval와 trap 이후 메모리 보존을 검사한다. |
| 주소 보호 | pointer mask, translation, PMP 및 PMA 검사 뒤 side effect를 허용한다. management는 read형 번역, ZERO는 write형 번역을 사용하고 fault를 store 계열로 보고한다. | 기존 Sv39 read-only/D-bit 및 precise store-fault 사례, guest pointer-mask/PTE 근거와 연결한다. 모든 stage/PTE/PMP/operation의 Cartesian product는 아니다. |
| PREFETCH.I/R/W | ORI rd=x0의 HINT 공간으로 처리한다. 정수 ALU에서 목적지 write를 억제하며 load/store·CBO/PTW 요청을 생성하는 decode가 아니다. | 아래 native field sweep과 기존 U-mode faulting-address 세 형식 실행. 실제 데이터를 미리 가져오는 기능을 이 근거로 주장하지 않는다. |
| memory ordering | CBO의 head 실행과 메모리 drain, fence 및 coherence 경로를 공유한다. | `run_fence_order.py`의 SRAM/CLINT/atomic 응답 순서, ZERO/debug 중첩 및 scalar/vector 후속 값 검사. 일반 RVWMO 전체 검증은 별도다. |

## Zicbop field sweep

`scripts/run_prefetch_hint_contract.py`는 3형식 각각에 대해 32바이트 배수인
signed offset 128개를 base x0/x8/x31에서 실행하고, 모든 base x0~x31에서
최소·0·최대 offset을 실행한다. 중복을 제외한 1,413개 사례이며 모든
12,288개 raw encoding 조합을 실행한 것은 아니다.

기존의 immutable RV64I HINT snapshot scaffold와 oracle을 재사용한다.
각 명령 전 GPR/FPR 64개가 예상 값인지 확인하고, 명령 후 원본 SD/FSD
snapshot과 LD 결과 64개, FCSR 및 두 guard, PC+4를 검사한다.
base x8은 실제 SRAM buffer이고, x0는 0, 나머지 base는 선택된 상위 비트
패턴이다. 각 배치의 동일 ELF를 Sail 및 전체 H/V RTL에 사용한다.

12개 ELF의 Sail/RTL 이벤트 211,068건이 일치했다. GPR/FPR snapshot 값
90,432개, FCSR 읽기 1,413개 및 guard 읽기 2,826개를 검사했다.
형식별 snapshot 결과를 변조한 trace 대조군 14개를 거부했다.
각 배치의 별도 zero-instruction probe는 cause 2와 정확한 PC/tval를 검사한다.

이 테스트는 M-mode Bare에서 현재 ignored-hint 정책의 architectural 상태를
검사한다. 실행 중 bus transaction을 관찰하는 wrapper는 사용하지 않으므로,
trace 일치만으로 MMIO 부작용 부재를 증명했다고 하지 않는다. 해당 연결은
정수 decode 경로의 source review와 구분한다. 모든 권한·페이지·PMP 상태,
실제 prefetch 성능·cache 정책 및 모든 ordering 스케줄을 포괄하지 않는다.

```text
python scripts/run_prefetch_hint_contract.py --check
python scripts/audit_rva23_requirements.py --with-integration-evidence --linux-variant supm --require-linux-supm
```

각 배치의 assembly·ELF·reference·현재 RTL/model·trace·로그와 snapshot helper
해시를 확인한다. 전체 RVA23S64 규격 조항 감사는 여전히 진행 중이다.


## 공유 SRAM 블록의 캐시 복사본

`rv23_core` 안의 I-Cache와 공유 D-Cache가 이 SoC의 캐시 복사본이다.
벡터와 스칼라 데이터 접근은 공유 D-Cache로 들어간다. 앞선 스토어의
write-through 응답이 완료된 뒤 CBO가 ROB head에서 시작되므로 CLEAN이
별도 writeback을 발생시킬 필요가 없다. INVAL과 FLUSH는 I/D 캐시,
각 AXI 브리지 및 기존 메모리 소유자가 유휴 상태에 도달하면 같은
사이클에 두 캐시의 valid 비트를 지운다. 이는 주소 하나를
지정한 명령에도 두 캐시 전체를 무효화하는 보수적 구현이다.
[CMO 1.0 캐시 범위와 관리 동작](https://docs.riscv.org/reference/isa/unpriv/cmo.html)

현재 RV64 H/V SoC 시험은 한 SRAM 라인에서 명령을 실행하고, 그 명령의
워드를 데이터로 읽어 같은 물리 라인의 I/D 복사본을 모두 채운다.
라인 안의 비정렬 주소로 CBO를 실행하고 다시 호출·로드한다.
I/D AXI 포트의 수락된 주소와 실제 SRAM 요청의 주소를 대조했다.
각 주소 요청은 64비트 8-beat burst였다.

| 실행 명령 | retire 전에 관측한 리필 I/D | retire 후 추가 리필 I/D | 해당 시나리오에서 제거된 유효 라인 I/D |
| --- | --- | --- | --- |
| NOP | 1 / 1 | 0 / 0 | 0 / 0 |
| CBO.CLEAN | 1 / 1 | 0 / 0 | 0 / 0 |
| CBO.INVAL | 1 / 1 | 1 / 1 | 3 / 1 |
| CBO.FLUSH | 1 / 1 | 1 / 1 | 3 / 1 |

`python scripts/run_cbo_cache_copies.py`로 재현할 수 있다. 결과는
`out/rva23/cbo_cache_copies/report.json`에 기록한다. 이 시험은 resident
캐시 복사본의 효과를 검사한다. 코드 변경 뒤 frontend 가시성은 FENCE.I
계약으로 추적하고, 쓰기 응답과 외부 쓰기 간섭의 순서는 `cmo.3`에서
별도로 다룬다.


## CBO의 권한과 주소 폴트 우선순위

`rv23_cbo_head`는 실행 모드의 envcfg 권한을 확인한 다음 주소 번역을
시작한다. 허용된 management 명령은 읽기 권한으로 번역하고, ZERO는
쓰기 권한과 D bit를 요구한다. 번역에 실패하면 읽기 쪽 번역에서 받은
원인도 CBO의 store fault 계열로 보고한다. 번역 후에는 물리 블록 시작을
64바이트 경계에 맞춰 PMP를 검사하고 PMA로 대상 지원 여부를 결정한다.
이 검사들 뒤에만 캐시 무효화 또는 ZERO 쓰기를 시작한다.
[CMO 1.0의 번역·PMP·PMA 규칙](https://docs.riscv.org/reference/isa/unpriv/cmo.html)

확장한 S-mode Sv39 시험에서 다음 CBO 폴트 20건의 원인과 `tval`이
일치했다. 권한 오류는 원래 명령어를, 주소 오류는 블록 안의 원래 비정렬
유효 주소를 보고했다.

| 조건 | 관찰 |
| --- | --- |
| R-only PTE 또는 D=0 PTE | Management는 허용되고 ZERO에 store page fault 2건 |
| 미매핑 VA | 권한 활성 시 모든 CBO에서 store page fault 4건 |
| 같은 미매핑 VA에서 envcfg 접근 차단 | 모든 CBO에서 illegal instruction 4건 |
| VA가 정상 번역되는 물리 주소 홀 | 모든 CBO에서 store access fault 4건 |
| 물리 PMP가 읽기 전용 또는 모든 접근 차단 | 읽기 전용에서 management 허용, ZERO 실패. 전체 차단에서 네 형식 모두 실패. Store access fault 총 5건 |
| CLINT의 ZERO 비지원 PMA | store access fault 1건 |

PTE·PMP가 차단한 대상의 데이터가 유지되는 것도 확인했다. M/HS/U/VS/VU
envcfg 권한 시험을 현재 래퍼에서 다시 실행해 255건 중 성공 128건,
illegal instruction 96건, virtual instruction 31건을 확인했다. 게스트
주소 태그 제거와 G-stage fault 메타데이터 시험도 통과했다. 이 범위의
번역·보호 검토로 `cmo.2`를 닫았다.

```text
python scripts/run_cbo_sv39_integration.py
python scripts/run_cbo_permission_matrix.py
python scripts/run_guest_pointer_mask_faults.py
```

## CBO와 후속 메모리 접근의 순서

CMO 관리 연산은 RVWMO의 보존 프로그램 순서에서 store처럼 취급되며,
같은 주소를 읽는 후속 load도 관리 연산 뒤에 와야 한다. ZERO에서
발생한 쓰기에는 store 순서가 적용된다. 현재 백엔드는 CBO를
serializing 명령으로 디코드한다. CBO는 이전 LSU 트래픽을 비운 뒤
ROB head에서 시작하며, CBO가 retire되기 전에 뒤쪽 메모리 명령을
dispatch하지 않는다. 관리 명령은 I/D 캐시와 브리지의 무효화 수락을
기다린다.
[CMO 1.0 순서 규칙](https://docs.riscv.org/reference/isa/unpriv/cmo.html)

ZERO는 64바이트를 8개의 AXI 단일-beat 쓰기로 기록한다. 각 B 응답을
받은 뒤에만 다음 주소로 넘어가고, 마지막 응답까지 받은 뒤 완료한다.
SRAM에서 수락한 쓰기는 그 사이클의 주소와 유효 바이트를 snoop로
내보낸다. D-Cache는 이미 있는 라인의 바이트를 갱신하고, I-Cache는
해당 라인을 무효화한다. 진행 중인 리필이 겹치면 유효 라인 설치를
차단한다. 이 순서에서 같은 물리 블록에 외부 쓰기가 들어올 수 있다.

Svpbmt 별칭 시험 12건은 PMA·NC·IO 매핑으로 동일 SRAM에 스칼라와
벡터가 접근하는 경우를 대조한다. CBO.FLUSH 12건과 바깥쪽 FENCE 뒤의
값이 Sail과 RTL에서 일치했다. 버스에서는 공유 D-Cache의 64비트
8-beat 리필 12건 및 단일-beat NC/IO 읽기 24건을 확인했다. 별도 IO
시험에서는 활성 원소의 zero-stride 읽기 4건과 masked 쓰기 2건이
각각 관찰됐다.

```text
python scripts/run_fence_order.py
python scripts/run_fence_order.py --check
python scripts/run_svpbmt_alias_order.py
```

현재 래퍼의 순서 시험은 각 ZERO 워드의 AW 주소, SRAM write snoop와
B 응답을 연결한다. 다음 AW는 이전 B 응답을 받은 후에 관찰됐다.
시험 사이클 904에서 첫 워드에 디버그 쓰기가 들어왔고,
마지막 B 응답은 938, ZERO retire는 943,
후속 FENCE retire는 949였다. 이어서 벡터는 디버그가
쓴 첫 워드와 나머지 일곱 개의 0을 읽었고 스칼라 재읽기와 양쪽
guard 검사도 통과했다. 마지막 B를 누락하거나 retire 사이클로
이동한 대조군은 검사에서 거부됐다. 이 근거로 단일 hart 공유 SRAM의
`cmo.3` 경로를 닫았다.
