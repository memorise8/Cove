# Cove

가족을 위한 따뜻한 셀프호스팅 NAS.
Ubuntu 서버 또는 Docker 위에서 동작하며 파일 관리, 동영상 스트리밍, 사진 갤러리,
선택적 Samba 공유와 Tailscale 안전 접속을 제공한다.

## 프로젝트 구조

```
nas/
├── backend/             # FastAPI 백엔드 서버 (Python)
│                          API 서버, 인증, 파일 처리, DB 관리
│
├── frontend/            # React 프런트엔드 (TypeScript + Vite)
│                          웹 UI, 빌드 후 dist/를 백엔드가 서빙
│
├── data/                # SQLite 데이터베이스 (nas.db)
│                          사용자 계정, 활동 로그 저장
│
├── thumbnails/          # 이미지 썸네일 캐시 (Pillow .webp)
│
├── nginx/               # nginx 역방향 프록시 설정 (직접 설치용)
│
├── install.sh           # 원클릭 설치 스크립트 (venv, npm, systemd)
│
├── Dockerfile           # 멀티스테이지 이미지 빌드 (frontend → backend)
├── docker-compose.yml   # cove + tailscale 사이드카 구성
├── .env.docker.example  # Docker 실행용 환경 변수 템플릿
└── tailscale/
    └── config/
        └── serve.json   # Tailscale Serve(HTTPS) 설정
```

## 실제 파일 저장 위치

```
/nas/
├── shared/              # 가족 공용 폴더 (모든 사용자 접근 가능)
└── users/{username}/    # 사용자별 개인 폴더 (본인만 접근)
```

## 권한 모델

- 인증된 사용자는 자신의 개인 폴더를 읽기/쓰기/공유할 수 있음
- `shared/` 읽기 권한은 기본적으로 전체 사용자에게 열려 있지만, shared grant가 하나라도 설정되면 사용자별 allowlist가 적용됨
- shared grant가 활성화되면 사용자는 자신에게 부여된 shared 하위 경로만 볼 수 있음
- `shared/` 폴더의 쓰기 작업(업로드, 삭제, 이동, 이름 변경, 폴더 생성)과 외부 공유 링크 생성은 관리자만 가능
- 관리자만 사용자 계정을 생성/수정/삭제할 수 있음

## 저장 용량 정책

- `storage_quota_mb`는 사용자 개인 폴더에만 적용됨
- `shared/` 폴더는 관리자 관리 영역으로 간주하며 사용자 개인 quota에 포함하지 않음
- quota를 초과하는 업로드는 서버에서 거부됨

## 미디어 인덱스

- 동영상 목록과 중복 파일 검사는 `file_index` 캐시를 사용해 전체 트리 재귀 스캔 비용을 줄임
- 앱을 통해 업로드, 삭제, 이동, 이름 변경한 파일은 인덱스가 즉시 갱신됨
- 운영자가 NAS 디렉터리를 직접 수정한 경우 관리자 화면의 `Rebuild Index`로 인덱스를 재구축해야 함

## 관리자 페이지

- 관리자 계정으로 로그인하면 `/admin`에서 사용자 생성, 비활성화, quota 변경, 비밀번호 재설정, shared grant 관리, 인덱스 재구축을 수행할 수 있음
- 같은 화면에서 사용자별 Samba 접근 가능 여부를 켜고 끌 수 있으며, Samba 전용 비밀번호도 별도로 재설정할 수 있음
- `shared/` 탭에서는 관리자만 파일/폴더를 숨기거나 다시 보이게 할 수 있음

## Samba 연동

- Samba를 켜면 해당 사용자 전용 계정이 생성되고, 홈 공유(`\\server\\<samba_username>`)가 `/nas/users/{username}`에 연결됨
- 웹앱 비밀번호와 Samba 비밀번호는 분리되어 있으며, 관리자 페이지에서 별도로 설정함
- 현재 Samba 연동은 개인 폴더 기준이며 `shared/` grant 정책을 Samba로 그대로 복제하지는 않음

## 숨김 파일

- 숨김 기능은 현재 `shared/` 저장소에만 적용됨
- 숨김 처리된 항목은 일반 사용자에게 목록, 다운로드, 사진, 동영상, 공유 링크에서 보이지 않음
- 관리자는 `Files > Shared`에서 숨김 항목을 계속 볼 수 있고 다시 `Unhide`할 수 있음

