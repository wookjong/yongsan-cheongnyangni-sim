# v4.24 — 혼합교통 복원(Phase 2a), 시간표 페이싱(Phase 2b), 시격·속도 검증(Phase 3), 상호작용·관제(Phase 4), 외생·내생 지연과 전파(Phase 5), 서빙고 대피·진입 순서 규칙(Phase 5b), 통합 검증(Phase 6). 최종 정리는 `reports/PHASE6_FINAL_v4_24.md`

v4.23 원본은 `../sim_v4_23_original/`에 보존했다. Phase 2는 입력과 진단만 바꿨다. Phase 3에서 엔진에 `headway_scope='none'`(운영 시격 끔, 물리 점유만) 옵션 하나를 추가했고, 기본값은 그대로다. 최적화와 시간표 생성은 없다.

**v4.24 권장 실행 설정:** `kric_ktx_frt_pace_h120`. KRIC 시간표, KTX·화물, 계획 페이싱, 120초 전 블록 시격을 쓴다. 근거는 `reports/PHASE3_REPORT_v4_24.md`. 기존 180초 결과와 비교할 수 있도록 `kric_ktx_frt_pace`(180초)도 계속 보고한다.

## 변경 파일
| 파일 | 내용 |
|---|---|
| `inputs_v424.py` (신규) | KRIC 기준 광역전철 era `2026-KRIC`, KTX·화물 요청 생성, ITX 페이싱 프로파일(2024 계획 / 2026 보정월) |
| `experiments_v424.py` (신규) | 2026 날짜별 시나리오 실행, 차단 원인 집계(피해 열차 종류 × 차단 열차 종류), 열차 종류별 페이싱 적용률 |
| `summarize_v424_p2a.py` (신규) | 날짜별 결과 집계 |
| `audit_segments_v424.py` (신규) | 단독운행 구간시간과 실측·계획 비교(Phase 1) |
| `test_v424_traffic.py` (신규) | 테스트 22개 |
| `summarize_p6.py`, `viz_v424.py` (신규) | 통합 검증 집계, 그림(`reports/figures/`) |
| `delay_data_v424.py` (신규) | 2026 관측 진입·진출 지연(코레일 실적 vs 계획) |
| `delay_trace.py` (신규) | 외생 진입 지연 날짜 블록 부트스트랩(9~10월), 지연 추적(진로 대기 / 정지 손실 / 미귀속), 전파 그래프 |
| `p5_propagation.py`, `summarize_p5.py` (신규) | 계획 진입 + 외생 지연 실험과 실측 비교 |
| `dispatch_policy.py` (신규) | 관제 정책 가설 모듈(fcfs, class_priority, planned_order(첫 공유 본선 블록 기준), delayed_first, 서빙고 동적 대피 `apply_sb_passing`). 엔진·최적화와 분리 |
| `p4_policy_2024.py` (신규) | 2024 관측 진입 재현에서 정책 비교, 늦은 열차 회복량, 순서 바뀜, `--recovery` 민감도 |
| `p3_headway_2024.py` (신규) | 2024 관측 진입 재현에서 시격 규칙 민감도와 통과 간격 분포 |
| `driving_simulator.py` | `headway_scope='none'` 옵션(Phase 3)과 `dispatch_policy` 연결 지점(Phase 4) 추가(v4.23 백업 `../v424_work/driving_simulator.v423.py`) |
| `train_inputs.csv`, `station_events.csv` | era `2026-KRIC` 196편 추가. 기존 era는 그대로이고 원본은 `../v424_work/*.v423.csv`에 백업 |
| `reports/` | Phase 1 감사, Phase 2 보고서 |

## 입력 출처 (실측 / 계획 / 추정 구분)
| 항목 | 값 | 구분 |
|---|---|---|
| 광역전철 시간표 | KRIC 열차별 운행시각표(급행), 2026-12-01 수집, 평일 | 계획 |
| 경의중앙 왕십리·청량리 시각 | KRIC에 없음 → 2026-05-31 시각을 응봉 차이만큼 이동 | **추정** |
| KTX 서울 출발·도착 | 코레일 운행계획 API 2026 | 계획 |
| KTX 서울↔용산 240초(하행) / 360초(상행), 서울↔청량리 1,140초 / 1,200초, 청량리↔용산 840초(상행) | 2024-11 예약발매 계획의 대표값 | **추정** |
| KTX 청량리 정차시간 | 2024 계획 중앙값 | **추정** |
| KTX 복합편성 | 같은 날 서울 계획시각이 같은 007xx+008xx | 계획에서 감지 |
| KTX 차량 | 강릉선도 EMU-260(KTX-이음) 제원 사용 | **가정** (KTX-산천 미모델) |
| 화물 6편 | 2025-04 화물열차운행 시간표, 통과시각·청량리 승무원 교대 | 계획 |
| 화물 차량 | 8500호대 + 20량 400m (v4.23 placeholder) | **가정** |
| ITX 진입 | 그날 실제 출발시각 | 실측 (조건부 재현) |
| ITX 페이싱 (`pace`) | 2024-11 예약발매 계획의 정차 패턴별 역 도착·출발 오프셋 | 계획 (다른 해) |
| ITX 페이싱 (`pacecal`, 민감도) | 2026-09~10 실측 중앙값. 11월 검증과 날짜 분리 | 실측 보정 |
| 용산 30km/h·800m, 왕십리–청량리 45km/h·600m | v4.20부터 기본 설정에 들어 있는 경험적 속도 제한 | **가정 (미검증)** |
| 수인분당 왕십리 회차 | 본선 공유 여부 미확인. `yard`는 v4.21 대리 작업으로 민감도만 | **미확인** |

