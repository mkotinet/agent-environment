---
name: mobile-pwa-ui-standard
description: >-
  모바일/PC 듀얼 반응형 웹앱 표준(PWA 설치·알림, 실시간 버전 감지 및 업데이트 모달, 모바일 BFCache 복귀,
  하단 잘림 없는 dvh/safe-area 모달·바텀시트, 상단바 접기·Zen 전체화면·와이드 그리드·단축키).
  웹 프론트엔드, 대시보드, 뷰어, 모바일 웹앱을 신규 구축하거나 UI/PWA/반응형 레이아웃을 수정할 때 반드시 사용한다.
---

# 모바일·PC 반응형 웹앱 & PWA 구현 표준

## 1. 모바일 백그라운드 복귀 및 BFCache 대응 (구 제5조)
- `visibilitychange`, `pageshow`, `focus` 이벤트 + 주기 타이머 기반 `checkDateTransition` 구현.
- 자정(KST) 경과 후 복귀 시 출석·일일 진행도·최신 콘텐츠를 페이지 새로고침 없이 자동 갱신.

## 2. PWA 표준 및 원스톱 설치·알림 (구 제15조)
1. **무캐시 Manifest (`manifest.json`) & 아이콘**:
   - `id: "/?pwa=1"`, `start_url: "/?pwa=1"`, `display: "standalone"`, `orientation: "portrait"`.
   - 응답 헤더 `Cache-Control: no-cache, no-store, must-revalidate` 필수.
   - 아이콘(192x192, 512x512, `apple-touch-icon` 180x180) 및 `<link rel="manifest">`, `mobile-web-app-capable`, `apple-mobile-web-app-capable`, `theme-color` 메타 등록.
2. **Network-First 서비스 워커 (`sw.js`)**:
   - Network-First with Cache Fallback, `skipWaiting()`, `clients.claim()`, 버전별 구 캐시 자동 정리, `Service-Worker-Allowed: /` 헤더 보장.
3. **원클릭 설치 캡처 & 브라우저별 분기 가이드 (`modalPwaGuide`)**:
   - 스크립트 최상단 `beforeinstallprompt` 선제 캡처 + 상단 설치 유도 배너/헤더 버튼(`deferredPrompt.prompt()`).
   - 브라우저별 안내: 크롬(즉시 WebAPK 설치), 삼성인터넷(`[더보기]→[현재 페이지 추가]→[앱(App)]` 선택 강조), 네이버 웨일(독립 앱 미지원 → 크롬/삼성인터넷 권장), iOS Safari(`[공유]→[홈 화면에 추가]`).
4. **시스템 웹 알림**: `Notification.requestPermission()` UI 제공, 서비스 워커 `showNotification` / `new Notification` 연동.

## 3. 실시간 버전 감지·자동 캐시 갱신·업데이트 보고 모달 (구 제16조)
1. **버전 메타데이터 (`version.json` & `/api/version`)**:
   - 스키마: `{ "version": "X.Y.Z", "build": "YYYYMMDD_HHMM", "name", "releaseNotes", "features": [{ "icon", "title", "desc" }] }`.
   - `Cache-Control: no-cache, no-store, must-revalidate` 서빙, HTML `<meta name="app-version">` 및 `app.js?v=X.Y.Z` 일치.
2. **버전 감지 (`checkAppVersionUpdate`)**: `DOMContentLoaded` 1~1.5초 후 및 백그라운드 복귀 시 `fetch('/api/version?_t=' + Date.now(), { cache: 'no-store' })`로 세맨틱 버전 비교(`isServerVersionNewer`).
3. **무한 루프 가드 & 강제 갱신 (`forcePageReload`)**:
   - `sessionStorage`의 `auto_reload_to_<serverVersion>` + 타임스탬프로 60초 내 재시도 차단.
   - 업데이트 토스트 표시 → `caches.keys()`/`caches.delete()` 소거 → `_v=X.Y.Z&_t=Date.now()` 붙여 `window.location.replace()`.
4. **업데이트 보고 모달 (`#modalWhatsNew`)**:
   - 로드 0.6초 후 `localStorage.dismissed_update_version !== currentVersion`이면 새 버전 뱃지·릴리스 노트·기능 카드 모달 자동 표시, 확인 시 버전 저장.

## 4. 모바일 모달·바텀시트 하단 잘림 방지 (구 제17조)
- **동적 뷰포트 & 안전영역**: `max-height: 90dvh;` (`90vh` 폴백), 하단 패딩 `calc(20px + env(safe-area-inset-bottom, 16px))`.
- **내부 독립 스크롤**: 모달/카드 본문 `overflow-y: auto; -webkit-overflow-scrolling: touch;`.
- **하단 액션 스티키 고정**: `.modal-actions`, `.selected-card-actions`에 `position: sticky; bottom: 0; background: inherit; z-index: 10;`.
- **선택 시 자동 스크롤**: 핀/항목 선택 후 `setTimeout(() => card.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 100)`.
- **팝업 내 지도 높이**: 고정 px 금지, `height: clamp(180px, 30dvh, 260px);` 적용.

## 5. 모바일/PC 듀얼 최적화 & 뷰포트 극대화 (구 제19조)
1. **접이식 상단바 & 1행 요약바**: `#btnToggleTopbar`(`Alt+H`)로 다행 툴바를 40px 내외 `#collapsedSummary`(검색/필터 뱃지 `#collapsedQueryBadge` + `#btnQuickExpand`)로 축소, 상태는 `localStorage.app_topbar_collapsed` 영속화.
2. **Zen 몰입형 전체화면 (`100vw × 100vh`)**: Fullscreen API + `body.zen-fullscreen`(`#btnFullscreen`/`#btnStageFullscreen`, `Alt+F`)으로 부가 UI 숨김, 우측 상단 플로팅 `#btnExitFullscreen` 및 `ESC` 복귀 제공.
3. **PC 와이드 최적화 & 단축키**: 좌측 사이드바(`[`), 우측 인스펙터(`]`) 독립 토글, 1200px+(4~5열)/1600px+(5~6열) CSS Grid 반응형, 전역 단축키(`Alt+H`, `Alt+F`, `[`, `]`, `ESC`).
4. **모바일 필터 자동 접힘 & 슬라이드업 바텀시트**: 상세 필터(`#topbarCollapsibleFilters`) 기본 접힘 + 검색 실행 시 자동 축소; PC 분할 패널은 모바일에서 `position: fixed; bottom: 0; max-height: 55dvh;` 슬라이드업 바텀시트로 전환.
5. **터치 타깃 & `100dvh`**: 인터랙션 요소 최소 `44px × 44px`, 전체 레이아웃 `100dvh` + `env(safe-area-inset-*)` 적용.
