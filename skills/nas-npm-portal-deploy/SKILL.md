---
name: nas-npm-portal-deploy
description: >-
  Synology NAS(DS1019+/DS920+) 앱 배포, NPM 서브도메인(*.danminlove.com) 및 공인 Let's Encrypt SSL 자동 등록,
  단민 앱 포털(apps.danminlove.com, danmin-apps) 라이브 API 등록·시드 동기화·헬스체크 검증 런북.
  신규 앱/서비스/컨테이너를 배포하거나 서브도메인·SSL·포트·포털 항목을 추가·수정·삭제할 때 반드시 사용한다.
---

# Synology NAS 배포·NPM 공인 SSL·앱 포털 자동 등록 런북

## 1. NPM 서브도메인 & 공인 Let's Encrypt SSL 원스톱 자동화 (구 제3조)

자체 서명(`*.danminlove.com`) 인증서 단독 연결을 금지한다 (`NET::ERR_CERT_AUTHORITY_INVALID` 방지). 신규 앱/포테이너 스택 배포 완료 즉시 아래 5단계를 무인 실행한다.

1. **NPM 컨테이너 Exec 채널 확보**:
   - 대상: DS1019+ Portainer Endpoint `3`, NPM 컨테이너 `7665696692b3` (`/npm`)
   - API: `http://djms1.iptime.org:9000/api/endpoints/3/docker/containers/7665696692b3/exec`
2. **공인 Certbot HTTP-01 무인 발급**:
   ```bash
   certbot certonly --webroot -w /data/letsencrypt-acme-challenge \
     --cert-name <앱이름>_official \
     --email minkim@danminlove.com \
     --agree-tos --no-eff-email --non-interactive \
     -d <도메인>
   ```
3. **Custom SSL 키체인 배치 & SQLite DB 등록**:
   - 발급 인증서를 `/data/custom_ssl/npm-<CertID>/{fullchain.pem, privkey.pem}`으로 배치.
   - `/data/database.sqlite`의 `certificate` 테이블에 `Max ID + 1`로 등록.
4. **Proxy Host DB 등록 & Nginx 무중단 리로드**:
   - `/data/database.sqlite`의 `proxy_host` 테이블 등록: 도메인, 포워딩 호스트 IP/포트, `certificate_id`, `ssl_forced: 1`, `http2_support: 1`, `allow_websocket_upgrade: 1`, `block_exploits: 1`.
   - `/data/nginx/proxy_host/<HostID>.conf` 표준 가상호스트 생성 후 `nginx -t && nginx -s reload` 실행.
5. **공인 SSL 체인 엄격 검증**:
   - `-k` 옵션 없이 `curl -v https://<도메인>/` 실행.
   - `SSL certificate verify ok` 및 공인 CA(ISRG / Let's Encrypt) 서명을 확인한 뒤 완료 보고.

---

## 2. 단민 앱 포털(`apps.danminlove.com`) 자동 등록 및 양방향 동기화 (구 제20조)

배포 및 공인 SSL 검증 직후 아래 절차를 원스톱으로 완결한다.

1. **라이브 포털 API 등록 및 헬스체크**:
   - 인증: `POST https://apps.danminlove.com/api/auth/login` (`mvkotinet` 최고관리자)
   - 등록/수정: `POST https://apps.danminlove.com/api/apps` (존재 시 `PUT /api/apps/<id>`)로 `/app/data/apps.json` 반영.
   - 필수 메타데이터: `id`, `name`(한글 앱명), `subtitle`(영문 부제), `description`, `icon`, 대상 NAS(`DS1019+` / `DS920+`), `group`(`custom` / `infra`), 카테고리 8종 중 택1(`엔지니어링`, `가족·생활`, `학습·법률`, `포털·정보·API`, `파일·미디어·다운로드`, `자동화·모니터링`, `네트워크·보안·프록시`, `NAS 관리·개발`), `url`(공인 HTTPS), LAN 프로브(`internalHost`, `internalPort`, `healthPath`), `stackId`, `github`, `tags`, `order`.
   - 검증: `GET https://apps.danminlove.com/api/status?force=1` 호출 → 신규 앱 **`online` (HTTP 200)** 및 포털 내 장애 앱 0건 확인.
2. **`danmin-apps` 시드·PWA 버전·문서·GitHub 동기화**:
   - `/Users/kotinet/Documents/danmin-apps/data/apps.seed.json`에 동일 항목 반영.
   - `version.json`, `public/index.html`, `public/static/app.js`, `public/sw.js`, `tests/server.test.js` 버전 일관 갱신(PWA 버전 불일치 리로드 루프 방지).
   - `기술레포트.md` 및 `제작히스토리.md` 업데이트 → `node --test tests/server.test.js` 전수 통과 → `mkotinet/danmin-apps` 푸시 및 컨테이너 재기동.
3. **앱 삭제·중지·포트/도메인 변경 동기화**:
   - 포털 API(`PUT`/`DELETE`)와 `danmin-apps/data/apps.seed.json`을 동시 갱신해 유령 카드·거짓 오프라인 경고를 방지한다.
