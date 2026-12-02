"""Research scenario v4.5; NOT an operational railway safety model.
Original v3 topology retained except documented changes.
"""
from __future__ import annotations

import json
import math
import csv
from pathlib import Path
from itertools import combinations
from collections import defaultdict
from dataclasses import replace
from dataclasses import dataclass, field, asdict
from typing import Literal, Optional

Direction = Literal["DN", "UP"]
Kind = Literal["section", "block", "track", "route", "link"]


# ---------------------------------------------------------------------------
# 1. 역 (km는 경원선 용산 기점)
# ---------------------------------------------------------------------------

STATIONS = {
    "YS": ("용산", 0.0),
    "IC": ("이촌", 1.9),
    "SB": ("서빙고", 3.6),
    "HN": ("한남", 5.5),
    "OS": ("옥수", 7.1),
    "EB": ("응봉", 8.9),
    "WS": ("왕십리", 10.3),
    "CR": ("청량리", 12.7),
}
ORDER = list(STATIONS)


# ---------------------------------------------------------------------------
# 2. 자원
# ---------------------------------------------------------------------------

@dataclass
class Resource:
    id: str
    kind: Kind
    station: Optional[str] = None           # track/route/link가 속한 역
    directions: tuple[Direction, ...] = ("DN", "UP")
    lines: tuple[str, ...] = ("GJ", "GJX", "ITX", "KTX", "BD", "FRT")
    length_km: float = 0.0                  # section만
    platform: bool = False                  # 여객 정차 가능
    can_terminate: bool = False             # 시·종착·회차 가능
    through_ok: bool = True                 # 통과 열차가 써도 되는지
    main_line: bool = True
    occupy_s: int = 15                      # route/link 최소 점유(통과) 시간, PLACEHOLDER
    assumed: bool = False
    note: str = ""
    capacity: int = 1
    parent_section: Optional[str] = None
    block_index: Optional[int] = None
    provenance: str = "v3 topology; not independently verified"


R: dict[str, Resource] = {}
NEXT: dict[str, list[str]] = {}
CONFLICTS: set[frozenset[str]] = set()
CONFLICT_INFO = {}


def add(r: Resource):
    R[r.id] = r
    NEXT.setdefault(r.id, [])
    return r.id


def link(a: str, *bs: str):
    for b in bs:
        NEXT[a].append(b)


def conflict(a: str, b: str, why: str = ""):
    CONFLICTS.add(frozenset((a, b)))
    CONFLICT_INFO[tuple(sorted((a,b)))] = why or "v3 route conflict; not independently verified"


PASS = ("GJ", "GJX", "ITX", "KTX", "FRT")   # 경원선 본선 통과 계통
ALL = PASS + ("BD",)

# --- 역간 구간 (방향별 1선) ---------------------------------------------
for a, b in zip(ORDER[:-1], ORDER[1:]):
    L = round(STATIONS[b][1] - STATIONS[a][1], 2)
    add(Resource(f"{a}>{b}", "section", directions=("DN",), lines=ALL if a == "WS" else PASS, length_km=L))
    add(Resource(f"{b}>{a}", "section", directions=("UP",), lines=ALL if a == "WS" else PASS, length_km=L))

# --- 중간역 (상대식 2면 2선) ---------------------------------------------
for st in ("IC", "HN", "OS", "EB"):
    add(Resource(f"{st}-DN", "track", st, ("DN",), PASS, platform=True))
    add(Resource(f"{st}-UP", "track", st, ("UP",), PASS, platform=True))

# --- 서빙고 (2면 4선, 방향별 본선 + 대피선) --------------------------------
add(Resource("SB-DN-MAIN", "track", "SB", ("DN",), PASS, platform=True))
add(Resource("SB-DN-LOOP", "track", "SB", ("DN",), PASS, platform=True, main_line=False,
             note="하행 대피선"))
add(Resource("SB-UP-MAIN", "track", "SB", ("UP",), PASS, platform=True))
add(Resource("SB-UP-LOOP", "track", "SB", ("UP",), PASS, platform=True, main_line=False,
             note="상행 대피선"))

# --- 용산 -----------------------------------------------------------------
add(Resource("YS-GJ-DN", "track", "YS", ("DN",), ("GJ", "GJX"), platform=True, note="용산선(효창공원앞)에서 직결"))
add(Resource("YS-GJ-UP", "track", "YS", ("UP",), ("GJ", "GJX"), platform=True, note="용산선으로 직결"))
add(Resource("YS-KTX", "track", "YS", ("DN", "UP"), ("KTX", "FRT"),
             note="서울역·고양기지 <-> 청량리 KTX-이음 통과선, 화물 경원선 입선"))
add(Resource("YS-TERM", "track", "YS", ("DN", "UP"), ("ITX", "GJ", "GJX"), platform=True,
             can_terminate=True, through_ok=False,
             note="고가 경원선 직결선. ITX-청춘·용산 시종착 전동차 회차"))
# 용산 동측 인상부 진로 (track <-> 용산~이촌 구간)
for t in ("GJ", "KTX", "TERM"):
    add(Resource(f"J_YS:{t}>DN", "route", "YS", ("DN",), R[f"YS-{t if t != 'GJ' else 'GJ-DN'}"].lines,
                 assumed=True))
    add(Resource(f"J_YS:UP>{t}", "route", "YS", ("UP",), R[f"YS-{t if t != 'GJ' else 'GJ-UP'}"].lines,
                 assumed=True))

# --- 왕십리 ---------------------------------------------------------------
add(Resource("WS-GJ-DN", "track", "WS", ("DN",), PASS, platform=True))
add(Resource("WS-GJ-UP", "track", "WS", ("UP",), PASS, platform=True))
add(Resource("WS-BD-3", "track", "WS", ("DN",), ("BD",), platform=True, can_terminate=True,
             note="수인분당선 청량리 방면·당역 종착"))
add(Resource("WS-BD-4", "track", "WS", ("UP",), ("BD",), platform=True, can_terminate=True,
             note="수인분당선 서울숲 방면"))
add(Resource("L_WS", "link", "WS", ("DN", "UP"), ("BD",), occupy_s=40,
             note="OSM: 분당선 측 -> 건넘선 -> 경원선 상선 -> 본선 건넘선 -> 하선. 양방향 공유"))
add(Resource("J_WS:GJ>DN", "route", "WS", ("DN",), PASS))
add(Resource("J_WS:UP>GJ", "route", "WS", ("UP",), PASS))
add(Resource("J_WS:L>DN", "route", "WS", ("DN",), ("BD",), assumed=True,
             note="연결선 -> 하선 합류. 연결선이 상선 쪽에 있다고 가정하면 상선을 평면 횡단"))
add(Resource("J_WS:UP>L", "route", "WS", ("UP",), ("BD",), assumed=True,
             note="상선 -> 연결선 분기"))

# 왕십리 경원선 2면 7선 (OSM 확인): 수인분당선 승강장 북쪽 막다른 반복선 2선 (가위 건넘선으로 접속).
# 왕십리 종착 수인분당선 회차용. 청량리 연결 경로와 분기부를 공유하므로 연결선과 충돌.
add(Resource("WS-TB1", "track", "WS", ("DN", "UP"), ("BD_TURN",), can_terminate=True, through_ok=False,
             note="수인분당선 반복선 1 (회차)"))
add(Resource("WS-TB2", "track", "WS", ("DN", "UP"), ("BD_TURN",), can_terminate=True, through_ok=False,
             note="수인분당선 반복선 2 (회차)"))

# --- 청량리 (4면 9선, 승강장 번호별 용도는 출처 확인) -----------------------
add(Resource("CR-3", "track", "CR", ("DN",), ("KTX", "FRT"), platform=True, can_terminate=True,
             note="강릉선 KTX 동해 방면, 중앙선 KTX 원주·안동·부전 방면"))
