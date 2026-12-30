# 📊 네이버 통합검색 순위표 — PC 체크기 + Streamlit 순위표

**순위 체크는 소라님 PC에서(2.5초 간격으로 천천히, 차단 걱정 없이)**, **순위표는 GitHub + Streamlit Cloud에서 언제 어디서든(폰에서도!)** 보는 하이브리드 프로그램이에요.

- PC에서 `run_check.bat` 을 더블클릭하면 `data/sleepcity.json`, `data/wolbojang.json` 이 새 순위로 바뀝니다.
- 그 두 파일을 GitHub에 올리면 Streamlit 순위표가 30초~1분 안에 자동으로 새 순위를 보여 줘요.
- 지금 미니앱(슬립시티·월보장)에 저장돼 있던 **채널·키워드·마지막 순위**를 그대로 옮겨 담아 두었어요.

| 항목 | 슬립시티 | 월보장 |
|---|---|---|
| 채널 | 8곳 | 7곳 |
| 키워드 | 136개 | 10개 |
| 처음 저장된 순위 | 2026-12-29 23:23 기준 (노출 106 · 미노출 30) | 2026-12-29 23:34 기준 (노출 9 · 미노출 1) |

---

## 📁 파일 구성

```
naver-rank-streamlit/
├─ streamlit_app.py        ← Streamlit Cloud가 실행하는 순위표 화면
├─ checker.py              ← PC에서 순위를 체크하는 프로그램 (순차 2.5초 · 연속 3회 실패 시 자동 중단)
├─ config.json             ← 간격·자동 푸시 등 설정
├─ requirements.txt        ← 필요한 파이썬 패키지 3개 (streamlit, pandas, requests)
├─ data/
│   ├─ sleepcity.json      ← 슬립시티 데이터 (채널 8 · 키워드 136)
│   └─ wolbojang.json      ← 월보장 데이터 (채널 7 · 키워드 10)
├─ run_check.bat           ← ★ PC 체크 실행 (더블클릭)
├─ run_dashboard_local.bat ← PC에서 순위표 미리보기 (선택)
├─ README.md               ← 이 파일
└─ .gitignore
```

**전체 흐름은 4줄이에요.**
1. GitHub에 **새 저장소**를 만들고 이 파일들을 올리기 (1단계)
2. Streamlit Cloud에서 **Deploy** (2단계) → 여기까지 하면 순위표가 바로 보여요
3. PC에서 `run_check.bat` 실행 → 새 순위 저장 (3단계)
4. 바뀐 `data\*.json` 두 파일을 GitHub에 올리기 → 순위표 자동 반영 (3단계)

---

## 🧰 준비물

- Windows PC + 인터넷
- GitHub 계정 (이미 `naver-ai-writer` 로 쓰고 있는 그 계정!)
- Streamlit Cloud: https://share.streamlit.io 에서 **Continue with GitHub** 로 로그인 (무료)
- Python (Windows용): `run_check.bat` 이 없으면 설치 방법을 안내해 줘요. 직접 받을 때는 https://www.python.org/downloads/ → 설치 첫 화면 맨 아래 **`Add python.exe to PATH` 꼭 체크** → `Install Now`.

---

## 0단계: 압축 풀기

`naver-rank-streamlit.zip` 을 바탕화면 같은 곳에 **압축 풀기** 해 주세요. (zip 안에서 바로 실행하면 안 돼요!)

압축을 풀면 `naver-rank-streamlit` 폴더가 생기고, 그 안에 위의 파일들이 들어 있어요.

---

## 1단계: GitHub에 새 저장소 만들기

1. https://github.com 로그인 → 오른쪽 위 **`+`** → **New repository**
2. 입력:
   - **Repository name**: `naver-rank-dashboard`
   - **Private** 선택 (권장 — 키워드·채널·순위가 들어 있어요. Streamlit Cloud 무료로도 Private 저장소 연결돼요)
   - 나머지는 기본값 → 초록색 **Create repository**
3. 저장소 첫 화면에 있는 파란 링크 **`uploading an existing file`** 클릭
   (또는 **Add file → Upload files**)
