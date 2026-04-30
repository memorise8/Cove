# Family NAS

Ubuntu 서버에서 실행되는 가족용 NAS 웹 애플리케이션.
파일 관리, 동영상 스트리밍, 사진 갤러리 기능을 제공한다.

## 프로젝트 구조

```
nas/
├── backend/        # FastAPI 백엔드 서버 (Python)
│                     API 서버, 인증, 파일 처리, DB 관리
│
├── frontend/       # React 프론트엔드 (TypeScript + Vite)
│                     웹 UI, 빌드 후 dist/를 백엔드가 서빙
│
├── data/           # SQLite 데이터베이스 (nas.db)
│                     사용자 계정, 활동 로그 저장
│
├── thumbnails/     # 이미지 썸네일 캐시
│                     Pillow가 생성한 .webp 썸네일 저장
│
├── nginx/          # nginx 역방향 프록시 설정
│                     프로덕션 배포 시 사용하는 설정 파일
│
└── install.sh      # 원클릭 설치 스크립트
                      venv, npm, systemd 서비스 자동 설정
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

```bash
# 백엔드 실행
cd backend && source venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000

# 개발 모드 (프론트엔드 핫 리로드)
cd frontend && npm run dev
```

## 기본 계정

- ID: `admin` / PW: `admin` (첫 로그인 후 변경 권장)
