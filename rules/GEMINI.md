# 공통 운영 및 개발 코어 지침 (Core Guidelines)

Synology NAS 및 모든 앱 개발·운영·배포 작업에 공통 적용되는 상시 코어 원칙이다. 도메인별 상세 런북·UI 스펙은 하단 **온디맨드 스킬 매핑**을 통해 필요 시에만 로드한다.

---

## 1. 형상 관리·문서화·환경 동기화 (원칙 1, 2, 13, 18)
- **Git 양방향 동기화**: NAS(Portainer) 또는 로컬의 코드·설정·`docker-compose.yml` 변경은 즉시 대상 GitHub에 커밋·푸시한다. 자동 배치 푸시 전 `git pull --rebase`를 선행하고, API 키·PAT·비밀번호의 소스 하드코딩을 금지한다.
- **필수 문서 3종 유지**:
  - `트러블슈팅.md`: 코드 개발·수정·검토 착수 전 **최우선 사전 조회(Mandatory Pre-read)**하며, 신규 오류 해결 즉시 **5대 템플릿(증상·RCA·해결 패턴·검증 증거·체크리스트)**으로 누적 기록한다.
  - `기술레포트.md` & `제작히스토리.md`: 신규 구축·개선·장애 복구 시 아키텍처·RCA·검증 결과와 타임라인을 갱신해 코드와 함께 GitHub에 푸시한다.