add(Resource("CR-4", "track", "CR", ("DN",), ("GJ", "GJX", "ITX"), platform=True, can_terminate=True,
             note="경의중앙선 구리·덕소·용문 방면, ITX-청춘 춘천 방면"))
add(Resource("CR-5", "track", "CR", ("UP",), ("GJ", "GJX", "ITX"), platform=True, can_terminate=True,
             note="경의중앙선 문산 방면, ITX-청춘 용산 방면"))
add(Resource("CR-6", "track", "CR", ("UP",), ("KTX", "FRT"), platform=True, can_terminate=True,
             note="강릉선·중앙선 KTX 서울·행신 방면"))
add(Resource("CR-7", "track", "CR", ("DN", "UP"), (), platform=True, note="중앙선 시발 (구간 밖), 집계만"))
add(Resource("CR-8", "track", "CR", ("DN", "UP"), (), platform=True, note="중앙선 시발 (구간 밖), 집계만"))
add(Resource("CR-BD", "track", "CR", ("DN", "UP"), ("BD",), platform=True, can_terminate=True,
             assumed=True, note="수인분당선 승강장. 번호·위치 미확인, 상선 쪽 가정"))
add(Resource("CR-X1", "track", "CR", ("DN", "UP"), (), assumed=True, note="나머지 선로 (4면 9선 중), 용도 미확인"))
add(Resource("CR-X2", "track", "CR", ("DN", "UP"), (), assumed=True, note="나머지 선로 (4면 9선 중), 용도 미확인"))
for t in ("3", "4"):
    add(Resource(f"J_CR:DN>{t}", "route", "CR", ("DN",), R[f"CR-{t}"].lines))
for t in ("5", "6"):
    add(Resource(f"J_CR:{t}>UP", "route", "CR", ("UP",), R[f"CR-{t}"].lines))
add(Resource("J_CR:XO", "route", "CR", ("DN",), ("BD",), assumed=True,
             note="하선 -> 상선 건넘선 (수인분당선 착발선 진입용, 가정)"))
add(Resource("J_CR:BDLINK", "route", "CR", ("DN", "UP"), ("BD",), assumed=True,
             note="상선 <-> 수인분당선 착발선 연결, 양방향 공유"))


# ---------------------------------------------------------------------------
# 3. 연결 관계 (NEXT)
# ---------------------------------------------------------------------------

# 용산 하행: track -> 진로 -> YS>IC
link("YS-GJ-DN", "J_YS:GJ>DN"); link("J_YS:GJ>DN", "YS>IC")
link("YS-KTX", "J_YS:KTX>DN"); link("J_YS:KTX>DN", "YS>IC")
link("YS-TERM", "J_YS:TERM>DN"); link("J_YS:TERM>DN", "YS>IC")
# 용산 상행: IC>YS -> 진로 -> track
link("IC>YS", "J_YS:UP>GJ", "J_YS:UP>KTX", "J_YS:UP>TERM")
link("J_YS:UP>GJ", "YS-GJ-UP"); link("J_YS:UP>KTX", "YS-KTX"); link("J_YS:UP>TERM", "YS-TERM")


def station_tracks(st: str, d: Direction) -> list[str]:
    return [r.id for r in R.values() if r.kind == "track" and r.station == st and d in r.directions]


# 중간역: 구간 -> 역 선로 -> 다음 구간
for k, st in enumerate(ORDER[1:-2], start=1):          # IC, SB, HN, OS, EB
    prev_st, next_st = ORDER[k - 1], ORDER[k + 1]
    for t in station_tracks(st, "DN"):
        link(f"{prev_st}>{st}", t); link(t, f"{st}>{next_st}")
    for t in station_tracks(st, "UP"):
        link(f"{next_st}>{st}", t); link(t, f"{st}>{prev_st}")

# 왕십리
link("EB>WS", "WS-GJ-DN"); link("WS-GJ-DN", "J_WS:GJ>DN"); link("J_WS:GJ>DN", "WS>CR")
link("WS-BD-3", "L_WS"); link("L_WS", "J_WS:L>DN"); link("J_WS:L>DN", "WS>CR")
link("CR>WS", "J_WS:UP>GJ", "J_WS:UP>L")
link("J_WS:UP>GJ", "WS-GJ-UP"); link("WS-GJ-UP", "WS>EB")
link("J_WS:UP>L", "L_WS")
NEXT["L_WS"].append("WS-BD-4")   # 상행 BD: 연결선 -> 4번 선

# 청량리
link("WS>CR", "J_CR:DN>3", "J_CR:DN>4", "J_CR:XO")
link("J_CR:DN>3", "CR-3"); link("J_CR:DN>4", "CR-4")
link("CR-5", "J_CR:5>UP"); link("CR-6", "J_CR:6>UP")
link("J_CR:5>UP", "CR>WS"); link("J_CR:6>UP", "CR>WS")
link("J_CR:XO", "J_CR:BDLINK"); link("J_CR:BDLINK", "CR-BD", "CR>WS")
link("CR-BD", "J_CR:BDLINK")


# ---------------------------------------------------------------------------
# 4. 충돌표 (ASSUMED 배치 기준)
# ---------------------------------------------------------------------------
# 규칙: 같은 분기기를 공유하는 같은 방향 진로끼리 충돌, 반대선을 평면으로 가로지르는 진로는
#       반대 방향 진로 전부와 충돌.

# 용산: 하행 합류 3개는 같은 합류 분기기 공유, 상행 분기 3개도 공유
for grp in (["J_YS:GJ>DN", "J_YS:KTX>DN", "J_YS:TERM>DN"],
            ["J_YS:UP>GJ", "J_YS:UP>KTX", "J_YS:UP>TERM"]):
    for i in range(len(grp)):
        for j in range(i + 1, len(grp)):
            conflict(grp[i], grp[j])
# OSM 확인: KTX 통과선은 경원선 하선에 직접 접속(경의중앙 하행 건넘선과 같은 지점), 상선과 직접 연결 없음
# -> 하행 KTX는 상선과 충돌 없음. 상행 KTX·회차선 진입은 하선을 거쳐야 함 -> 하행 진로 전부와 충돌 (OSM 기반 추정)
for up in ("J_YS:UP>KTX", "J_YS:UP>TERM"):
    for dn in ("J_YS:GJ>DN", "J_YS:KTX>DN", "J_YS:TERM>DN"):
        conflict(up, dn)

# 왕십리 (출처 확인): 분당선 열차가 경의중앙선에 진입할 때 반대편 선로를 평면으로 건넘
conflict("J_WS:L>DN", "J_WS:GJ>DN")        # 같은 합류 분기기
conflict("J_WS:L>DN", "J_WS:UP>GJ")        # 상선 평면 횡단 (확인)
conflict("J_WS:L>DN", "J_WS:UP>L")
conflict("J_WS:UP>L", "J_WS:UP>GJ")        # 같은 분기 분기기

# 청량리: 하행은 3·4번(하선 쪽), 상행은 5·6번(상선 쪽) -> 본 흐름끼리 평면교차 없음 (번호 용도 확인)
conflict("J_CR:DN>3", "J_CR:DN>4")         # 같은 분기기
conflict("J_CR:DN>3", "J_CR:XO")
conflict("J_CR:DN>4", "J_CR:XO")
conflict("J_CR:5>UP", "J_CR:6>UP")         # 같은 합류 분기기
# 수인분당선 착발선이 상선 쪽에 있다고 가정 -> 도착 시 건넘선으로 상선 점유
for up in ("J_CR:5>UP", "J_CR:6>UP"):
    conflict("J_CR:XO", up)
    conflict("J_CR:BDLINK", up)



