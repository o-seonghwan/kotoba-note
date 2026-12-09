# ARCHITECTURE — 코토바 노트 (AI 일본어 단어 수집·학습 웹앱)

> 한국인 일본어 학습자를 위한 개인용 단어장·학습 웹앱.
> 흐름: **단어 수집 → AI 분석 → 중복 검사 → 사용자 검토 → 단어장 저장 → 학습 → 복습 → 성과 분석**

---

## 1. 전체 구조

```
kotoba-note/
├─ backend/                      # Python 3.12 · FastAPI · SQLAlchemy 2 · Pydantic 2
│  ├─ app/
│  │  ├─ main.py                 # FastAPI 앱, CORS·출처 검사, 라우터 등록, 전역 예외 처리
│  │  ├─ config.py               # 환경변수(.env) 설정 — pydantic-settings
│  │  ├─ database.py             # 엔진/세션, SQLite PRAGMA(foreign_keys) 설정
│  │  ├─ models/                 # ORM 모델 (테이블 정의)
│  │  ├─ schemas/                # 요청·응답 Pydantic 스키마
│  │  ├─ routers/                # API 엔드포인트 (words, wordbooks, tags, scan, songs, study, quiz ...)
│  │  ├─ services/               # 비즈니스 로직 (중복 검사, 숙련도, 통계, 백업 ...)
│  │  ├─ ai/                     # Gemini 클라이언트, 프롬프트, 응답 스키마, 캐시
│  │  ├─ nlp/                    # 정규화(NFKC·가나 변환), 형태소 분석(SudachiPy), 활용 규칙
│  │  ├─ srs/                    # FSRS 스케줄러 래퍼 (UI·DB와 분리, 단독 테스트)
│  │  └─ lyrics/                 # 노래 검색(iTunes Search API) / 가사 입력 모듈 (분석과 분리)
│  ├─ alembic/                   # DB 마이그레이션
│  ├─ tests/                     # pytest (모의 AI 응답은 tests/ 안에서만 사용)
│  ├─ requirements.txt
│  └─ .env.example
├─ frontend/                     # React · TypeScript · Vite · Tailwind CSS · Lucide · Recharts
│  └─ src/
│     ├─ api/                    # fetch 래퍼, 엔드포인트별 함수
│     ├─ components/             # 공용 UI (Ruby 후리가나, 발음 버튼, 모달, 토스트 ...)
│     ├─ pages/                  # 화면 단위
│     ├─ hooks/  lib/  types/
│     └─ main.tsx · App.tsx
├─ scripts/                      # Windows 실행 스크립트 (setup.bat, run.bat, test.bat)
├─ README.md · ARCHITECTURE.md · SKILL.md · review.md
```

### 설계 원칙
- **AI는 백엔드에서만 호출**한다. API Key는 `.env`에만 두고 브라우저로 보내지 않는다.
- **AI 장애 격리**: `ai/` 모듈이 실패해도 단어장 조회·직접 추가·플래시카드·저장된 퀴즈·복습은 동작한다 (AI 기능 엔드포인트만 503 + 안내 메시지).
- **규칙 우선**: 정규화, 가나 변환, 형태소 분리, 동사/형용사 활용은 규칙·SudachiPy로 처리하고 AI는 뜻·문맥·설명 보완에만 쓴다.
- **출처 구분**: 모든 단어 필드 값에 `origin`(`image` / `lyrics` / `ai` / `user` / `import`)을 기록해 원본 추출 정보와 AI 생성 정보를 구분한다.
- **사용자 수정 보호**: `user_edited` 플래그가 있는 필드는 AI 보완 시 명시적 동의 없이는 덮어쓰지 않는다.
- **DB 이식성**: SQLAlchemy 표준 타입만 사용하고 SQLite 전용 문법을 피한다 → `DATABASE_URL`만 바꾸면 PostgreSQL로 전환할 수 있다.
- **로컬 전용·교차 출처 차단(7단계)**: 서버는 `127.0.0.1`에만 연다. CORS는 허용 화면 주소만 응답을 읽게 하고, `main.py`의 출처 검사 미들웨어가
  허용 목록(`FRONTEND_ORIGIN`, `http://localhost:5173`, `http://127.0.0.1:5173`)에 없는 `Origin`의 POST·PUT·PATCH·DELETE를 403으로 거절한다
  (다른 웹사이트가 폼 전송으로 가져오기·복구·초기화를 일으키는 CSRF 방지). `Origin`이 없는 요청(curl·테스트)은 허용.