4. ### ⚠️ 가장 중요 — 폴더가 한 겹 더 들어가지 않게!
   - 압축 푼 **`naver-rank-streamlit` 폴더를 열고**, 그 **안에 있는 것들 전체 선택(Ctrl+A)** → 업로드 칸에 드래그
   - ❌ `naver-rank-streamlit` **폴더 자체**를 끌어다 놓으면 GitHub에 `naver-rank-streamlit/streamlit_app.py` 처럼 한 겹 더 들어가요.
   - ⭕ 올린 뒤 저장소 파일 목록 맨 위에 `streamlit_app.py`, `requirements.txt`, `checker.py`, `README.md` 가 **바로** 보여야 하고, `data` 폴더를 누르면 `sleepcity.json`, `wolbojang.json` 이 보여야 정상이에요.
   - `.gitignore` (점으로 시작하는 파일)는 탐색기에서 안 보일 수 있어요 → 탐색기 위쪽 **보기 → 숨긴 항목** 체크. `.gitignore` 는 없어도 배포는 되니 안 보이면 건너뛰어도 괜찮아요.
   - **파일 이름은 바꾸지 마세요.** 특히 `streamlit_app.py` 그대로!
5. 아래 **Commit changes** 버튼 클릭 (메시지는 아무거나 `init`).

**확인**: 저장소 파일 목록에서 `streamlit_app.py` 가 **맨 앞(루트)** 에 있으면 성공!
만약 `naver-rank-streamlit` 폴더 안에 들어가 버렸다면 → 그 폴더를 지우고(폴더 클릭 → `···` → Delete file → Commit) 안쪽 파일을 다시 올리는 게 제일 깔끔해요. (급하면 2단계에서 Main file path 를 `naver-rank-streamlit/streamlit_app.py` 로 적어도 동작해요.)

---

## 2단계: Streamlit Community Cloud에 배포

1. https://share.streamlit.io → **Continue with GitHub** → GitHub 로그인 → Authorize
2. 오른쪽 위 **Create app** → **Deploy a public app from GitHub** (화면에 따라 `Yup, I have an app` / `Deploy now`)
3. 입력:
   - **Repository**: `<소라님 GitHub 아이디>/naver-rank-dashboard`
     - Private 저장소가 목록에 안 보이면: 바로 아래 **Grant access** / **I have a private repo** 클릭 → GitHub 권한 화면에서 **Only select repositories → naver-rank-dashboard** → **Install & Authorize**
   - **Branch**: `main`
   - **Main file path**: `streamlit_app.py`  ← **이 철자 그대로!**
   - **App URL** (선택): `naver-rank-dashboard` → 주소가 `https://naver-rank-dashboard.streamlit.app` 가 돼요 (이미 누가 쓰는 이름이면 뒤에 숫자를 붙여 주세요)
4. **Deploy!** → 처음엔 `Building...` (1~3분, requirements.txt 로 패키지 설치)
5. 화면이 뜨면 끝! 이렇게 보여요:
   - 위쪽 탭: **슬립시티** / **월보장**
   - 요약 카드 7개: 전체 키워드 · 노출 · 전체 미노출 · 1위 · 1개만 노출 · 8위 이하 · 마지막 업데이트
   - **슬립시티 탭에만** 필터 4개: 전체 / 1개만 노출 / 전체 미노출 / 8위 이하 (괄호 안은 개수)
   - 키워드 검색박스, 정렬(기본 순서 / 가나다순)
   - 교차 매트릭스 표 (가로=채널, 세로=키워드): 🟩 1위 · 🟢 1~3위 · ⬜ 4~7위 · 🟥 8위 이하 · ⚪ 미노출
   - **CSV 다운로드** 버튼, 파일 수정 시각 표시
   - 🔎 키워드 상세 보기 (제목·링크·확인 시각)
   - 왼쪽 사이드바: 🔄 새로고침, JSON 직접 올려 보기(보조)

폰에서도 그 주소를 열면 똑같이 보여요. 홈 화면에 추가해 두면 편해요.

> 💡 처음 보이는 순위는 미니앱에 마지막으로 저장돼 있던 값이에요. PC에서 한 번 체크해서 올리면 그때부터 새 값이 돼요.

---

## 3단계: PC에서 순위 체크하기 (소라님 PC IP로!)

1. 압축 푼 폴더에서 **`run_check.bat` 더블클릭**
   - 처음 한 번만: `.venv` 가상환경 만들고 `streamlit·pandas·requests` 설치 (1~3분)
   - `Python 이 설치되어 있지 않아요` 가 나오면 → 안내대로 python.org에서 설치 (**Add python.exe to PATH** 꼭 체크!) → 창 닫고 다시 더블클릭