# 5. v4 topology and source/assumption metadata
SOURCE = '폐색구간별 속도_왕십리-청량리.docx (user-provided; not independently verified)'
ASSUMPTIONS = {
    'block_layout': '200 m nominal on WS–CR from supplied scenario; extrapolated elsewhere. No signal survey. Remainder at end of DN, reversed in UP.',
    'speed': '90 km/h inferred from 200 m / 8 s on WS–CR; elsewhere v3 limits retained. 60 km/h at passing passenger platforms as supplied; non-platform boundary speeds assumed.',
    'station_allowance': '5 s additional station event allowance (not measured; distance remains station-to-station); 20 s final clearance margin. Dwell 30/60 s and non-WS–CR speed limits carried from v3 placeholders.',
    'junction': 'v3 junction locations retained; added SB and WS-TB conflict assumptions. Conservative crossing/route clearance, not interlocking data.',
    'headway': 'Operational scenario: default 180 s entry-to-entry on each common directional block; optional fixed 120–240 s or ordered service matrix. Physical release + braking proxy on blocks (3 s on other exclusive resources) remains separate. Values are research assumptions, not verified operational or safety limits.',
    'tail': 'Conservative lookahead until downstream block ends covering train length, or a stopping/terminal track of assumed 400 m storage (front arrival + 20 s). Final release +20 s. This avoids holding the approach throughout a siding dwell. Actual clearance unknown.',
    'freight': '400 m, 70 km/h, acceleration 1, braking 1.5 km/h/s all placeholder; excluded from supplied source.',
    'turnaround': '180 s minimum for BD and GJ, 300 s for ITX, provisional. Explicit pairing optional, not inferred from timetable.',
    'loop': '40 km/h station boundary speed, 10 s allowance and 400 m usable length placeholder; mandatory actual stop for holding a through train.',
    'scope': 'No measured timetable, signal blocks, gradients, actual platform lengths, or verified crossover geometry. Research only.'
}
SECTION_LAYOUT = {}
# Add SB common entry/exit in each direction before splitting sections.
for d, incoming, outgoing in [('DN','IC>SB','SB>HN'),('UP','HN>SB','SB>IC')]:
    en, ex = f'J_SB:{d}_ENTRY', f'J_SB:{d}_EXIT'
    for rid in (en,ex):
        add(Resource(rid,'route','SB',(d,),PASS,occupy_s=10,assumed=True,note='Shared turnout; provisional'))
    tracks = [f'SB-{d}-MAIN',f'SB-{d}-LOOP']
    NEXT[incoming] = [en]; NEXT[en] = tracks; NEXT[ex] = [outgoing]
    for t in tracks: NEXT[t] = [ex]

# Turnback legs at WS, with shared platforms and conservative common throat conflicts.
for t in ('WS-BD-3','WS-BD-4'):
    R[t].lines += ('BD_TURN',)
for i in (1,2):
    tb=f'WS-TB{i}'; a=f'J_WS:TB{i}_IN'; b=f'J_WS:TB{i}_OUT'
    add(Resource(a,'route','WS',('DN',),('BD_TURN',),occupy_s=25,assumed=True))
    add(Resource(b,'route','WS',('UP',),('BD_TURN',),occupy_s=25,assumed=True))
    link('WS-BD-3',a); link(a,tb); link(tb,b); link(b,'WS-BD-4')
turn_routes=[f'J_WS:TB{i}_{d}' for i in (1,2) for d in ('IN','OUT')]
for a,b in combinations(turn_routes,2): conflict(a,b,'Assumed shared turnback throat')
for a in turn_routes:
    for b in ('L_WS','J_WS:L>DN','J_WS:UP>L'):
        conflict(a,b,'Assumed shared BD extension/turnback throat')