- **배포 방식(클라우드)**: Railway에서 Docker 이미지 하나가 빌드된 화면(`/app/static`)과 API(`/api`)를 **같은 주소**로 제공한다.
  DB·백업은 Railway Volume(`/data`)의 SQLite. 같은 주소라 로그인 쿠키(HttpOnly·Secure·SameSite=Lax)가 휴대폰 브라우저에서도 막히지 않고, 홈 화면 설치(PWA)가 된다.
  로그인 방식은 설정으로 정한다: `GOOGLE_CLIENT_ID`가 있으면 **구글 로그인 + 초대 코드 가입(여러 사용자)**, `APP_PASSWORD_HASH`만 있으면 관리자 1명 비밀번호, 둘 다 없으면 내 PC 전용(로그인 없음, 1번 사용자).
  `_guard` 미들웨어가 공개 API(`/api/health`, `/api/auth/*`) 외에는 서명된 세션 쿠키(`v2.사용자id.세션버전.만료.임의값.서명`)를 요구하고(401),
  사용자 데이터 라우터마다 `require_user`가 사용자(활성·세션 버전)를 확인한 뒤 요청 동안 `current_user_id`·AI Key를 고정한다.
- **사용자별 데이터 분리**(`app/tenancy.py`): 23개 사용자 데이터 테이블이 모두 `user_id`(users.id, ON DELETE CASCADE)를 가진다.
  SQLAlchemy `do_orm_execute` 이벤트가 모든 ORM SELECT/UPDATE/DELETE에 `user_id = 현재 사용자` 조건(`with_loader_criteria`)을 붙이고, INSERT 때는 열 기본값으로 현재 사용자를 넣는다.
  사용자 정보 없이 조회하면 아무것도 보이지 않는다. 관리자 전체 백업은 DB 파일 단위(관리자 전용), 일반 사용자는 내보내기·가져오기·내 데이터 초기화만.
- **AI Key**: 사용자 본인 Key(AES-GCM, `DATA_ENCRYPTION_KEY`로 암호화해 `users.gemini_key_enc`) → 없으면 관리자만 서버 `GEMINI_API_KEY`. AI 캐시·분당 호출 제한도 사용자별.
  출처 검사는 허용 목록 + 같은 주소(프록시의 `X-Forwarded-Host/Proto` 기준)를 통과시킨다. GitHub Pages는 클라우드 주소 안내 페이지만 배포한다.
- **지연 로딩(7단계)**: Recharts를 쓰는 통계·복습 센터·가사 분석 화면은 `React.lazy`로 분리해 첫 화면 번들을 줄인다.

---

## 2. 주요 기능의 데이터 흐름

### 2-1. AI 사진 스캔
```
[사진 선택/촬영] → (브라우저) 미리보기·회전·자르기 → "외부 AI 전송" 안내 동의
  → POST /api/scan (multipart, 형식·크기 검증)
  → prepare_image (Pillow: 형식 검증·EXIF 회전·2048px 축소·재인코딩으로 메타데이터 제거)
  → ai.service.generate()  ─ Gemini Interactions API, response_format JSON 스키마
       ├ ai_cache 확인 (작업+모델+프롬프트 버전+이미지 해시)
       ├ 분당 호출 제한, 시간 초과·429·5xx·파싱 실패 시 재시도(지수 대기)
       └ 응답을 Pydantic으로 검증 → 실패 시 원인별 한국어 안내
  → build_item: from_image 로 필드별 출처(image/ai) 결정 + SudachiPy 기본형·동사 그룹(rule)
  → services.duplicate.check()  ─ 기존 단어와 대조 (표기·읽기·기본형·품사 종합 점수)
  → 검토용 결과 반환 (DB 미저장, scan_history에는 메타만 기록)
[검토 화면] 수정·삭제·추가·선택, 중복 단어별 처리 방식 선택
  → POST /api/scan/commit  → words / word_meanings / sources / word_sources 저장
     (대표 표기 = 기본형, 이미지 속 활용형은 word_sources.context. 항목별 savepoint로 일부 실패해도 나머지 저장)
```
원본 이미지는 기본적으로 저장하지 않는다(설정에서 켤 수 있음).