2. 번호 고르기: `1` 전체(슬립시티+월보장) / `2` 슬립시티만 / `3` 월보장만
3. `끝나고 GitHub 에 자동으로 올릴까요? [y/n]` → 처음엔 그냥 **Enter** (자동 푸시 꺼짐 → 아래 **방법 A**로 올리기)
4. 진행 화면 예시:
   ```
   [1/136] 진주침대 -> 노출 1개 (2위)
   [2/136] 창원침대 -> 노출 2개 (1위, 4위)
   ...
   [12/136] 부산가구단지 -> 노출 2개 (3위, 7위)
   [13/136] ... -> 미노출 (검색결과 40건)
   ```
   - **간격 2.5초**: 슬립시티 136개 ≈ 6분, 월보장 10개 ≈ 30초 (+ 채널 최근글 확인 15곳 ≈ 15초)
   - **연속 3회 실패하면 즉시 자동 중단**하고, 그때까지 성공한 부분은 이미 저장돼 있어요.
   - 키워드 하나 성공할 때마다 `data\*.json` 에 바로 저장돼요. (중간에 창을 닫아도 진행분 보존)
   - 끝나면 창이 닫히지 않게 멈춰 있어요. 확인하고 아무 키나 누르면 메뉴로 돌아가요.
5. ### GitHub에 올리기 — 둘 중 하나만 하세요

   **방법 A — 웹에서 두 파일만 올리기 (가장 쉬움, 추천)**
   1. GitHub 저장소 → **`data` 폴더** 클릭
   2. 오른쪽 위 **Add file → Upload files**
   3. PC의 `naver-rank-streamlit\data\` 폴더에 있는 **`sleepcity.json`, `wolbojang.json`** 두 파일을 끌어다 놓기
   4. **Commit changes** → 30초~1분 뒤 Streamlit 순위표에서 🔄 새로고침!
   (같은 이름의 파일이라 깃허브가 자동으로 덮어써요. 파일 이름은 바꾸지 마세요!)

   **방법 B — 자동 푸시 (한 번만 설정하면 체크 끝날 때 자동으로 올라감)**
   1. https://git-scm.com/download/win 에서 **Git for Windows** 설치 (Next 연타 → Install)
   2. 압축 푼 폴더 안 빈 곳에서 **Shift + 오른쪽 클릭** → **터미널에서 열기** (또는 PowerShell)
   3. 아래를 한 줄씩 복사해서 Enter ( `<아이디>` 는 GitHub 아이디로 바꾸기):
      ```
      git init -b main
      git remote add origin https://github.com/<아이디>/naver-rank-dashboard.git
      git fetch origin
      git reset --mixed origin/main
      git branch --set-upstream-to=origin/main main
      ```
      - 처음 한 번은 GitHub 로그인 창이 뜰 수 있어요 → **Sign in with your browser** → 허용
      - 커밋 이름/이메일을 물어보면:
        ```
        git config --global user.name "신소라"
        git config --global user.email "GitHub에 등록한 이메일"
        ```
   4. 이제 `run_check.bat` 의 자동 푸시 질문에서 **`y`** (또는 git 저장소면 그냥 Enter) → 체크가 끝나면 `data/*.json` **만** `git add → commit → push` 해요. (강제 푸시는 절대 안 해요!)
   5. 항상 자동으로 푸시하고 싶으면 `config.json` 의 `"auto_git_push": true` 로 바꿔 두세요.

   > 푸시가 실패하면 화면에 이유와 해결 방법이 나와요. 급할 땐 언제든 **방법 A**로 두 파일만 올리면 돼요.

---

### ⌨️ bat 없이 직접 실행하고 싶을 때 (참고)

```bat
.venv\Scripts\python.exe checker.py --target all
.venv\Scripts\python.exe checker.py --target sleepcity --interval 2.5
.venv\Scripts\python.exe checker.py --target wolbojang --no-sync
.venv\Scripts\python.exe checker.py --target all --push
.venv\Scripts\python.exe checker.py --dry-run
```

| 옵션 | 설명 |
|---|---|
| `--target all\|sleepcity\|wolbojang` | 체크 대상 (기본 `all` = 슬립시티+월보장) |
| `--interval 2.5` | 요청 간격(초). 기본 2.5초. 1초 미만은 경고 |
| `--max-failures 3` | 연속 실패 몇 번에 멈출지 (기본 3) |
| `--no-sync` | 채널 최근 글(블로그 RSS·카페 페이지) 수집을 건너뜀 (키워드 체크는 그대로) |
| `--push` | 체크 후 `data/*.json` 만 git add / commit / push (강제 푸시 없음) |
| `--no-push` | `config.json` 의 `auto_git_push` 가 켜져 있어도 이번엔 푸시 안 함 |
| `--dry-run` | **네트워크 없이** 파일 구조·통계만 점검 (JSON 고친 뒤 확인용) |
| `--limit 5` | 앞에서 N개 키워드만 체크 (시험용) |
| `--log` | `logs\check_날짜_시각.log` 에 실행 로그 저장 |

종료 코드: `0` 정상 · `1` 설정/파일 오류 · `2` 연속 실패로 자동 중단 · `3` 푸시 실패

### 🖥️ PC에서 순위표 미리보기 (선택)

`run_dashboard_local.bat` 더블클릭 → 브라우저에 순위표가 열려요. (GitHub·Streamlit 계정 없이 PC에 있는 `data\*.json` 으로 바로 확인. 검은 창에서 Ctrl+C 로 종료)

---

## 4단계: 매일 자동 실행 (Windows 작업 스케줄러)

먼저 `run_check.bat` 을 한 번 **직접** 실행해서 `.venv` 설치가 끝나 있어야 해요.

1. 키보드 **Win + R** → `taskschd.msc` → Enter
2. 오른쪽 **기본 작업 만들기...**
3. 이름: `네이버 순위체크` → 다음
4. 트리거: **매일** / 시작 시간: **오전 8시 30분** (원하는 시간; 그때 PC가 켜져 있어야 실행돼요) → 다음
5. 동작: **프로그램 시작** → 다음
   - 프로그램/스크립트: `C:\...\naver-rank-streamlit\run_check.bat` (찾아보기로 선택)
   - 인수 추가(옵션): `--auto`
   - 시작 위치(옵션): `C:\...\naver-rank-streamlit`
6. **마침** → 목록에서 오른쪽 클릭 → **실행**으로 한 번 시험해 보기

- `run_check.bat --auto` 는 질문 없이 **전체(슬립시티+월보장)** 를 체크하고, git 저장소면 푸시까지 해요. 실행 로그는 `logs\check_날짜_시각.log` 에 쌓여요.
- PC가 꺼져 있으면 그날은 건너뛰어요. (작업 속성 → 설정 → "예약된 시작 시간을 놓친 경우 가능한 한 빨리 작업 실행" 체크 가능)
- 도는 동안(약 7~8분) PC가 절전에 들어가지 않게만 해 두면 안전해요.
- 참고: 피클 미니앱은 매일 09:30에 따로 자동 체크해요. 이 PC 체크는 소라님 PC IP로 도는 **별개** 프로그램이에요.

---

## 5단계: 자주 막히는 점

| 증상 | 원인 · 해결 |
|---|---|
| `HTTP 403` / `HTTP 502` 가 뜨고 **연속 3회 실패로 자동 중단** | 네이버가 잠시 막은 것. **30분~1시간 기다렸다가** 다시 실행하세요. 간격을 줄여 연타하지 마세요. (성공한 부분은 저장됨) |
| Streamlit 순위표에 예전 순위가 그대로 | ① 화면 🔄 새로고침(또는 30초 대기) ② GitHub 저장소에서 `data/sleepcity.json` 의 최근 커밋 시각이 방금인지 확인 ③ 웹 업로드 때 `data` 폴더 안에 덮어썼는지 확인 |
| 배포 오류 `file does not exist: streamlit_app.py` | 저장소 구조 문제. 파일 목록 맨 앞에 `streamlit_app.py` 가 있어야 해요. `naver-rank-streamlit/` 폴더 안에 들어갔으면 → Main file path 를 `naver-rank-streamlit/streamlit_app.py` 로 적거나, 폴더를 지우고 안쪽 파일을 다시 업로드 |
| Private 저장소가 Repository 목록에 안 보임 | Create app 화면의 **Grant access / I have a private repo** → GitHub 권한 화면에서 **Only select repositories → naver-rank-dashboard → Install & Authorize** |
| `python` 이 없다고 나오거나 Microsoft Store 가 열림 | python.org 에서 Python 설치 + **Add python.exe to PATH** 체크 → 설치 후 창 닫고 다시 실행 |
| `run_check.bat` 창이 금방 꺼져요 | zip **안에서** 실행하지 말고 꼭 압축을 풀어서 실행. 그래도 꺼지면 빈 곳 Shift+우클릭 → 터미널에서 열기 → `run_check.bat` 입력해 오류 문구 확인 |
| GitHub에 올렸는데 파일이 두 개로 생김 (`sleepcity (1).json`) | `data` 폴더의 **Upload files** 로 올리면 같은 이름일 때 자동으로 덮어써요. 다른 폴더(루트)에 올리지 않았는지 확인 |
| CSV를 엑셀에서 열었는데 한글이 깨짐 | 이 CSV는 UTF-8 BOM 이라 보통 안 깨져요. 혹시 깨지면 엑셀 **데이터 → 텍스트/CSV** 에서 원본 인코딩 UTF-8 선택 |
| JSON을 손으로 고쳤더니 화면에 오류가 남 | `checker.py --dry-run` 실행 → 어느 키워드·채널이 틀렸는지 알려 줘요. (쉼표·따옴표 확인) |
| 순위 기준이 궁금해요 | 네이버 **모바일 통합검색 상위 40건** 기준. 등록 채널의 **최근 글 30개**에 있는 글이면 `최근 30글` 표시. 같은 카드의 묶음 글은 1개 순위로 셈 |

> 🔒 Streamlit Cloud 무료 앱은 **주소(URL)를 아는 사람은 볼 수 있어요.** 저장소는 Private 로 두고, 앱 주소는 혼자/가까운 사람만 공유하세요. 키워드·순위·채널 이름만 들어 있고 개인정보는 없어요.

---

## 📄 데이터 파일 구조 (`data/sleepcity.json`, `data/wolbojang.json`)

```json
{
  "name": "슬립시티",
  "updated_at": "2026-12-29 23:23",
  "source": "pickle-mini-app:977cbc75-...",
  "channels": [
    { "id": 3, "label": "스틸 블로그", "type": "blog", "slug": "steal1-", "url": "https://blog.naver.com/steal1-", "recent_count": 21 }
  ],
  "keywords": [
    {
      "id": 134,
      "keyword": "김해침대",
      "checked_at": "2026-12-29 23:23",
      "total": null,
      "hits": [
        {
          "channel_id": 8, "label": "슬립시티카페", "kind": "cafe", "slug": "qhsghtjsals",
          "rank": 5, "title": "…게시글 제목…", "url": "https://cafe.naver.com/qhsghtjsals/123",
          "post_id": "123", "in_recent30": true, "count": 1,
          "posts": [ { "rank": 5, "post_id": "123", "title": "…", "url": "…", "in_recent30": true } ]
        }
      ]
    }
  ]
}
```

- `hits` = 이 키워드에서 노출된 **등록 채널별 최고 순위** (한 채널에 글이 여러 개 걸리면 가장 높은 순위가 `rank`, 나머지는 `posts`).
- 미니앱에서 옮긴 기존 데이터는 순위만 있어서 `title`·`url` 이 비어 있어요 → **PC에서 한 번 체크하면** 제목·URL 이 채워져요.
- `total` = 그때 찾은 통합검색 결과 건수 (체커가 채움), `in_recent30` = 채널의 최근 글 30개 안의 글인지.

## ⚙️ 설정 (`config.json`)

| 키 | 기본값 | 설명 |
|---|---|---|
| `target` | `"all"` | 기본 체크 대상 (`all` / `sleepcity` / `wolbojang`) |
| `interval` | `2.5` | 키워드 요청 간 간격(초) |
| `max_consecutive_failures` | `3` | 연속 몇 번 실패하면 자동 중단할지 |
| `sync_channels` | `true` | 채널 최근 글(블로그 RSS·카페 페이지) 수집 여부 |
| `sync_interval` | `1.0` | 채널 최근 글 요청 간 간격(초) |
| `max_integrated_items` | `40` | 통합검색에서 볼 상위 결과 수 |
| `max_recent_posts` | `30` | 채널별 최근 글 수집 개수 |
| `auto_git_push` | `false` | `true` 면 run_check.bat 질문 없이도 체크 후 자동 푸시 (bat 에서 `n` 고르면 그번은 안 함) |

---

## ✅ 검증 메모

- `checker.py --dry-run`: 슬립시티 채널 8·키워드 136, 월보장 채널 7·키워드 10 정상 로드·구조 검사 통과
- `checker.py` 파싱·매칭·연속 3회 실패 중단·2.5초 간격·git push(로컬 테스트 원격)·`--push` 실패 시 강제 푸시 금지: 모두 mock/로컬 테스트로 확인 (**네이버로 실제 요청 0회**)
- `streamlit_app.py`: Streamlit AppTest 로 두 탭·KPI 7개·슬립시티 전용 필터(전체 136 / 1개만 노출 54 / 전체 미노출 30 / 8위 이하 33)·검색·정렬·CSV·상세·파일 수정 시각 렌더 확인