## DB 마이그레이션

- 현재 DB 스키마를 최신 코드에 맞추려면 `cd backend && ./venv/bin/python migrate.py` 실행
- 실행 시 기존 DB는 `nas.bak-YYYYMMDD-HHMMSS.db` 형식으로 백업한 뒤 마이그레이션을 적용함

## 실행 방법

두 가지 방식 중 하나를 선택. Samba 공유가 필요하면 **직접 설치(systemd)**, 격리된
환경에서 빠르게 띄우거나 Tailscale로 외부에서 접근하려면 **Docker**를 권장.

### A. Docker (Tailscale 포함, 권장)

```bash
# 1) 환경 변수 준비
cp .env.docker.example .env.docker
#    NAS_JWT_SECRET, NAS_ADMIN_PASSWORD, TS_AUTHKEY, NAS_HOST_STORAGE 채우기
#    JWT 시크릿 생성: openssl rand -hex 32
#    Tailscale auth key 발급: https://login.tailscale.com/admin/settings/keys
#      (Reusable=on, Ephemeral=off, Tags=tag:cove 권장)

# 2) 빌드 & 실행 (compose 변수 인터폴레이션 위해 --env-file 필요)
docker compose --env-file .env.docker up -d --build

# 3) 상태 확인
docker compose --env-file .env.docker logs -f cove
docker compose --env-file .env.docker logs -f tailscale

# (선택) 매번 플래그 치기 귀찮으면 셸 alias 추천:
#   alias dco='docker compose --env-file .env.docker'
```

기동되면 같은 tailnet 내 어떤 기기에서든 다음 주소로 접속:

- `https://cove.<your-tailnet>.ts.net` (Tailscale Serve 자동 HTTPS)

호스트 경로 매핑은 다음과 같다.

| 컨테이너 안 | 호스트 |
| --- | --- |
| `/nas` | `${NAS_HOST_STORAGE}` (가족 파일 실제 저장 위치) |
| `/app/data` | `./data` (SQLite DB) |
| `/app/thumbnails` | `./thumbnails` (썸네일 캐시) |
| `/var/lib/tailscale` | `./tailscale/state` (Tailscale 노드 상태) |

> Docker 실행 모드에서는 컨테이너 내부 Samba 패키지가 포함되지 않아
> Samba(SMB) 공유는 동작하지 않는다. SMB가 필요한 가족 구성원이 있다면
> 직접 설치(systemd) 방식을 쓰거나, 별도 Samba 컨테이너를 추가로 운영해야 한다.

### B. 직접 설치 (Ubuntu + systemd)

```bash
# 원클릭 설치
./install.sh

# 또는 수동 실행
cd backend && source venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000

# 개발 모드 (프런트엔드 핫 리로드)
cd frontend && npm run dev
```

## Tailscale 연동

Docker compose에 포함된 `tailscale` 서비스는 사이드카 컨테이너로 동작한다.
`cove` 컨테이너가 `network_mode: "service:tailscale"` 로 사이드카의 네트워크
네임스페이스를 공유하므로, 모든 트래픽이 Tailscale 노드 한 곳을 통해서만 들어온다
(호스트 포트 노출 없음).

### 동작 흐름

1. `tailscale/tailscale` 이미지가 `TS_AUTHKEY`로 tailnet에 노드를 등록한다
   (호스트 이름은 `TS_HOSTNAME`, 기본값 `cove`).
2. `tailscale/config/serve.json` 설정에 따라 443/HTTPS 요청을 `127.0.0.1:8000`
   (= cove 컨테이너의 uvicorn) 으로 리버스 프록시한다.
3. tailnet에 가입된 기기는 별도 포트 개방 없이 `https://cove.<tailnet>.ts.net`
   으로 안전하게 접속한다.

### 환경 변수

| 키 | 설명 |
| --- | --- |
| `TS_AUTHKEY` | Tailscale 인증 키. Reusable, non-ephemeral 권장. **필수** |
| `TS_HOSTNAME` | tailnet 안에서 보일 노드 이름 (기본 `cove`) |
| `TS_EXTRA_ARGS` | `tailscale up` 추가 옵션. 예: `--advertise-tags=tag:cove` |