### 2-2. 노래 기반 학습 (3단계 구현)
```
[제목/가수 검색] → GET /api/songs/search (app/lyrics/song_search.py, iTunes Search API, Key 불필요)
  → 결과 여러 곡 중 선택 → POST /api/songs (external_id 중복 시 기존 노래 반환) / 검색 실패 시 직접 입력
[가사 확보 — app/lyrics/lyrics_input.py, 분석 모듈과 분리] 사용자 제공 가사만:
   붙여넣기 / POST /api/lyrics/from-txt (UTF-8·Shift_JIS·EUC-JP·UTF-16 판별)
   / POST /api/lyrics/from-image (Gemini OCR, use_cache=False → 가사가 ai_cache에도 남지 않음)
   → 결과는 입력 칸에 채워져 사용자가 확인·수정
  → POST /api/songs/{id}/analyze (저장 없음)
     services/songs.extract_entries: SudachiPy 토큰 → 동사·형용사 뒤 조동사·て·보조동사를 묶어
       '사용 형태'(会いたくて, 待っていた, 泣いてしまった) + 기본형·읽기·품사·동사 그룹, 名詞+する 처리
     → 품사 토글(조사·조동사·감탄사·고유명사), 등장 횟수, 규칙 기반 중요도(등장 횟수·품사만 사용)
     → 단어장 대조(same_word/kana_variant 일치) → 5가지 상태: 새 단어·등록(미학습)·학습 중·복습 필요·암기 완료
     → (선택, 안내 확인 후) Gemini로 뜻·문맥 의미·JLPT 추정을 60개씩 보완 (배치 해시로 캐시, 실패 시 형태소 결과만)
     → 통계: 전체 등장·고유 단어·등록률·암기율·자주 나온 단어·JLPT 분포(추정치만, 없으면 미상)
  → POST /api/songs/{id}/save: 새 단어는 생성, 기존 단어는 연결만(사용자 데이터 덮어쓰기 없음)
     → song_words(등장 횟수·사용 형태·문맥 의미·중요도) upsert, Source(kind=song) 연결,
       노래 단어장(Wordbook kind=song) 자동 생성, songs.analysis_summary에는 수치 통계만
가사 원문은 저장하지 않는다(분석 요청 동안 메모리에서만 사용). 노래 메타·추출 어휘·등장 형태만 저장.
노래 삭제 시 노래·노래 단어장만 지우고 단어와 출처 기록은 남긴다.
```

### 2-3. 학습·복습(SRS) (4단계 구현)
```
[학습 설정(StudySetup)] → POST /api/study/queue (scope: mode·단어장·노래·JLPT·품사·개수·무작위)
  mode=mixed: 복습 예정(due ≤ 지금) 먼저 → 남는 자리를 신규 단어로
  → 카드마다 가능한 방향 계산(뜻 유무·한자/읽기·예문 빈칸) + 평가별 간격 미리보기(srs.preview)
  → 카드 표시(앞면) → 스페이스바/클릭 → 평가 1~4
  → POST /api/study/review → study.apply_result()
       ├ srs.review() (FSRS) → review_cards 갱신, review_logs(mode=flash:<방향>) 기록
       ├ words 통계(학습 횟수·정답/오답·연속 정답·마지막 학습일)
       ├ daily_learning(새 단어·복습·학습 시간) — 실제 학습 때만 행 생성
       └ mastery.recompute() → 숙련도 5단계·점수
  '다시' 카드는 같은 학습 끝에 최대 2번 재출제(새 간격으로 갱신)
```
플래시카드 진행 상태는 localStorage(`kotoba.flashSession`), 퀴즈 세션은 서버(`quiz_sessions.questions`)에 저장해 이어서 할 수 있다.
조회(목록·요약·큐) 시 복습 예정일이 지난 졸업 카드의 단어를 '복습 필요'로 갱신한다(`mastery.refresh_overdue`).

### 2-4. 퀴즈 (4단계 구현, 5단계에서 활용·빈칸·시험 모드 추가)
```
POST /api/quiz/sessions (types[], scope) → 단어마다 가능한 유형 중 하나로 문제 생성
  객관식: 오답 선택지 = 같은 품사·JLPT·비슷한 길이 우선, 의미 같음/포함·등록 유의어·같은 읽기 제외
  → 응답에는 정답을 넣지 않음 (서버 quiz_sessions.questions 에만 보관)
POST /api/quiz/sessions/{id}/answer → answer_check (NFKC·공백/문장부호 제거·가나 통일·복수 뜻·괄호 뜻)
  → study.apply_result (오답=FSRS 다시 / 정답=예정·신규일 때만 보통) → quiz_results 기록
  → 오답 유형: 문제 유형으로 확실할 때만 자동, 그 외 NULL
POST /api/quiz/results/{id}/override → 통계·일일 기록·숙련도 수정, 이후 복습이 없으면 FSRS 되돌려 재계산
POST /api/quiz/results/{id}/ai-review (선택) → 설명만 저장, 채점은 사용자가 결정
GET  /api/mistakes → 오답 단어별 집계(누적 오답·마지막 오답·최근 5회·최신 오답 상세·취약 여부)
```