## 실행
```
python inputs_v424.py build-kric ../rail_observation/kric_raw/kric_20261201_1427.json
python experiments_v424.py 20261130 kric_ktx_frt_pace --out ../v424_work/p2b
python -m unittest discover -q
```
시나리오 이름은 누적 방식이다: `v423`(v4.23 입력 재현) → `kric` → `kric_ktx` → `kric_ktx_frt` → `_pace` / `_pacecal`, 그리고 선택적으로 `_yard`, `_obsktx`(KTX 진입에 실제 출발 사용).

## 결과
`reports/PHASE2_REPORT_v4_24.md` 참고.

## 시간표 입력 실행기 (`simulate_timetable.py`, 2026-12-02 추가)
사용자 시간표 CSV 한 장으로 하루를 시뮬레이션한다. 형식과 옵션은 파일 머리 주석(`python simulate_timetable.py -h`)에 있다.
```
python simulate_timetable.py export 20261124 my_tt.csv            # 2026 평일 기준 시간표(272편) 꺼내기
python simulate_timetable.py run my_tt.csv --out ../v424_work/tt_my --plot 7-10
python simulate_timetable.py run my_tt.csv --seed 11 --pass --order 900 --rec 0.25   # 검증 설정 + 외생 지연
```
- 엔진·파라미터는 `p5_propagation.py`와 같다(120초 시격, refined pacing, 도착=속도 조절 목표, 정차역 출발=유지 목표).
- 기준 시간표를 그대로 넣으면 `p5_propagation.py`와 같은 결과가 나온다: 20261124 지연 없음, 20261103 `pass order900 rec0.25` 시드 11(`--seed-key 20261103`) 모두 ITX·KTX 70편 진출 지연 0.5초 이내 일치, 차단 손실 합계 동일.
- 출력: `trains.csv`, `stations.csv`, `waits.csv`, `propagation.csv`, `summary.json`, `td.png`.
- 테스트 `test_timetable_input.py` 5개(전체 199개).
- 참고: `viz_v424.py td`는 수인분당(왕십리–청량리)을 구간 전체에 걸쳐 그리는 표시 오류가 있다. 새 실행기의 그림은 고쳤다.

## Phase 7 (실험): 모수 지연 노이즈 (`noise_model.py`, `--delays noise`)
- 구성: 하루 계수(lognormal, σ 0.23) × [종별 진입 지연(0 또는 lognormal) + 정차역 추가 정차시간(열차 계수 × 지수분포 + 드문 큰 사건)]. 모든 노이즈는 지연 방향(≥0)이다.
- 진입 지연(ITX·KTX)은 9~10월 평일 실측에 맞춘 값이다(`python noise_model.py fit`). 광역 진입은 구조만 있고 꺼져 있다. 광역 정차 노이즈는 2026-12-02(준법투쟁일) 실시간 자료에서 정한 **잠정값**이다.
- ITX 정차 노이즈는 넣지 않았다. 9~10월 첨두 정시 ITX 상행의 구간 내 손실이 무정차 열차(CR|YS, +164초)에서 가장 커서, 정차가 아니라 주행·막힘 때문으로 보인다.
- `--ktx-up-entry arrival`: KTX 상행 지연을 청량리 **도착**에 넣는다. 계획 출발 시각은 그대로 유지 목표로 두고, 정차시간은 120초까지 줄어들 수 있다.
- 11월 검증 8일 × 시드 2개, 대피·순서·회복 적용 결과 (KTX 상행 평균 / 10분 이상 비율):

  | 설정 | KTX 상행 | 비고 |
  |---|---|---|
  | 실측 | 128초 / 2.7% | |
  | A 실측 표본 | 199초 / 8.5% | |
  | B 노이즈, 출발 기준 | 168초 / 7.0% | |
  | C 노이즈, 도착 기준 | 62초 / 3.7% | KS 0.58 |
  | D C + 광역 정차 노이즈 | 93초 / 5.5% | |

  도착 기준은 꼬리를 줄였지만 평균이 너무 낮다. 실측 청량리 정차 연장(약 +50초)은 앞 전철을 기다린 시간만으로는 설명되지 않는다. 이 결과에서 다음 후보는 "도착 지연 + 청량리 정차 연장 분포"다. 검증된 기본 설정은 여전히 A다.
- 홀드아웃 재검증 (2026-12-03): 튜닝에 쓰지 않은 준법투쟁 이전 평일 4일(11/6, 13, 16, 23) × 시드 2개.

  | 설정 | KTX 상행 평균 / 10분 이상 | KS | ITX 상행 첨두 평균 |
  |---|---|---|---|
  | 실측 | 164초 / 4.3% | | 123초 |
  | A 실측 표본 | 178초 / 6.6% | 0.13 | 79초 |
  | C 노이즈, 도착 기준 | 103초 / 5.1% | 0.44 | 74초 |
  | D C + 광역 정차 노이즈 | 115초 / 6.6% | 0.43 | 67초 |

  C는 8일에서도 4일에서도 KTX 상행 평균을 약 60초 낮게 낸다. 8일에서 보인 꼬리 개선은 4일에서 재현되지 않았다. 기본 설정은 A로 유지한다. ITX 상행 첨두 과소(약 −45초)는 모든 설정에 공통이다.
- `dispatch_policy.apply_sb_passing`: 대피 쌍 사이에 다른 열차가 끼어들어 교착이 생기면 그 대피를 취소하고 다시 돌린다. 기존에 정상 종료된 실행은 영향이 없다.
- 테스트 `test_noise_model.py` 6개 (전체 205개).