### 외부 인터넷에 공개하기 (선택)

가족 외부 사람과 공유 링크를 쓰려면 Tailscale **Funnel**을 켤 수 있다.
ACL에서 funnel 허용 후 `serve.json`을 `Funnel: { "443": true }` 형태로 확장하면
인터넷에서도 같은 HTTPS URL로 접근 가능하다 (인증/공유 정책은 Cove 자체에서 강제).

> ⚠️ Funnel 사용 시 `NAS_COOKIE_SECURE=true`를 반드시 켜고,
> 기본 admin 비밀번호를 즉시 변경해야 한다.

### 쿠키 / HTTPS

Tailscale Serve는 외부 LetsEncrypt 인증서를 자동 관리한다.
Cove 백엔드가 `Secure` 쿠키를 발급하도록 `.env.docker` 에 다음을 둔다 (compose 기본값).

```
NAS_COOKIE_SECURE=true
```

### 신원 기반 자동 로그인

Tailscale Serve는 인증된 요청에 사용자의 신원을 헤더로 자동 부착한다
(`Tailscale-User-Login: alice@example.com` 형식). 이 흐름을 켜면 가족 구성원이
**비밀번호 없이** Cove에 자동 로그인된다.

#### 동작 흐름

```
가족 기기 (tailnet 가입됨)
   │  https://cove.<tailnet>.ts.net 접속
   ▼
tailscale 사이드카
   │  요청 검증 + Tailscale-User-Login 헤더 부착
   ▼
cove (uvicorn 127.0.0.1:8000)
   │  POST /api/auth/tailscale
   ▼
백엔드: 헤더의 이메일 → users.tailscale_login 매칭 → JWT 쿠키 발급
   │
   ▼
가족 기기: 자동 로그인 완료
```

#### 사용 방법

1. **자동 로그인 토글** (`.env.docker` 의 `NAS_TAILSCALE_AUTH_ENABLED=true`, compose 기본값)
2. **관리자(당신)** 가 `/admin` 페이지에서 가족 한 명씩 등록:
   - 사용자 생성 시 **Tailscale 로그인(이메일)** 필드에 가족의 Tailscale 계정 이메일 입력
   - 또는 기존 사용자 행의 `Tailscale` 버튼으로 나중에 매핑
3. 가족 기기는 tailnet에 가입한 뒤 Cove URL 접속 → 자동 로그인 됨
4. 매핑되지 않은 사람은 자동 로그인 실패 → 일반 로그인 화면으로 떨어짐 (기존 admin 계정 백도어 유지)

#### ⚠️ 보안 — 반드시 지킬 것

`Tailscale-User-Login` 헤더는 **누구든 위조 가능**하다. 이 흐름이 안전한 유일한 조건은
**백엔드(uvicorn 8000) 가 호스트로 절대 노출되지 않는** 경우.

- ✅ Docker compose 구성: `cove` 서비스가 `network_mode: "service:tailscale"` 로
  사이드카의 네트워크 네임스페이스만 공유하고, **호스트 포트 매핑이 없음** → 안전.
- ❌ 직접 설치(systemd) 모드에서 `NAS_TAILSCALE_AUTH_ENABLED=true` 켜기 → 위험.
  uvicorn이 로컬 포트로 들어오는 모든 요청을 신뢰하게 되어, 누구든 헤더만 흉내내면
  관리자 권한 탈취 가능. systemd 모드에서는 **반드시 `false` 로 두기**.

기본값(false)은 안전하므로, 문제가 생기면 `NAS_TAILSCALE_AUTH_ENABLED=false` 로 끄고
일반 로그인만 사용하면 된다.

## 기본 계정

- ID: `admin` / PW: `admin` (첫 로그인 후 변경 권장)
- Docker 모드에서는 `.env.docker`의 `NAS_ADMIN_PASSWORD`로 초기 비밀번호 지정 가능
- Docker + Tailscale 자동 로그인 모드에서도 admin 계정은 **백도어로 유지**된다.
  Tailscale 신원이 매핑되지 않은 사람도 일반 로그인 폼으로 admin 비번을 써서 들어올 수 있다.