### 2-5. 심화 학습 (5단계 구현)
```
활용: GET /api/conjugation/words · GET /api/conjugation/{id} (nlp/conjugate.py 규칙 계산)
      POST /api/conjugation/{id}/ai-explain (선택, AI는 설명·'확인 필요' 제안만)
      퀴즈 conj_mc/conj_input → 결과는 quiz_results·daily_learning 에만 (숙련도·FSRS 제외)
빈칸: 퀴즈 cloze_mc/cloze_input → build_context: 저장된 예문(형태소로 단어 자리 찾기)
      + cloze_ai=true 면 예문 없는 단어만 AI 생성 → 규칙 검사 → AI 검증(fits·unique) → 통과분만 출제
시험: POST /api/quiz/sessions {mode:"exam", time_limit_sec} → 진행 중 응답에서 채점·점수 숨김
      → 마감(서버 시각) 지나면 조회·제출 때 자동 종료 → 끝난 뒤 analysis(유형·품사별)·해설·안 푼 문제 정답 공개
독해: POST /api/reading (AI) → 지문·번역·문제·용어 → 문제 검증 → Sudachi 토큰(읽기·기본형·품사) 저장(reading_passages)
      GET /api/reading/{id} → 토큰에 현재 단어장 단어 연결(강조) · POST /api/reading/{id}/words → 단어 저장(출처 kind=reading)
비교: POST /api/compare (AI, 캐시) → 빈도 수치 제거·예문/퀴즈 검사 → 화면
      GET /api/compare/suggestions (퀴즈 혼동·같은 읽기·같은 뜻·예시·이전 기록) · POST /api/compare/cached (AI 없이 이전 결과)
```

### 2-6. 학습 관리 (6단계 구현, AI 사용 안 함)
```
대시보드: GET /api/dashboard → study.summary + 목표 달성률(목표 0은 제외) + 연속 학습(오늘 또는 어제까지)
          + 학습 계획: 복습 = min(지금 복습할 단어, 남은 복습 목표), 신규 = 남은 신규 목표
            (복습 대기가 복습 목표의 2배를 넘으면 신규 0) → '오늘의 학습 시작' = mixed 큐(복습 → 신규, 섞지 않음)
          + 최근 노래 = 노래 단어 중 가장 최근 학습한 단어 기준
통계: GET /api/stats?days=7|30|90|365|0(전체)&group=day|week|month
      daily_learning(학습량·시간) + words.created_at(신규 등록) + quiz_results·review_logs(flash:*)(정답률)
      → 빈 구간은 응답에서만 0으로 채움(DB에 행을 만들지 않음). 일별 120칸·주별 106칸을 넘으면 더 큰 단위로 묶음
      누적 암기 완료 = daily_learning.mastered_total(학습한 날 마지막 값 스냅샷, 6단계부터)
      GET /api/stats/calendar → 최근 53주 중 학습한 날만
내보내기: GET /api/export/words?format=csv|json|anki&wordbook_id= (UTF-8, CSV는 BOM·수식 방지 ')
가져오기: POST /api/import/preview (DB 변경 없음) → POST /api/import/commit (같은 파일 재전송)
          헤더 별칭 인식 → WordCreate 검증 → find_duplicates(같은 단어 판정) → 새로 저장 / merge_into(add_meaning) / 건너뜀
          출처 sources.kind=import, 값 출처 origin=import
백업: POST /api/backups (sqlite3 backup API → backend/backups/manual-*.db) · GET 목록/내려받기 · DELETE
복구: POST /api/backups/{name}/restore {confirm:"복구"} · POST /api/backups/upload (restore_now)
      임시 사본 → 무결성·단어 테이블·리비전 검사 → (이전 버전) alembic upgrade / (버전 없음) 스키마 완전 일치 시 stamp
      → 현재 DB를 pre-restore-*.db로 백업 → 연결 정리 후 덮어쓰기
초기화: POST /api/reset/learning {confirm:"학습 기록 초기화"} · POST /api/reset/words {confirm:"단어장 초기화"} (실행 전 pre-reset-*.db)
```

---