# Split every directional section into blocks. Both directions share chainage boundaries,
# not resource IDs (double track). Remainder stays at high-km end.
for rid in list(R):
    old=R[rid]
    if old.kind!='section': continue
    a,b=rid.split('>'); total=round(old.length_km*1000)
    lengths=[200]*(total//200)+([total%200] if total%200 else [])
    if old.directions==('UP',): lengths.reverse()
    ids=[]
    for i,L in enumerate(lengths,1):
        bid=f'{rid}:B{i:02d}'; ids.append(bid)
        add(Resource(bid,'block',directions=old.directions,lines=old.lines,length_km=L/1000,
                     assumed=True,parent_section=rid,block_index=i,provenance=SOURCE if set((a,b))=={'WS','CR'} else '200 m extrapolation from supplied WS–CR scenario'))
    successors=NEXT[rid][:]
    for src,targets in list(NEXT.items()):
        if rid in targets: NEXT[src]=[ids[0] if x==rid else x for x in targets]
    for x,y in zip(ids,ids[1:]): NEXT[x]=[y]
    NEXT[ids[-1]]=successors
    SECTION_LAYOUT[rid]=ids
    del R[rid]; del NEXT[rid]
# Crossing vs adjacent block: provisional, conservative because exact crossover chainage unknown.
for a,b in [('J_YS:UP>KTX','YS>IC'),('J_YS:UP>TERM','YS>IC'),('J_WS:L>DN','CR>WS'),('J_CR:XO','CR>WS')]:
    block=SECTION_LAYOUT[b][0 if b in ('YS>IC','CR>WS') and a!='J_WS:L>DN' else -1]
    conflict(a,block,'Assumed adjacent block overlap; conservative unknown switch position')
# BD crossing at WS may also overlap the connector itself (v3 says it includes crossing).
conflict('L_WS','J_WS:UP>GJ','Conservative connector overlap with opposing main route')
conflict('L_WS',SECTION_LAYOUT['CR>WS'][-1],'Conservative connector overlap with opposing last block')
# NOTE: L_WS also used by UP train itself; conflicts enforced between different trains only.

@dataclass(frozen=True)
class Service:
    key: str
    name: str
    line: str
    stops: tuple[str,...]
    vmax_kmh: float
    length_m: int
    accel_kmh_s: float
    brake_kmh_s: float
    dwell_s: int
    origin_dn: str='YS'
    dest_dn: str='CR'
    starts_in_section_dn: bool=False
    ends_in_section_dn: bool=False
    turn_s: int=0
    provenance: str=SOURCE

SERVICES={
 'GJ':Service('GJ','경의중앙 완행','GJ',tuple(ORDER),90,160,3,3.5,30),
 'GJX':Service('GJX','중앙선 급행','GJX',('YS','IC','OS','WS','CR'),90,160,3,3.5,30),
 'ITX':Service('ITX','ITX-청춘','ITX',('YS','OS','WS','CR'),100,160,2,3,60,starts_in_section_dn=True,turn_s=300),
 'KTX':Service('KTX','KTX-이음','KTX',('CR',),100,150,2,2.7,120),
 'BD':Service('BD','수인분당 청량리 연장','BD',('WS','CR'),80,160,3,3.5,30,origin_dn='WS',ends_in_section_dn=True,turn_s=180),
 'FRT':Service('FRT','화물·임시','FRT',(),70,400,1,1.5,0,provenance='placeholder'),
 'BD_TURN':Service('BD_TURN','수인분당 왕십리 회차','BD_TURN',('WS',),80,160,3,3.5,30,origin_dn='WS',dest_dn='WS',ends_in_section_dn=True,turn_s=180),
}
SERVICES['GJ_TERM']=replace(SERVICES['GJ'],key='GJ_TERM',name='경의중앙 용산 시종착',starts_in_section_dn=True,turn_s=180)
SERVICES['GJX_TERM']=replace(SERVICES['GJX'],key='GJX_TERM',name='중앙선 급행 용산 시종착',starts_in_section_dn=True,turn_s=180)
SERVICES['ITX_WS_PASS']=replace(SERVICES['ITX'],key='ITX_WS_PASS',name='ITX 왕십리 무정차 (자료 조건)',stops=('YS','OS','CR'))

@dataclass(frozen=True)
class Train:
    id: str
    service: str
    direction: Direction
    earliest_entry_s: float=0
    priority: float=1
    stops_override: Optional[tuple[str,...]]=None
    scheduled_exit_s: Optional[float]=None
    length_override_m: Optional[int]=None
    dwell_override_s: dict[str,float]=field(default_factory=dict)
    speed_scenario: str="reference"
    junction_scenario: str="reference"
    dwell_scenario: str="nominal"
    allowance_scenario: str="none"  # physical baseline by default; opt in for planned events
    traffic_caps_kmh: dict[str,float]=field(default_factory=dict)
    signal_stop_after: tuple[str,...]=()  # explicitly designated experimental stop boundaries


DWELL_SCENARIOS = ('legacy', 'nominal', 'peak45', 'peak60')
TRANSFER_STATIONS = ('YS','IC','OS','WS','CR')
DWELL_EVIDENCE = {
    'metro': 'KSR2024F027 and KSR2022A057: 30s planned, crowded stations can reach 60s; not measured on this corridor.',
    'ITX': 'GrepBoard TAGO planned timetable 2026-11-23 to 27: six DN Wangsimni stops 60s. Oksu and UP Wangsimni cross-week matches also 60s; not same-day observations.',
    'KTX': 'KSR2014S204: major KTX stations 120s. 2026-11-16 third-party train timetable samples at CR range 60-180s. 120s nominal; train override recommended.',
    'FRT': 'No scheduled passenger dwell; operational stops require explicit stop and override.',
    'peak': '45s / 60s at selected transfer stations for metropolitan trains only; research sensitivity, not measured nor automatically time-triggered.',
    'scope': 'Passenger dwell excludes 5s track event proxy, 10s loop proxy, additional waits and turnaround. No extra distance.'
}

def scheduled_dwell_s(t: Train, station: str) -> float:
    """Passenger/explicit station dwell only. Override is absolute, not additive."""
    s=effective(t)
    if t.dwell_scenario not in DWELL_SCENARIOS: raise ValueError('Unknown dwell scenario')
    for st,v in t.dwell_override_s.items():
        if st not in s.stops or not math.isfinite(v) or v<0: raise ValueError('Invalid dwell override: '+str(st))
    if station not in s.stops: return 0.0
    if station in t.dwell_override_s: return float(t.dwell_override_s[station])
    if t.dwell_scenario=='legacy' and s.key=='KTX': return 60.0
    if t.dwell_scenario in ('peak45','peak60') and s.line in ('GJ','GJX','BD','BD_TURN') and station in TRANSFER_STATIONS:
        return float(t.dwell_scenario[4:])
    return float(s.dwell_s)

@dataclass
class Plan:
    train: Train
    route: list[str]
    entry_s: float
    waits_s: dict[str,float]=field(default_factory=dict)

@dataclass(frozen=True)
class Turnaround:
    arrival_id: str
    departure_id: str
    min_s: Optional[float]=None

@dataclass(frozen=True)
class Occupancy:
    resource: str
    start: float
    end: float
    owner: str
    service: Optional[str]=None
    train_id: Optional[str]=None
    # owner may be shared by paired legs; conflicts within a valid paired vehicle ignored


def effective(t: Train) -> Service:
    s=SERVICES[t.service]
    if t.direction not in ('DN','UP'): raise ValueError('Invalid direction')
    if t.stops_override is not None:
        allowed=set(ORDER[ORDER.index(s.origin_dn):ORDER.index(s.dest_dn)+1])
        if not set(t.stops_override)<=allowed: raise ValueError('Stop outside service corridor')
        if s.key=='BD_TURN' and 'WS' not in t.stops_override: raise ValueError('Turnback requires WS stop')
        s=replace(s,stops=tuple(t.stops_override))
    if t.length_override_m is not None:
        if t.length_override_m<=0: raise ValueError('Invalid length')
        s=replace(s,length_m=t.length_override_m)
    return s


def _ends(s,d):
    return (s.origin_dn,s.dest_dn,s.starts_in_section_dn,s.ends_in_section_dn) if d=='DN' else (s.dest_dn,s.origin_dn,s.ends_in_section_dn,s.starts_in_section_dn)


def _usable(r,s,d,terminal):
    if s.line not in r.lines or d not in r.directions: return False
    if r.kind=='track':
        if r.station in s.stops and not r.platform: return False
        if terminal and not r.can_terminate: return False
        if not terminal and not r.through_ok: return False
    return True


def candidate_routes(svc_key: str,d: Direction,train: Optional[Train]=None):
    t=train or Train('_',svc_key,d); s=effective(t)
    if svc_key=='BD_TURN':
        return [['WS-BD-3',f'J_WS:TB{i}_IN',f'WS-TB{i}'] if d=='DN' else [f'WS-TB{i}',f'J_WS:TB{i}_OUT','WS-BD-4'] for i in (1,2)]
    o,e,start_in,end_in=_ends(s,d)
    if (start_in and o not in s.stops) or (end_in and e not in s.stops): return []
    routes=[]
    def dfs(path):
        cur=R[path[-1]]
        if cur.kind=='track' and cur.station==e:
            if s.length_m<=400 or all(R[x].main_line for x in path): routes.append(path)
            return
        for n in NEXT[cur.id]:
            if n not in path and _usable(R[n],s,d,R[n].kind=='track' and R[n].station==e and end_in): dfs(path+[n])
    for r in R.values():
        if r.kind=='track' and r.station==o and _usable(r,s,d,start_in): dfs([r.id])
    return routes


def block_profile(lengths_m,v_start_kmh,v_end_kmh,vmax_kmh,accel_kmh_s,brake_kmh_s):
    """Continuous trapezoidal/triangular speed envelope; integrate exactly per block."""
    v0,v1,cap,a,b=[x/3.6 for x in (v_start_kmh,v_end_kmh,vmax_kmh,accel_kmh_s,brake_kmh_s)]
    L=sum(lengths_m)
    if min(a,b,cap,L)<=0 or min(v0,v1)<0 or max(v0,v1)>cap+1e-9: raise ValueError('Invalid profile')
    if v1*v1>v0*v0+2*a*L+1e-8 or v0*v0>v1*v1+2*b*L+1e-8: raise ValueError('Unreachable boundary speed')
    peak=min(cap,math.sqrt((2*a*b*L+b*v0*v0+a*v1*v1)/(a+b)))
    xa=(peak*peak-v0*v0)/(2*a); xb=L-(peak*peak-v1*v1)/(2*b)
    def elapsed(x):
        x=min(L,max(0,x))
        if x<=xa: return (math.sqrt(max(0,v0*v0+2*a*x))-v0)/a
        ta=(peak-v0)/a
        if x<=xb: return ta+(x-xa)/peak
        return ta+(xb-xa)/peak+(peak-math.sqrt(max(0,v1*v1+2*b*(L-x))))/b
    out=[]; pos=0
    for l in lengths_m:
        out.append(elapsed(pos+l)-elapsed(pos)); pos+=l
    return out


def _legacy_min_times(route,svc_key,train=None):
    """Front-event durations; not exclusive occupancy durations. Seconds, unrounded."""
    t=train or Train('_',svc_key,'DN'); s=effective(t); out=[]; i=0
    scheduled_dwell_s(t, '')  # validate overrides even for non-stopping trains
    while i<len(route):
        r=R[route[i]]
        if r.kind=='block':
            j=i+1
            while j<len(route) and R[route[j]].parent_section==r.parent_section: j+=1
            prev=next(R[x] for x in reversed(route[:i]) if R[x].kind=='track')
            nxt=next(R[x] for x in route[j:] if R[x].kind=='track')
            cap=(90 if s.key!='FRT' else 70) if set(r.parent_section.split('>'))=={'WS','CR'} else s.vmax_kmh
            def speed(t):
                if t.station in s.stops: return 0
                if not t.main_line: return min(40,cap)
                return min(60,cap)
            out.extend(block_profile([R[x].length_km*1000 for x in route[i:j]],speed(prev),speed(nxt),cap,s.accel_kmh_s,s.brake_kmh_s)); i=j; continue
        if r.kind=='track':
            dwell=0
            if r.platform and r.station in s.stops:
                dwell=scheduled_dwell_s(t,r.station)
            out.append(5+dwell+(10 if not r.main_line else 0))
        else: out.append(r.occupy_s)
        i+=1
    return out


# Speed evidence: 2020 archived metropolitan operating rules, tables 2/3;
# NOT asserted to be legally applicable to this mixed ATP/ATS corridor.
CURVE_TABLE = [(130,35,20),(150,40,20),(200,50,30),(250,55,30),(300,60,35),(350,65,40),(400,75,45),(500,80,45),(700,100,60)]
TURNOUT_SINGLE={8:25,10:35,12:45,15:55}
TURNOUT_DOUBLE={8:35,10:45,12:55,15:70}
SPEED_SCENARIOS = {
    'legacy': {'main_cap':None,'approach':False,'description':'exact v4.1 behavior'},
    'historical90': {'main_cap':90,'approach':False,'description':'90 km/h historical EMU reference extrapolated to all train types, train cap also enforced'},
    'reference': {'main_cap':90,'approach':True,'description':'historical90 plus provisional diverging-route approach zones'},
    'sensitivity80': {'main_cap':80,'approach':True,'description':'80 km/h outside WS-CR, 90 on WS-CR; not measured'},
    'sensitivity70': {'main_cap':70,'approach':True,'description':'70 km/h outside WS-CR, 90 on WS-CR; not measured'},
    'sensitivity60': {'main_cap':60,'approach':True,'description':'60 km/h outside WS-CR, 90 on WS-CR; not measured'},
}
# These are route-dependent proxy caps, NOT identified turnout numbers or chainages.
# Only an adjacent modeled block (100/200 m) is affected; legacy route time retained.
ROUTE_APPROACH_CAPS = {
 'J_YS:KTX>DN':55,'J_YS:TERM>DN':45,'J_YS:UP>KTX':45,'J_YS:UP>TERM':45,
 'J_WS:L>DN':35,'J_WS:UP>L':35,'L_WS':35,'J_CR:XO':35,'J_CR:BDLINK':35,
}
SPEED_INPUT_PATH=Path(__file__).with_name('block_speed_inputs.csv')

def load_speed_inputs(path=SPEED_INPUT_PATH):
    rows={}
    with open(path,encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            rid=row['block_id']
            if rid not in R or R[rid].kind!='block' or rid in rows: raise ValueError('Invalid/duplicate block '+rid)
            if any(row.get(k,'').strip() for k in ('official_limit_kmh','osm_maxspeed_kmh','radius_m','cant_mm','cant_deficiency_mm')) and not row.get('source','').strip():
                raise ValueError('Speed input requires source: '+rid)
            rows[rid]=row
    if set(rows)!={r.id for r in R.values() if r.kind=='block'}: raise ValueError('Missing block data')
    return rows

def curve_cap(radius_m, turnout_adjacent=False):
    if not math.isfinite(radius_m) or radius_m<130: raise ValueError('Radius outside reference table; supply separate verified cap')
    return next(x[2 if turnout_adjacent else 1] for x in reversed(CURVE_TABLE) if radius_m>=x[0])

def _num(row,k):
    value=row.get(k,'').strip()
    if not value: return None
    x=float(value)
    if not math.isfinite(x) or x<0 or (x==0 and k not in ('cant_mm','cant_deficiency_mm')): raise ValueError('Invalid '+k)
    return x

def evidence_cap(row):
    # A verified operator cap supersedes reference assumptions (but not vehicle cap).
    # OSM/geometry entries are research proxies, never promoted to official.
    official=_num(row,'official_limit_kmh')
    if official is not None: return official
    caps=[]
    osm=_num(row,'osm_maxspeed_kmh'); radius=_num(row,'radius_m'); cant=_num(row,'cant_mm'); deficit=_num(row,'cant_deficiency_mm')
    if osm is not None: caps.append(osm)
    if radius is not None:
        caps.append(curve_cap(radius,row.get('turnout_adjacent','').lower()=='yes'))
        if cant is not None and deficit is not None:
            if cant+deficit<=0: raise ValueError('Zero cant + deficiency')
            caps.append(math.sqrt(radius*(cant+deficit)/11.8))
    if (cant is not None or deficit is not None) and radius is None: raise ValueError('Cant data requires radius')
    return min(caps) if caps else None

# Loaded after graph construction. All 130 rows are initially unknown.
SPEED_INPUTS=load_speed_inputs() if SPEED_INPUT_PATH.exists() else {}

def route_speed_caps(route,svc_key,train=None):
    """Effective speed caps on front motion, keyed by block. No route cap on unrelated main-line trains."""
    t=train or Train('_',svc_key,'DN'); s=effective(t); scenario=SPEED_SCENARIOS[t.speed_scenario]; out={}
    for i,rid in enumerate(route):
        r=R[rid]
        if r.kind!='block': continue
        is_ws=set(r.parent_section.split('>'))=={'WS','CR'}
        if t.speed_scenario=='legacy':
            out[rid]=(70 if s.key=='FRT' else 90) if is_ws else s.vmax_kmh
            continue
        cap=min(s.vmax_kmh,90 if is_ws else scenario['main_cap'])
        row=SPEED_INPUTS.get(rid,{})
        ev=evidence_cap(row)
        if ev is not None:
            cap=min(s.vmax_kmh,ev) if _num(row,'official_limit_kmh') is not None else min(cap,ev)
        # Adjacent route/track segment, bounded by the next station-track or block.
        # The true switch distance is unknown: one block is an explicitly hypothetical zone.
        if scenario['approach']:
            for step in (-1,1):
                j=i+step
                while 0<=j<len(route) and R[route[j]].kind!='block':
                    x=route[j]; q=R[x]
                    if x in ROUTE_APPROACH_CAPS: cap=min(cap,ROUTE_APPROACH_CAPS[x])
                    if q.kind=='track':
                        if not q.main_line: cap=min(cap,40)
                        break
                    j+=step
        out[rid]=cap
    return out

def variable_block_profile(lengths_m,caps_kmh,v_start_kmh,v_end_kmh,accel_kmh_s,brake_kmh_s):
    """Forward/backward propagation of feasible boundary speeds, then exact per-block integration."""
    n=len(lengths_m)
    if n==0 or len(caps_kmh)!=n or min(lengths_m)<=0 or min(caps_kmh)<=0: raise ValueError('Invalid block list')
    a,b=accel_kmh_s/3.6,brake_kmh_s/3.6
    if min(a,b)<=0: raise ValueError('Invalid acceleration')
    caps=[c/3.6 for c in caps_kmh]
    v=[min(v_start_kmh/3.6,caps[0])]+[min(caps[i-1],caps[i]) for i in range(1,n)]+[min(v_end_kmh/3.6,caps[-1])]
    if min(v)<0: raise ValueError('Invalid endpoint speed')
    for i,L in enumerate(lengths_m): v[i+1]=min(v[i+1],math.sqrt(v[i]**2+2*a*L))
    for i in range(n-1,-1,-1): v[i]=min(v[i],math.sqrt(v[i+1]**2+2*b*lengths_m[i]))
    durations=[block_profile([L],v[i]*3.6,v[i+1]*3.6,caps_kmh[i],accel_kmh_s,brake_kmh_s)[0] for i,L in enumerate(lengths_m)]
    return durations,[x*3.6 for x in v]

def _v42_min_times(route,svc_key,train=None):
    t=train or Train('_',svc_key,'DN'); s=effective(t)
    if t.speed_scenario=='legacy': return _legacy_min_times(route,svc_key,t)
    caps=route_speed_caps(route,svc_key,t)
    # Preserve the old non-block durations exactly: isolate speed-cap effects.
    out=_legacy_min_times(route,svc_key,t)
    # Use common speed at a through station, even if neighboring block caps differ.
    # Flatten motion into successive blocks, keeping station constraints at boundaries.
    idx=[i for i,rid in enumerate(route) if R[rid].kind=='block']
    if not idx: return out
    boundaries=[]
    for k in range(len(idx)+1):
        a=idx[k-1]+1 if k else 0; b=idx[k] if k<len(idx) else len(route)
        tracks=[R[route[z]] for z in range(a,b) if R[route[z]].kind=='track']
        cap=min([caps[route[idx[j]]] for j in (k-1,k) if 0<=j<len(idx)])
        if any(q.station in s.stops for q in tracks): cap=0
        elif tracks: cap=min(cap,40 if any(not q.main_line for q in tracks) else 60)
        boundaries.append(cap)
    # General envelope with intermediate station stops/through caps.
    v=[x/3.6 for x in boundaries]; a=s.accel_kmh_s/3.6; b=s.brake_kmh_s/3.6
    L=[R[route[i]].length_km*1000 for i in idx]
    for k,l in enumerate(L): v[k+1]=min(v[k+1],math.sqrt(v[k]**2+2*a*l))
    for k in range(len(L)-1,-1,-1): v[k]=min(v[k],math.sqrt(v[k+1]**2+2*b*L[k]))
    for k,i in enumerate(idx): out[i]=block_profile([L[k]],v[k]*3.6,v[k+1]*3.6,caps[route[i]],s.accel_kmh_s,s.brake_kmh_s)[0]
    return out

# Step 2: approach geometry is hypothetical. Preserve all block boundaries and distances.
# The old route/link events are abstract times, not measured movement times.
JUNCTION_SCENARIOS = {
    'v42': {'zone_m':0,'ordinary_cap':None,'platform_m':0,'retain_route_s':True},
    'reference': {'zone_m':200,'ordinary_cap':60,'platform_m':100,'retain_route_s':False},
    'retained': {'zone_m':200,'ordinary_cap':60,'platform_m':100,'retain_route_s':True},
    'restrictive': {'zone_m':300,'ordinary_cap':45,'platform_m':150,'retain_route_s':False},
}
# No claimed actual turnouts or chainage: ordinary routes are sensitivity assumptions.
# Each zone lies INSIDE the existing distance; no additional meters.
def _adjacent_blocks(route,i,step,limit_m):
    result=[]; remaining=limit_m; j=i+step
    while 0<=j<len(route) and remaining>1e-9:
        q=R[route[j]]
        if q.kind=='track': break
        if q.kind=='block':
            length=q.length_km*1000; span=min(remaining,length)
            result.append((q.id,0.0 if step==1 else length-span,span if step==1 else length))
            remaining-=span
        j+=step
    return result

def approach_zones(route,svc_key,train=None):
    t=train or Train('_',svc_key,'DN'); s=effective(t); policy=JUNCTION_SCENARIOS[t.junction_scenario]
    zones=[]
    if t.junction_scenario=='v42': return zones
    for i,rid in enumerate(route):
        q=R[rid]
        if q.kind in ('route','link'):
            cap=ROUTE_APPROACH_CAPS.get(rid,policy['ordinary_cap'])
            # A common SB turnout is not necessarily a diverging path; preserve main-line cap.
            if rid.startswith('J_SB:'):
                near=route[i+1] if rid.endswith('ENTRY') else route[i-1]
                cap=40 if not R[near].main_line else None
            # Ordinary YS/WS/CR route speed is only an assumed scenario.
            for step in (-1,1):
                for bid,x0,x1 in _adjacent_blocks(route,i,step,policy['zone_m']):
                    zones.append(dict(resource=rid,block=bid,start_m=x0,end_m=x1,cap_kmh=cap,kind='junction'))
        elif q.kind=='track' and q.platform and q.station not in s.stops:
            # Retain the inherited pass-speed assumption, now over a finite zone.
            # A platform's true extent and applicable rule are unknown.
            cap=60 if q.main_line else 40
            for step in (-1,1):
                # Traverse adjacent route/link markers, but not a second station track.
                for bid,x0,x1 in _adjacent_blocks(route,i,step,policy['platform_m']):
                    zones.append(dict(resource=rid,block=bid,start_m=x0,end_m=x1,cap_kmh=cap,kind='platform'))
    return zones

def motion_profile(route,svc_key,train=None):
    t=train or Train('_',svc_key,'DN'); s=effective(t)
    caps=route_speed_caps(route,svc_key,t); zones=approach_zones(route,svc_key,t)
    if any(r not in caps or not math.isfinite(v) or v<=0 for r,v in t.traffic_caps_kmh.items()): raise ValueError('Invalid traffic speed cap')
    for r in t.signal_stop_after:
        if r not in caps or route.index(r)+1>=len(route) or R[route[route.index(r)+1]].kind!='block': raise ValueError('Signal stop must be explicitly designated between consecutive blocks')
    idx=[i for i,rid in enumerate(route) if R[rid].kind=='block']; pieces=[]; bounds=[]
    for k,i in enumerate(idx):
        rid=route[i]; L=R[rid].length_km*1000
        zs=[z for z in zones if z['block']==rid and z['cap_kmh'] is not None]
        edges=sorted({0.,L,*[z[a] for z in zs for a in ('start_m','end_m')]})
        for j,(lo,hi) in enumerate(zip(edges,edges[1:])):
            cap=min([caps[rid],t.traffic_caps_kmh.get(rid,math.inf)]+[z['cap_kmh'] for z in zs if z['start_m']<(lo+hi)/2<z['end_m']])
            if j==0:
                prev=idx[k-1]+1 if k else 0
                tracks=[R[x] for x in route[prev:i] if R[x].kind=='track']
                bound=0 if any(q.station in s.stops for q in tracks) else (40 if any(not q.main_line for q in tracks) else 60) if tracks else math.inf
            else: bound=math.inf
            if j==0 and k and route[idx[k-1]] in t.signal_stop_after: bound=0
            bounds.append(bound);pieces.append(dict(block=rid,start_m=lo,end_m=hi,cap_kmh=cap))
    if not pieces: return []
    tracks=[R[x] for x in route[idx[-1]+1:] if R[x].kind=='track']
    bounds.append(0 if any(q.station in s.stops for q in tracks) else (40 if any(not q.main_line for q in tracks) else 60) if tracks else math.inf)
    L=[p['end_m']-p['start_m'] for p in pieces]; c=[p['cap_kmh'] for p in pieces]
    v=[min([bound]+[c[j] for j in (k-1,k) if 0<=j<len(c)])/3.6 for k,bound in enumerate(bounds)]
    a,b=s.accel_kmh_s/3.6,s.brake_kmh_s/3.6
    for k,l in enumerate(L): v[k+1]=min(v[k+1],math.sqrt(v[k]**2+2*a*l))
    for k in range(len(L)-1,-1,-1): v[k]=min(v[k],math.sqrt(v[k+1]**2+2*b*L[k]))
    for k,p in enumerate(pieces):
        p.update(entry_kmh=v[k]*3.6,exit_kmh=v[k+1]*3.6,time_s=block_profile([L[k]],v[k]*3.6,v[k+1]*3.6,c[k],s.accel_kmh_s,s.brake_kmh_s)[0])
    return pieces

def min_times(route,svc_key,train=None):
    t=train or Train('_',svc_key,'DN'); policy=JUNCTION_SCENARIOS[t.junction_scenario]
    if t.junction_scenario=='v42' or t.speed_scenario=='legacy':
        if t.traffic_caps_kmh or t.signal_stop_after: raise ValueError('Traffic speed controls require continuous profile')
        return _v42_min_times(route,svc_key,t)
    out=_legacy_min_times(route,svc_key,t); pieces=motion_profile(route,svc_key,t)
    zones=approach_zones(route,svc_key,t); covered={z['resource'] for z in zones if z['kind']=='junction'}
    by_block=defaultdict(float)
    for p in pieces: by_block[p['block']]+=p['time_s']
    for i,rid in enumerate(route):
        if rid in by_block: out[i]=by_block[rid]
        # The physical movement is already included in adjacent block time.
        # Keep zero-duration route markers; their occupancy is extended below.
        elif rid in covered and not policy['retain_route_s']: out[i]=0.0
    return out

# Planned running-time allowance, independent of traffic waits and passenger dwell.
# Jeon & Lee (2023), DOI 10.7782/JKSR.2023.26.4.219.
# Formula applied as additive terms to BLOCK running time only; not verified on this corridor.
ALLOWANCE_SCENARIOS = {
    'none': {'seconds_per_km':0.0, 'recovery_fraction':0.0},
    'percent5': {'seconds_per_km':0.0, 'recovery_fraction':0.05},
    'percent10': {'seconds_per_km':0.0, 'recovery_fraction':0.10},
    'distance4': {'seconds_per_km':3.5, 'recovery_fraction':0.04},
}
ALLOWANCE_SOURCE = 'Jeon and Lee (2023), Journal of the Korean Society for Railway 26(4), 219-232, doi:10.7782/JKSR.2023.26.4.219; reference scenario, not measured local allowance.'

def running_allowance_times(route, svc_key, train=None, scenario=None):
    """Per-resource planning margin; does not modify speed profile or physical minimum."""
    t=train or Train('_',svc_key,'DN')
    policy=ALLOWANCE_SCENARIOS.get(t.allowance_scenario if scenario is None else scenario)
    if policy is None: raise ValueError('Unknown allowance scenario')
    ts=min_times(route,svc_key,replace(t,traffic_caps_kmh={},signal_stop_after=()))
    return [R[r].length_km*policy['seconds_per_km']+dt*policy['recovery_fraction']
            if R[r].kind=='block' else 0.0 for r,dt in zip(route,ts)]

def nominal_times(route, svc_key, train=None, scenario=None):
    """Planned event durations: physical/reference base plus distributed running margin."""
    t=train or Train('_',svc_key,'DN')
    return [a+b for a,b in zip(min_times(route,svc_key,t), running_allowance_times(route,svc_key,t,scenario))]

ASSUMPTIONS['running_allowance']='Optional planning time distributed over block intervals: 3.5 s/km + 4% of block running time, or 5% / 10%. No station or junction time multiplied. Physical min_times unchanged. plan_events and occupancies use selected planning margin. Not an explicit slower-speed trajectory; congestion waits remain separate.'

ASSUMPTIONS['speed']='v4.2: reference historical 90 cap + provisional route-dependent adjacent block caps. 60 km/h station boundary remains inherited hypothesis (2020 rule only ATC); no measured current limits. Sensitivity scenarios are not estimates.'
ASSUMPTIONS['speed_evidence']='Official geometry and maxspeed unavailable. Blank block_speed_inputs.csv rows are unknown. 2020 rule curve/turnout table is reference only; 2021 Hancheon bridge approx 100 km/h observation not a verified cap. Route zone lengths unmeasured.'

def plan_events(p: Plan):
    s=effective(p.train)
    if p.route not in candidate_routes(p.train.service,p.train.direction,p.train): raise ValueError(f'{p.train.id}: invalid route')
    if not math.isfinite(p.entry_s) or p.entry_s<p.train.earliest_entry_s: raise ValueError(f'{p.train.id}: entry before release')
    if not set(p.waits_s)<=set(p.route): raise ValueError('Unknown waiting resource')
    durations=nominal_times(p.route,p.train.service,p.train); out=[]; time=p.entry_s
    for rid,d in zip(p.route,durations):
        w=p.waits_s.get(rid,0); r=R[rid]
        if not math.isfinite(w) or w<0: raise ValueError('Invalid wait')
        if w and not (r.kind=='track' and (r.station in s.stops and r.platform or rid.startswith('WS-TB')) or r.kind=='block' and rid in p.train.signal_stop_after): raise ValueError('Wait only at a stopping track or explicitly designated signal boundary')
        if not r.main_line and s.length_m>400: raise ValueError('Assumed loop length exceeded')
        out.append((rid,time,time+d+w)); time+=d+w
    return out


def occupancies(p: Plan,owner=None):
    """Hold resource continuously including tail, using conservative downstream block lookahead."""
    ev=plan_events(p); s=effective(p.train); out=[]
    for i,(rid,start,end) in enumerate(ev):
        remaining=s.length_m; release=ev[-1][2]+20
        for j,(nxt,begin,finish) in enumerate(ev[i+1:],i+1):
            nr=R[nxt]
            if nr.kind=='block': remaining-=nr.length_km*1000
            if remaining<=1e-7: release=finish; break
            # A train stopped in an assumed sufficiently long station track clears
            # its approach before the end of dwell; otherwise overtaking is impossible.
            if nr.kind=='track' and s.length_m<=400 and (nr.station in s.stops or j==len(ev)-1):
                release=begin+20; break
        out.append(Occupancy(rid,start,max(end,release),owner or p.train.id,s.key,p.train.id))
    if p.train.junction_scenario!='v42' and p.train.speed_scenario!='legacy':
        zones=approach_zones(p.route,p.train.service,p.train)
        by_id={x.resource:x for x in out}
        for i,x in enumerate(out):
            blocks=[by_id[z['block']] for z in zones if z['kind']=='junction' and z['resource']==x.resource]
            if blocks:
                # Conservative full-block reservation, including the existing tail-clear proxy.
                out[i]=replace(x,start=min([x.start]+[b.start for b in blocks]),end=max([x.end]+[b.end for b in blocks]))
    return out


def following_gap(leader: Occupancy,follower: Occupancy):
    if leader.resource==follower.resource and R[leader.resource].kind=='block':
        if follower.service is None: return 5
        s=SERVICES[follower.service]
        cap=90 if set(R[leader.resource].parent_section.split('>'))=={'WS','CR'} and s.key!='FRT' else s.vmax_kmh
        return 5+cap/(2*s.brake_kmh_s)  # research proxy, not verified signaling requirement
    return 3


# Operational headway: research assumptions, seconds; ordered leader -> follower.
HEADWAY_CLASSES = ('GJ', 'GJX', 'ITX', 'KTX', 'BD', 'FRT')
HEADWAY_MATRIX = dict(zip(HEADWAY_CLASSES, (
    dict(zip(HEADWAY_CLASSES, row)) for row in (
        (180, 210, 240, 240, 180, 180),
        (150, 180, 210, 240, 150, 180),
        (120, 150, 180, 210, 120, 150),
        (120, 120, 150, 180, 120, 150),
        (180, 210, 240, 240, 180, 180),
        (240, 240, 240, 240, 240, 180),
    )
)))

@dataclass(frozen=True)
class HeadwayPolicy:
    mode: Literal['fixed', 'matrix'] = 'fixed'
    fixed_s: float = 180

    def __post_init__(self):
        if self.mode not in ('fixed', 'matrix'):
            raise ValueError('Headway mode must be fixed or matrix')
        if not math.isfinite(self.fixed_s) or not 120 <= self.fixed_s <= 240:
            raise ValueError('Fixed operational headway must be 120–240 s')

DEFAULT_HEADWAY = HeadwayPolicy()


def operational_headway(leader: Occupancy, follower: Occupancy, policy=DEFAULT_HEADWAY):
    """Front-entry separation, on the same directional block only."""
    if leader.resource != follower.resource or R[leader.resource].kind != 'block':
        return 0
    if policy.mode == 'fixed':
        return policy.fixed_s
    a = SERVICES[leader.service].line if leader.service is not None else None
    b = SERVICES[follower.service].line if follower.service is not None else None
    # Unknown external train type: conservative matrix fallback; BD_TURN has no mainline blocks.
    return HEADWAY_MATRIX.get(a, {}).get(b, 240)


def validate_schedule(plans,turns=(),external=(),require_turns=False,headway_policy=DEFAULT_HEADWAY):
    """Check continuous occupancy, route validity, headway, and optional physical vehicle links.
    Returns diagnostic strings; empty list = feasible only in this scenario.
    External reservations must refer to a modeled resource and use unique owner IDs.
    """
    errors=[]; byid={}; events={}; owner={}; hold=[]
    for p in plans:
        if p.train.id in byid: errors.append(f'Duplicate train {p.train.id}'); continue
        byid[p.train.id]=p
        try: events[p.train.id]=plan_events(p)
        except (ValueError,KeyError) as ex: errors.append(str(ex))
    paired=set()
    for tr in turns:
        a,b=tr.arrival_id,tr.departure_id
        if a==b or a not in events or b not in events or a in paired or b in paired:
            errors.append(f'Invalid or duplicate turnaround {a}->{b}'); continue
        pa,pb=byid[a],byid[b]; sa,sb=effective(pa.train),effective(pb.train)
        ea,eb=events[a],events[b]; track=ea[-1][0]
        needed=max(sa.turn_s,sb.turn_s,tr.min_s or 0)
        if (pa.train.direction==pb.train.direction or sa.line!=sb.line or sa.length_m!=sb.length_m or not sa.turn_s or not sb.turn_s or track!=eb[0][0] or not R[track].can_terminate or eb[0][1]<ea[-1][2]+needed):
            errors.append(f'Turnaround incompatible or too short {a}->{b}'); continue
        paired.update((a,b)); owner[a]=owner[b]=f'@turn:{a}:{b}'
        hold.append(Occupancy(track,ea[-1][2],eb[0][1],owner[a],sa.key))
    if require_turns:
        for tid,p in byid.items():
            s=effective(p.train)
            if s.turn_s and tid not in paired: errors.append(f'Missing vehicle pairing: {tid}')
    occ=hold[:]
    for tid in events: occ.extend(occupancies(byid[tid],owner.get(tid)))
    for x in external:
        if x.resource not in R or (x.service is not None and x.service not in SERVICES) or not math.isfinite(x.start) or not math.isfinite(x.end) or x.end<=x.start or x.owner in byid or x.owner in owner.values(): errors.append(f'Invalid external occupancy: {x}'); continue
        occ.append(x)
    groups=defaultdict(list)
    for x in occ: groups[x.resource].append(x)
    def check(a,b):
        if a.owner==b.owner: return
        if (a.start,a.end)>(b.start,b.end): a,b=b,a
        gap=following_gap(a,b)
        h=operational_headway(a,b,headway_policy)
        if h and b.start<a.start+h-1e-8:
            errors.append(f'Headway {a.owner}/{b.owner}: {a.resource} ({b.start-a.start:.2f} < {h:.2f} s)')
        if b.start<a.end+gap-1e-8: errors.append(f'Conflict {a.owner}/{b.owner}: {a.resource} vs {b.resource} ({b.start:.2f} < {a.end+gap:.2f})')
    for xs in groups.values():
        for a,b in combinations(xs,2): check(a,b)
    for a,b in CONFLICTS:
        for x in groups[a]:
            for y in groups[b]: check(x,y)
    return errors


def route_conflicts(route):
    return sorted((rid,next(iter(c-{rid}))) for rid in route for c in CONFLICTS if rid in c)


ASSUMPTIONS['junction']='v4.3: assumed 200m route zone, 60 km/h ordinary junction, 100m pass zone per side; inherited route-specific caps maintained. Route marker has zero additive travel time when adjacent modeled block covers motion; reserve full affected blocks including tail. Retained and restrictive alternatives; no-block turnback unchanged. All lengths and new caps are hypotheses. Track dwell and 5s proxy unchanged.'

ASSUMPTIONS['dwell']='v4.5: nominal GJ/GJX/BD 30s, ITX 60s, KTX 120s; optional peak45/peak60 metro transfer sensitivity; train/station override supersedes nominal. All except sampled timetable values remain assumptions. 5s track proxy and waits/turnaround separate.'

ASSUMPTIONS['traffic_simulation']='v4.6: traffic_simulator.py offline fixed local precedence replay, station holds, optional speed restrictions and explicitly designated experimental signal stops; not operational signaling. Prescribed two-train overtake. No route or train order optimization. Unknown interlocking timings, signal positions and train histories remain unverified.'

def export_json(path='yongsan_cheongnyangni_network_v4_6.json'):
    data={'version':'4.6-research','source':SOURCE,'assumptions':ASSUMPTIONS,
          'headway_policy':{'default':asdict(DEFAULT_HEADWAY),'fixed_range_s':[120,240],'classes':HEADWAY_CLASSES,'matrix_s':HEADWAY_MATRIX,'unknown_service_matrix_s':240,'scope':'same directional block, front entry to front entry','combine':'max(leader.start + operational_headway, leader.end + physical_gap)'},
          'speed_policy':{'default':'reference','scenarios':SPEED_SCENARIOS,'curve_reference_table':CURVE_TABLE,'single_turnout_reference':TURNOUT_SINGLE,'double_turnout_reference':TURNOUT_DOUBLE,'route_approach_caps_kmh':ROUTE_APPROACH_CAPS,'inputs':SPEED_INPUTS,'scope':'research scenarios, not official limits; physical gap proxy unchanged'},
          'junction_policy':{'default':'reference','scenarios':JUNCTION_SCENARIOS,'reservation':'conservative full adjacent blocks + tail; zero marker is not zero occupancy'},
          'dwell_policy':{'default':'nominal','scenarios':DWELL_SCENARIOS,'transfer_stations':TRANSFER_STATIONS,'evidence':DWELL_EVIDENCE,'nominal_s':{k:{st:scheduled_dwell_s(Train('_',k,'DN'),st) for st in ORDER} for k in SERVICES},'peak45_s':{k:{st:scheduled_dwell_s(Train('_',k,'DN',dwell_scenario='peak45'),st) for st in ORDER} for k in SERVICES},'peak60_s':{k:{st:scheduled_dwell_s(Train('_',k,'DN',dwell_scenario='peak60'),st) for st in ORDER} for k in SERVICES}},
          'allowance_policy':{'default':'none','recommended_planning_reference':'distance4','scenarios':ALLOWANCE_SCENARIOS,'source':ALLOWANCE_SOURCE,'scope':'block running time only; planning margin separate from physical motion, dwell and congestion waits'},
          'stations':{k:{'name':v[0],'km':v[1]} for k,v in STATIONS.items()},
          'resources':[asdict(r) for r in R.values()], 'next':NEXT,
          'conflicts':sorted(sorted(c) for c in CONFLICTS),
          'conflict_details':[{'resources':list(k),'reason':v} for k,v in sorted(CONFLICT_INFO.items())],
          'sections':SECTION_LAYOUT,'services':{k:asdict(s) for k,s in SERVICES.items()},'routes':{k:{d:[{'resources':r,'front_times_s':min_times(r,k,Train('_',k,d)),'passenger_dwell_s':[scheduled_dwell_s(Train('_',k,d),R[x].station) if R[x].kind=='track' and R[x].platform else 0 for x in r],'block_speed_caps_kmh':route_speed_caps(r,k,Train('_',k,d)),'total_s':sum(min_times(r,k,Train('_',k,d))), 'allowance_s_by_scenario':{a:running_allowance_times(r,k,Train('_',k,d),a) for a in ALLOWANCE_SCENARIOS}, 'nominal_total_s_by_scenario':{a:sum(nominal_times(r,k,Train('_',k,d),a)) for a in ALLOWANCE_SCENARIOS}, 'motion_profile':motion_profile(r,k,Train('_',k,d)), 'approach_zones':approach_zones(r,k,Train('_',k,d)), 'junction_occupancies': [asdict(x) for x in occupancies(Plan(Train('_',k,d),r,0)) if R[x.resource].kind in ('route','link')]} for r in candidate_routes(k,d)] for d in ('DN','UP')} for k in SERVICES}}
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); return data

if __name__=='__main__':
    d=export_json(Path(__file__).with_name('yongsan_cheongnyangni_network_v4_6.json'))
    print(f'{len(R)} resources; {len(CONFLICTS)} conflict pairs; {sum(r.kind=="block" for r in R.values())} blocks')
    for k,ds in d['routes'].items():
        print(k,[(direction,len(rs),round(min(r['total_s'] for r in rs),2)) for direction,rs in ds.items()])