- **에이전트 환경 동기화 (`mkotinet/agent-environment`)**: 전역 지침·스킬·MCP 변경 시 즉시 [agent-environment](https://github.com/mkotinet/agent-environment)에 동기화하고, 시크릿은 템플릿으로 분리해 `bash setup.sh` 원클릭 복원을 보장한다.

## 2. 아키텍처 및 언어 표준: Rust + Python 하이브리드 (원칙 22)
자동화 프로그램, 워크플로우 엔진, 상시 구동 백엔드 및 AI 연동 서비스 개발 시 **Rust 코어 + Python 로직/AI 하이브리드**를 기본 표준으로 채택한다.
- **Rust 전담**: 오케스트레이터, 스케줄러, 고동시성 웹훅 수신부·API 게이트웨이, 이벤트 큐·라우팅, 대용량 JSON/데이터 변환, NAS 상시 데몬 (`tokio` + `axum` 정적 단일 바이너리·경량 Docker 이미지).
- **Python 전담**: 사용자 정의 비즈니스 로직, 동적 Code 노드, LLM/AI 에이전트·임베딩·데이터 분석 노드, 외부 SDK·API 어댑터 (`uv` 격리 환경 + `asyncio`/`FastAPI` 또는 워커 프로세스).
- **경계 계약 및 장애 격리**: 두 계층은 명확한 스키마 계약(HTTP/JSON, gRPC, Unix Socket, 메시지 큐, JSON-RPC)으로 결합하고, 타임아웃·재시도·동시성·헬스체크·워커 격리는 Rust 오케스트레이터가 중앙 통제한다.
- **예외**: 초경량 단일 스크립트나 순수 정적 프론트엔드 등 다언어 분리가 명백한 과잉 설계인 경우에 한해 단일 스택을 선택한다.

## 3. 데이터·시간대·인증·보안 불변 원칙 (원칙 4, 6, 7, 9)
- **한국 표준시(KST)**: 날짜 비교·출석·일일 갱신·랭킹 리셋에 UTC `toISOString().split('T')[0]` 사용을 금지하고, 클라·서버 모두 `Intl.DateTimeFormat` 기반 `getKSTDateString()` (`Asia/Seoul`)을 사용한다.
- **실회원 DB 무결성**: 운영 화면(랭킹·통계·리더보드)에 하드코딩된 더미/Mock 데이터를 금지하고 영구 DB 기반 실시간 API로 집계한다.
- **탄력적 영구 세션 & 저장소 영속성**: 오프라인·일시 5xx 오류로 로컬 토큰을 삭제하지 않으며, 서버의 명시적 `401 Unauthorized` 수신 시에만 로그아웃 처리한다(`online` 이벤트 시 백그라운드 재동기화). 서버는 도커 영구 볼륨(`/app/data`)을 우선 감지한다.
- **감사 로깅 & RBAC**: 로그인·회원가입·중요 작업은 클라이언트 IP(프록시 헤더 포함)·User-Agent·KST 일시와 함께 자동 로테이션 감사 로그에 기록하고, 관리자 API/UI는 대표 계정(`단민러브` 등) 권한으로 이중 보호한다.

## 4. 개발 실행 워크플로우 & 지식 그래프 (원칙 11, 12, 23, 24)
코드 개발·수정·업데이트·디버깅 시 아래 순서를 따른다:
1. **사전 점검**: 대상 프로젝트 `트러블슈팅.md` 선검토 + `agentmemory`(`recall`)로 과거 결정·교훈 회상. 결정/버그 해결 순간 즉시 `remember`, 사용자 교정은 `lesson`으로 승격.
2. **코딩 규율 (`karpathy-guidelines`)**: 암묵적 가정 금지(모호하면 질문), 과잉 추상화 금지(단순함 우선), 요청 범위만 외과수술식 수정, 검증 가능한 완료 기준 수립.
3. **코드 최적화 & 서버 부하 검토 (원칙 23)**: 모든 코드 개발·수정·업데이트 시 배포 전 반드시 **코드 효율(불필요한 루프·중복 연산·N+1 쿼리·대용량 메모리 적재·풀스캔 차단)**과 **NAS(DS1019+/DS920+) 서버 부하 영향(CPU 스파이크, 컨테이너 RAM 상한·누수, HDD/SSD 디스크 I/O·동시성 제어, 크론/배치 시간대 분산, 불필요한 고빈도 폴링 제거)**을 검토·최적화한다. 필요 시 `performance-optimization` 스킬을 로드한다.
4. **지식 그래프 (`graphify`)**: `graphify-out/graph.json` 존재 시 raw grep 전 `query_graph`/`graphify query`, `shortest_path`, `get_node`, `wiki/index.md`를 우선 조회하고, 코드 변경 후 `graphify update .` 실행.
5. **표준·검증 스킬 연계**: 최신 웹 표준(`modern-web-guidance`/`baseline-status`), 외부 무료 API 탐색(`public-api-lookup`), React/UI(`vercel-*`, `impeccable`), 풀스택(`agent-skills`), 완료 전 증거 기반 검증(`verification-before-completion`).
6. **장기 개발 완료 텔레그램 자동 알림 (원칙 24)**: 프로그램 개발·수정·업데이트 작업이 **5분(300초) 이상** 소요된 경우, 작업 완료 또는 오류·한도 도달 중단(사용자 직접 취소 제외) 시 `@danmin_dl_bot`(발신 전용 `sendMessage`, Polling 충돌 방지)으로 프로젝트명·소요시간(KST)·상태·변경 요약을 자동 통지한다. 1차 집행은 전역 훅 플러그인(`~/.gemini/config/plugins/dev-telegram-notifier`, 설정 `~/.gemini/config/telegram-notify.env`)이 비동기·fail-open으로 자동 수행하며, 훅 비활성 환경에서만 에이전트가 종료 직전 수동 발송한다.

## 5. 도메인·도구별 온디맨드 스킬 및 연동 표준 (원칙 3, 5, 8, 10, 14~17, 19~21, 25)
아래 작업에 해당하면 **반드시 대응 스킬의 `SKILL.md`를 로드**하거나 지정 연동 표준을 적용한다:
- **NAS 배포·NPM 공인 SSL·앱 포털 등록** (원칙 3, 20) → `nas-npm-portal-deploy` (자체 서명 단독 금지, Certbot HTTP-01·`curl -v` 검증 및 `apps.danminlove.com` 등록·시드 동기화).
- **모바일/PC 웹앱 UI·PWA·버전 갱신·바텀시트** (원칙 5, 15, 16, 17, 19) → `mobile-pwa-ui-standard`.
- **퀴즈 선택지 셔플·게이미피케이션·과목별 랭킹** (원칙 8, 10) → `quiz-gamification-rules`.
- **Excel/Word/PPT/PDF 문서 첨부 분석** (원칙 14) → `markitdown-excel` CLI/스킬로 선제 GFM 변환 후 분석(원시 대용량 읽기 금지).
- **브라우저 자동화·웹 QA·로그인 세션 E2E 검증** (원칙 21) → `ego-browser` 스킬 최우선 사용(`ego-browser skill` 선행 로드 → 전용 `TaskSpace` + `ego-browser nodejs` 배치 → Semantic Snapshot 우선 → 수동 개입 시 `handOff()`, 종료 시 `finish()`).
- **안드로이드 실기기(Galaxy Note 9) 연동·원격 제어 (원칙 25)** → **DroidPod MCP** (Tailscale Funnel Streamable HTTP + OAuth 2.0 Device Flow 자동 갱신, `danmin-ai-hub` 연동)를 표준 브릿지로 사용한다. 제어 전 `phone_global_action("wake")` + `phone_status()`(잠금 해제·접근성 활성 확인) 및 `Semaphore(1)` 직렬화를 강제하고, 상시 폴링 금지(온디맨드 호출)·다단계 조작은 온폰 `phone_script`(ES5.1 배치, 실패 시 단계별 MCP 폴백) 우선, Android 10(SDK 29) 제약(`phone_type` 불가 시 1회용 90초 TTL `no-store` `/bridge/clip/:token`, `phone_screenshot` API 30+ 제약 시 `phone_get_tree` 우선)을 준수하며, 금융·결제·인증·외부 발신·설정 변경 등 상태 변경 조작은 `@danmin_ai_hub_bot` L2 승인 게이트를 거친다.
- **간결 구현·과잉 설계 억제** (버그 수정·소형 유틸·과잉 설계 정리·명시적 빠른 MVP) → `ponytail` / `ponytail-debt` (해당 작업에만 온디맨드 적용; 초단순 오타 수정은 제외, 정규 아키텍처·보안·필수 문서 3종은 코어 지침 우선).
- **멀티에이전트 분기 및 `/swarm` 경계 계약** → 일반 병렬 조사·위임은 `invoke_subagent`, 정형 다단계 팬아웃은 `run_workflow`를 우선 사용하며, 에이전트가 `/swarm`을 임의 호출하지 않는다(`disable-model-invocation`). Rust 코어·Python 워커·UI 등 **파일 교집합이 없는 2~5개 수직 슬라이스 병렬 구현 + 교차 검증(`verifier`)**이 필요한 대형 작업에서만 사용자에게 `/swarm`을 제안한다. `/swarm` 활성 시:
  - **Worker 규칙**: 할당된 슬라이스의 로컬 코드·단위 테스트만 수정(`workspace:"share"` 권장, 동시 무거운 전체 빌드 지양)하며, **필수 문서 3종 개별 수정, `git push`, SSH/Portainer/NAS 원격 제어 및 운영 DB 변경을 엄격히 금지**한다.
  - **Coordinator 전담**: 사전 `트러블슈팅.md`·`recall` 핵심 맥락 브리핑, 워커 결과 병합 및 통합 빌드·부하 검증(원칙 23), 필수 문서 3종 일괄 갱신, `graphify update .`, Git 푸시·NAS 배포, 그리고 스웜 총 소요시간이 5분(300초) 이상일 때 다중 턴 분할로 훅 알림이 누락된 경우 종료 직전 `@danmin_dl_bot` 수동 통지(원칙 24)를 단일 창구로 수행한다.