## 3. 데이터베이스 ERD

```mermaid
erDiagram
    words ||--o{ word_readings : has
    words ||--o{ word_meanings : has
    words ||--o{ word_examples : has
    words ||--o{ word_conjugations : has
    words ||--o{ word_relations : "from"
    words ||--o{ wordbook_words : in
    wordbooks ||--o{ wordbook_words : contains
    words ||--o{ word_tags : tagged
    tags ||--o{ word_tags : labels
    words ||--o{ word_sources : from
    sources ||--o{ word_sources : provides
    songs ||--o| sources : "is a"
    scan_history ||--o| sources : "is a"
    songs ||--o{ song_words : contains
    words ||--o{ song_words : appears
    words ||--|| review_cards : srs
    review_cards ||--o{ review_logs : logs
    quiz_sessions ||--o{ quiz_results : has
    words ||--o{ quiz_results : asked
    reading_passages }o--o{ words : uses

    words {
        int id PK
        string surface "일본어 표기(대표)"
        string lemma "사전 기본형"
        string kanji "한자 표기"
        string hiragana
        string katakana
        string pos "품사"
        string jlpt_level "추정 N5~N1"
        string verb_group "1/2/3그룹"
        text memo
        bool favorite
        string status "미학습~암기 완료"
        float proficiency
        int study_count
        int correct_count
        int wrong_count
        int streak
        json field_origins "필드별 출처(image/ai/user...)"
        json user_edited "사용자 수정 필드"
        string dedup_key "중복 방지 키"
        datetime created_at
        datetime updated_at
    }
    review_cards {
        int id PK
        int word_id FK "UNIQUE"
        datetime due
        datetime last_review
        float stability
        float difficulty
        int state
        int reps
        int lapses
        int last_rating
        float interval_days
    }
```

### 테이블 목록 (요구된 23개 + 여러 사용자용 users·invites)

> 회원가입 추가 후: 아래 23개 테이블 모두 `user_id` 열이 있고, 이름·날짜 등의 UNIQUE 는 `(user_id, …)` 기준이다.
> `users`(구글 sub·이메일·이름·관리자·활성·세션 버전·암호화된 Gemini Key), `invites`(초대 코드 해시·끝 4자리·사용 횟수·만료·취소).

| 테이블 | 역할 | 주요 제약 |
|---|---|---|
| words | 기본 단어 정보 | UNIQUE(lemma, hiragana, pos) 성격의 `dedup_key` UNIQUE, idx(lemma), idx(hiragana) |
| word_readings | 복수 읽기 | FK words CASCADE, UNIQUE(word_id, reading) |
| word_meanings | 복수 한국어 뜻 | FK CASCADE, UNIQUE(word_id, meaning), origin |
| word_examples | 예문·해석 | FK CASCADE, origin(image/ai/user) |
| word_conjugations | 활용형 | FK CASCADE, UNIQUE(word_id, form_type) |
| word_relations | 유의어/반의어/관련 표현 | FK CASCADE, UNIQUE(word_id, relation_type, target_text) |
| wordbooks | 사용자 단어장 | UNIQUE(name) |
| wordbook_words | 단어장-단어 N:M | PK(wordbook_id, word_id) |
| tags / word_tags | 태그 N:M | UNIQUE(name) / PK(word_id, tag_id) |
| sources / word_sources | 출처 N:M | sources.kind(image/song/manual/import/reading), PK(word_id, source_id) |
| songs | 노래 메타 | UNIQUE(external_id), source_id FK |
| song_words | 노래-단어 + 등장 횟수·실제 형태 | PK(song_id, word_id) |
| scan_history | 스캔 기록(메타만) | |
| review_cards | SRS 상태 | word_id UNIQUE, idx(due) |
| review_logs | 복습 기록 | idx(reviewed_at) |
| quiz_sessions / quiz_results | 퀴즈·시험 기록 | FK, idx(word_id), 오답 유형 |
| reading_passages | AI 독해 지문 | |
| daily_learning | 일일 학습 통계 | UNIQUE(date) |
| settings | 사용자 설정 key/value | UNIQUE(key) |
| ai_cache | AI 응답 캐시 | UNIQUE(cache_key = 작업종류+모델+입력해시) |

- 모든 FK는 `ON DELETE CASCADE`(연결 테이블) 또는 `SET NULL`(기록 테이블)로 무결성을 유지한다. SQLite는 연결 시 `PRAGMA foreign_keys=ON`.
- 오답 노트는 별도 테이블 없이 `quiz_results`(is_correct=false)를 집계한다.
- 스키마 변경은 **Alembic** 마이그레이션으로만 한다. 앱 시작 시 `alembic upgrade head` 자동 실행, 실행 전 DB 파일을 `backups/`에 자동 복사.

