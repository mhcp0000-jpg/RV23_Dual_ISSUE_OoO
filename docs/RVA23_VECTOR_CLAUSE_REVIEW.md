# V 1.0 상태·실행 계약 검토

기준은 [V 1.0](https://docs.riscv.org/reference/isa/v20260120/unpriv/v-st-ext.html)이다.
현재 VLEN128/ELEN64·RV64 H/V 구성의 근거를 조항별로 연결한다.
이 표는 모든 V 명령·합법 operand 조합·스케줄의 검증 완료표가 아니다.
특히 scalar FP 권한 matrix를 vector FP의 권한 검사로 대신하지 않는다.

| 조항·계약 | 구현 연결 | 현재 실행 근거와 범위 |
|---|---|---|
| 30.1.2 parameter | vector PRF·engine의 VLEN128/ELEN64와 CSR vlenb=16 | vector state/config 및 ACT의 동일 DUT 구성. 더 큰 VLEN/ELEN 구성의 sign-off는 아니다. |
| 30.1.3 register/CSR state | `rv_vector_decode_pkg`, `rv_vector_engine`, CSR bank가 vl/vtype/vstart/vcsr를 연결한다. | state differential의 22 configurations·7,040 vector words·770 CSR values, config contract 928개 및 transition 13개. |
| vtype / vill / AVL | vset 경로가 SEW/LMUL·reserved vtype과 AVL을 처리한다. | config contract 및 upstream vset/illegal 사례. 모든 CSR·privilege·page 조합으로 확대하지 않는다. |
| VS/FS 및 guest context | backend가 host/guest 상태에서 vector와 vector-FP 접근을 구분한다. | 아래 다섯 모드 권한 matrix가 각 gate의 Off/on 조합과 Initial/Clean/Dirty를 실행한다. 서로 다른 비영 상태를 네 필드에 섞는 전체 Cartesian product와 모든 opcode는 별도다. |
| 30.1.4 register layout | SEW/LMUL과 element index가 vector register group 위치를 선택한다. | state differential, whole-register move 및 overlap 사례. 모든 source/destination register 조합은 아니다. |
| mask / tail / prestart | element-active와 vstart/vl가 실행·flag 누적을 제어한다. undisturbed 상태는 기존 destination을 보존한다. | agnostic differential 66개·21,120 words는 허용값 집합으로 검사한다. 아래 공유 FP 검사는 tu/mu에서 정확한 비활성 byte 보존을 검사한다. |
| 30.1.7 memory | vector memory engine이 원소마다 번역·PMP/PMA와 commit/head 소유권을 확인한다. | unit/stride/index/segment/whole-register 및 Sv39/guest restart 사례, scalar/vector shared-SRAM 및 ordered MMIO 관찰. 모든 접근 모드×PTE×fault 위치는 아니다. |
| fixed-point state | vxrm과 vxsat를 vector integer 경로에 전달하고 saturation을 누적한다. | fixed-point contract 392개·destination elements 1,568개. 비활성 원소의 saturation 억제와 sticky 상태 포함. |
| 30.1.13 FP state | scalar/vector가 frm과 fflags를 공유한다. vector FP는 유효 원소의 flags만 누적한다. | 아래 공유 state 검사 및 기존 vector FP differential 40 checkpoints. 이 두 검사로 모든 FP instruction family를 검증했다고 하지 않는다. |
| FP 연산·변환 및 Zvfhmin | vector FP lane/convert 경로가 S/D 연산과 필수 half 변환을 처리한다. | lane/integer/engine component oracle, native FP engine 및 ACT generated vector suites. full half 산술의 근거는 아니다. |
| integer/reduction/mask/permutation | vector decoder/engine의 해당 family 및 register group 경로를 사용한다. | native integer engine·scalar/whole moves·Zvbb와 ACT generated vector 2,301 ELF/15 suites. 현재 suite 통과를 각 조항의 모든 operand·reserved 공간 증명으로 확대하지 않는다. |
| 30.1.17 exception/restart | head engine의 부분 완료·fault metadata·vstart와 precise trap/return 경로를 사용한다. | indexed Svade repair/retry, guest segment/FOF 및 whole-register fault 사례, vector/PLIC interrupt 경계 관찰. 모든 trap/delegation·간섭 스케줄은 아니다. |

## Host/guest FS·VS 권한과 Dirty

`scripts/run_vector_permission_matrix.py`는 M/HS/VS/U/VU에서 VFADD.VV,
VADD.VV, VLENB CSR read를 실행한다. host FS·VS와 guest FS·VS의 모든
Off/on gate 패턴을 nonzero=Initial/Clean/Dirty 각각으로 반복하고 중복을
제외한 46개 context를 사용한다. 모드별 138개, 총 690개 probe다.
네 필드에 서로 다른 nonzero 상태를 섞는 모든 4⁴ 조합을 실행한 것은 아니다.

V=0에서는 guest FS/VS가 일반 vector 접근을 제한하지 않아야 한다.
V=1의 vector FP는 host/guest FS와 VS가 모두 활성일 때만 허용된다.
integer vector와 vector CSR 접근은 FS=Off여도 VS가 활성이라면 허용된다.
거부된 명령은 cause 2·정확한 PC·원본 instruction tval·writeback 없음으로
확인한다. cause 22로 바꾸는 동작과 구분한다.

벡터 목적지는 probe 전에 비영 sentinel로 채운다. 허용된 FP는 sNaN 연산으로
NV를 추가하며 host FS/VS 및 V=1 guest FS/VS의 Dirty와 SD를 확인한다.
허용된 integer 연산은 vector Dirty를 확인한다. read-only VLENB는 imprecise
Dirty가 허용되므로 Clean 유지 여부를 강제하지 않는다. 거부된 명령은
vector destination·integer destination·FCSR를 보존해야 한다.

5개 ELF에서 Sail/RTL 이벤트 62,815건이 일치했다. 허용 234건·거부 456건과
ECALL을 포함한 precise trap 1,146건을 확인했다. 이후 데이터 관찰 2,760개,
host Dirty readback 138개 및 guest Dirty readback 30개를 검사했다.
허용/거부의 세 명령 class에서 관찰값을 바꾼 대조군 30개를 거부했다.
결과는 `out/rva23/vector_permission_matrix/report.json`에 기록한다.

이 검사는 Bare·단일 hart이며 모든 opcode, delegation, page/PMP fault와
FS/VS의 결합, fault priority 및 interrupt/flush 스케줄을 대신하지 않는다.

```text
python scripts/run_vector_permission_matrix.py --check
```

## 스칼라와 벡터가 공유하는 FP 상태

`scripts/run_scalar_vector_fp_state.py`는 SEW32/64, LMUL2, 다섯 frm과
VFADD/VFDIV, 여덟 선택 상태를 조합한 160개 사례다. 선택 상태는 전체 활성,
mask로 element 0 제외, vstart=1, VL=1 tail, VL=0, vstart=VL,
mask 전부 0, 마지막 element만 실행하는 vstart=3이다.

각 사례는 scalar FADD → vector FP → scalar FDIV 순서로 실행한다.
scalar FADD는 현재 frm에서 NX를 발생시키며 초기 OF를 보존한다. vector의
sNaN·overflow·0/0·1/0·inexact·subnormal/2 입력은 활성 원소에 한해 계산한다.
후속 scalar FDIV는 DZ를 추가하며 앞선 vector flags를 보존해야 한다.
vector FP 뒤 vstart=0, vcsr=5와 frm 보존을 확인한다.

S/D 각 ELF를 바꾸지 않고 Sail과 production H/V RTL에 사용했다.
이벤트 13,507건이 일치했고, scalar/CSR/후속 memory 관찰값 1,600개를
검사했다. 그중 vector snapshot은 64비트 word 640개다. 실제 활성 원소는
240개이며, 전체 32바이트 destination의 비활성·tail 부분도 확인한다.
예상값은 호스트 float 대신 `fp_reference.BinaryFP`의 정확한 유리수 모델을
사용한다. flags·scalar 결과·vstart·vcsr·관찰 memory 변조 대조군 14개를 거부했다.
이 대조군은 변경 RTL 실행이 아니다.

```text
python scripts/run_scalar_vector_fp_state.py --check
python scripts/audit_rva23_requirements.py --with-integration-evidence --linux-variant supm --require-linux-supm
```

`out/rva23/scalar_vector_fp_state/report.json`과 배치별 보고서는 현재
RTL/model·Sail·assembly·ELF·trace·로그·oracle/helper 해시를 연결한다.
이 검사는 M-mode FS/VS-enabled 상태의 공유 FP contract이며, 모든 벡터
명령이나 FP/VS 권한, fault·interrupt·분기 복구의 모든 조합을 포괄하지 않는다.
나머지 조항의 세부 실행·예외·상태·순서 검토는 계속 진행한다.

## 메모리 세그먼트의 부분 완료와 재시작

V 1.0은 부분 실행된 세그먼트에서 일부 필드가 이미 접근됐을 수 있도록
허용하며, 세그먼트 단위의 `vstart`로 재시작 위치를 지정한다.
현 RTL에서는 `rv_vector_engine`이 필드 응답을 받은 뒤 다음 필드로
진행하고, 모든 필드를 마쳤을 때만 세그먼트 인덱스를 증가시킨다.
폴트에서는 현재 세그먼트 인덱스를 기록한다. 재시작 요청의 필드
카운터는 0에서 시작한다.
[V 1.0 메모리 세그먼트 명세](https://docs.riscv.org/reference/isa/unpriv/v-st-ext)

- Sv39 컴포넌트 시험에서 `vlseg2e32.v`와 `vsseg2e32.v`를 각각
  실행한다. 세그먼트 0은 첫 페이지에 모두 들어가고, 세그먼트 1의
  두 번째 필드부터 다음 페이지를 사용한다. 매핑을 제거하면 첫 필드
  완료 뒤 두 번째 필드에서 폴트가 나고 `vstart=1`이 관찰된다.
- 폴트 처리 사이에 첫 페이지 데이터를 바꾼 뒤 매핑을 복구한다.
  load 결과와 store 메모리를 각각 확인해 세그먼트 0은 건너뛰고 세그먼트
  1의 첫 필드부터 다시 접근했음을 구분한다. 성공 후 `vstart=0`과
  폴트 전후 응답의 접근 바이트 수도 검사한다.
- 현재 RV64 H/V SoC와 Sail의 동일 ELF 비교에서 SRAM·Sv39 별칭을 통한
  스칼라/벡터/AMO 교차 순서 8개 사례(936 이벤트), 스칼라·인덱스
  벡터의 동일 PC 재시작 4건(524 이벤트), VS/G-stage 세그먼트
  fault-only-first(2,987 이벤트) 및 whole-register load/store
  재시작(3,467 이벤트)이 각각 일치했다.

```text
python scripts/run_vector_memory_engine_checks.py
python scripts/run_scalar_vector_memory.py
python scripts/run_indexed_memory_restart.py
python scripts/run_guest_vector_segment_ff.py
python scripts/run_guest_vector_segment_ff.py --whole-register
```

컴포넌트 결과는 `out/rva23/vector_memory_engine/report.json`에 기록한다.
이 시험은 Sv39 정상 메모리에서 두 필드인 세그먼트의 부분 완료를 직접
검사한다.

## 메모리 형식별 EEW와 레지스터 그룹

`decode_vector`의 메모리 패턴으로 형식을 고른 뒤 `rv_vector_engine`의
`CHECK` 상태에서 레지스터 그룹을 검증한다. 그룹 크기는 1/8~8이고, 정수
그룹의 시작 레지스터는 그룹 크기에 맞춰 정렬한다. 세그먼트는 register
31을 넘을 수 없으며 `NFIELDS × EMUL ≤ 8`이 필요하다. 분수 EMUL에서는
각 필드가 서로 다른 레지스터를 사용한다.
[V 1.0 명령 형식 및 메모리 명세](https://docs.riscv.org/reference/isa/unpriv/v-st-ext)

| 형식 | 레지스터 사용과 재시작 |
| --- | --- |
| 단위·상수 stride, 해당 세그먼트 및 fault-only-first | 명령의 EEW로 데이터 EMUL을 `LMUL × EEW / SEW`로 계산한다. 세그먼트는 같은 인덱스에서 모든 필드를 응답 순으로 처리한다. Fault-only-first는 인덱스 0에서 예외를 내고, 이후의 데이터 폴트에서는 VL을 줄인다. |
| 순서·비순서 indexed | 데이터는 SEW/LMUL을 따른다. 인덱스는 명령 EEW와 별도 EMUL을 사용한다. 일반 load는 같은 EEW, 낮은 쪽의 좁은 목적지, 또는 높은 쪽의 정수 EMUL 인덱스가 조건인 넓은 목적지만 중첩할 수 있다. Indexed segment load는 인덱스와 모든 목적지 필드가 분리돼야 한다. Store는 인덱스와 데이터가 같은 EEW일 때 같은 소스 레지스터를 공유할 수 있다. |
| Mask load/store | 한 레지스터에 `ceil(VL / 8)` 바이트를 옮기며 `vstart`는 바이트 인덱스다. 일반 masked load는 목적지 그룹을 마스크 `v0`와 겹쳐 쓸 수 없다. |
| Whole-register load/store | 명령이 지정한 1·2·4·8 레지스터와 EEW로 길이를 계산한다. VL이나 `vill` 대신 해당 전송 길이와 `vstart`를 사용한다. |

지향성 시험은 읽기·쓰기 중첩 허용 사례 5개에서 결과를 대조하고,
인덱스 EMUL 1/8의 최소 경계를 확인한다. 예약 사례 12개는 illegal
instruction과 원래 명령의 `tval`, 메모리 접근 수 불변을 확인한다.
각 사례는 마스크·그룹 정렬·그룹 범위·서로 다른 EEW·세그먼트 필드
중첩 중 하나를 구분한다. 이 범위는 `vector.2`의 메모리 형식 검토에
해당한다.

## 벡터 CSR과 M/VS 컨텍스트 복구

| 상태 | RTL과 실행 근거 |
| --- | --- |
| `vtype`, `vl` | CSR 쓰기는 예외를 내며 `vset*`가 구성과 길이를 설정한다. 지원하지 않는 vtype은 vill을 세우고 VL을 0으로 만든다. Fault-only-first는 완료 위치에 맞춰 VL을 줄일 수 있다. 현재 구성 시험은 레지스터 입력 928개와 전환 13개를 실행했다. |
| `vstart` | VLEN128/ELEN64의 엔진은 하위 7비트를 보존한다. 정상 완료와 `vset*`에서 0이 되며 재시작 가능한 메모리 예외는 원소 인덱스를 기록한다. 읽기 전용 CSR에 대한 불법 쓰기 뒤에는 이전 값 127을 확인했다. |
| `vxrm`, `vxsat`, `vcsr` | `vcsr[2:1]`과 `vcsr[0]`은 각각 반올림 모드와 포화 플래그다. 각 별칭의 단독 쓰기는 다른 필드를 보존하며 상위 비트는 읽으면 0이다. 포화 결과는 sticky 플래그를 세운다. |
| `vlenb` | 현재 VLEN128에서 16을 읽는 상수이고 CSR 쓰기는 예외를 낸다. |
| Host/guest VS와 SD | CSR와 벡터 명령 동작은 host VS가 필요하며 가상 모드에서는 guest VS도 필요하다. 상태 변경은 host Dirty 및 가상 모드의 guest Dirty를 기록한다. 각 SD는 해당 상태 뱅크의 Dirty를 요약한다. |

벡터 레지스터와 CSR 값은 소프트웨어가 저장하고 복구한다. 지향성 ELF는
M과 VS에 서로 다른 데이터로 전체 벡터 레지스터를 채운 후 두 컨텍스트를
번갈아 저장하고 복구한다. whole-register 전송 전에 `vstart`를 저장하고
0으로 만든다. 복구할 때는 레지스터와 `vtype`·`vl`·`vcsr`를 설정한 뒤
`vstart`를 마지막에 복원한다. 각 컨텍스트에서 원본 데이터와 레지스터
512바이트를 전부 대조했다. 읽기 전용 CSR 세 건의 원본 명령과 `tval`,
레지스터 writeback 억제, VS 트랩 두 건도 확인했다. 이 복구 시험에서
Sail과 현재 RTL의 이벤트 1,235건이 일치했다.
[V 1.0 벡터 상태 명세](https://docs.riscv.org/reference/isa/unpriv/v-st-ext)

```text
python scripts/run_vector_config_contract.py
python scripts/run_vector_permission_matrix.py
python scripts/run_vector_permission_matrix.py --check
python scripts/run_vector_context_switch.py
```

이 근거는 `vector.3`의 CSR 및 컨텍스트 전환 검토를 닫는다. 새 전환
시험은 Bare M/VS에서 단일 hart로 실행했다.