---

## 4. 페이지 구성 (모바일 기준 UI)

**모바일·데스크톱 모두 모바일 레이아웃**을 사용한다. 데스크톱에서는 화면 가운데에 최대 480px 폭의 앱 화면을 띄우고, 바깥은 은은한 배경으로 둔다.

- 상단: 화면 제목 + 보조 액션(뒤로가기, 설정 등)
- 하단 탭 바(5개): **홈 · 단어장 · 수집(+) · 학습 · 더보기** (6단계에서 설정 탭을 더보기로 확장)
  - 수집: AI 사진 스캔 / 음악 학습 / 직접 추가
  - 학습: 학습 센터(플래시카드·퀴즈·활용·빈칸) / 복습 센터 / 시험 모드
  - 더보기: 오답 노트 · AI 독해 · 단어 비교 · 학습 통계 · 데이터 백업 · 설정

| 경로 | 화면 | 단계 |
|---|---|---|
| `/` | 홈 대시보드 (목표·달성률·연속 학습·학습 계획·추천·취약·최근 노래/단어) | 6 ✅ |
| `/words`, `/words/:id`, `/words/new` | 내 단어장 / 상세·수정 / 직접 추가 | 1 |
| `/scan` | AI 사진 스캔 + 검토 | 2 |
| `/songs`, `/songs/:id`, `/songs/:id/analyze` | 노래 검색·내 노래 / 노래별 단어장(완성도·필터) / 가사 입력·분석·저장 | 3 ✅ |
| `/study`, `/study/flashcards`, `/study/quiz` | 학습 센터 / 플래시카드 / 퀴즈 | 4 ✅ |
| `/review` | 복습 센터 (지금 복습·오늘 목표·7일 예정) | 4 ✅ |
| `/mistakes` | 오답 노트 (유형·취약 단어) | 4 ✅ |
| `/conjugation`, `/exam` | 활용 학습(목록·활용표·가리고 외우기) / 시험 모드(설정·기록) | 5 ✅ |
| `/reading`, `/reading/:id`, `/compare` | AI 독해 목록·만들기 / 지문 보기 / 단어 비교 | 5 ✅ |
| `/stats` | 학습 통계 (기간 필터, Recharts 차트, 학습 달력) | 6 ✅ |
| `/data` | 데이터 관리 (가져오기·내보내기·백업·복구·초기화) | 6 ✅ |
| `/more` | 더보기 (통계·데이터 관리·오답 노트·독해·비교·음악·설정) | 6 ✅ |
| `/settings` | 설정 (하루 학습 목표, 다크 모드, 글자 크기, 후리가나, 발음, 암기 기준) | 1~6 ✅ |

디자인: 아이보리·흰 배경, 차분한 녹색 포인트, 둥근 카드, 넉넉한 여백, 애니메이션 최소화, 한자·후리가나 가독성 우선(Noto Sans JP/KR).

---

## 5. 개발 단계별 계획

| 단계 | 내용 | 산출물 |
|---|---|---|
| 1 | 폴더 구조, 백엔드/프론트 환경, 전체 DB 스키마 + 마이그레이션, 모바일 레이아웃, 단어장 CRUD·검색·필터·정렬, 후리가나·발음, 일괄 작업 | 동작하는 단어장 + 테스트 |
| 2 | 이미지 업로드·편집, Gemini 구조화 추출, 중복 검사, 검토·저장 | 스캔 기능 + 모의 응답 테스트 |
| 3 | 노래 검색, 가사 입력, SudachiPy 분석, AI 보완, 대조·통계, 노래별 단어장 | 음악 학습 |
| 4 | 플래시카드, 객관식/주관식/듣기 퀴즈, FSRS, 숙련도, 오답 노트 | 학습·복습 |
| 5 | 활용 학습, 빈칸 채우기, AI 독해, 단어 비교, 시험 모드 | 심화 학습 |
| 6 | 대시보드, 목표, 통계, 노래별 현황, 가져오기/내보내기·백업 | 학습 관리 |
| 7 | 전체 테스트, 반응형·보안·예외 점검, 문서 | README·SKILL·review (완료) |

각 단계가 끝나면 구현 기능, 변경 파일, 테스트 결과, 발견된 문제를 정리한다.
