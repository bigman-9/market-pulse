# 마켓 펄스 (Market Pulse) — 파이썬 연동 패키지

내 PC에 설치한 파이썬으로 신뢰할 수 있는 공식/주요 데이터를 수집해 `data.json`으로 만들고, 웹 앱(`index.html`)에서 바로 확인하는 구성입니다.

## 포함된 파일
- `fetch_market_data.py`: 미국·한국 지수/종목, CNN 공포탐욕지수, 원/달러 환율, KRX 투자자별 수급, RSS 주요 뉴스(3건), RSI(14일)·52주 낙폭(MDD)·200일선 이격도 계산 후 `data.json` 저장
- `requirements.txt`: 필요한 파이썬 패키지 목록 (`yfinance`, `requests`, `pykrx`)
- `index.html`: 앞서 만든 토스 스타일 브리핑 웹 앱 (`data.json`이 있으면 자동으로 최신 데이터를 불러오고, 없으면 기본 스냅샷으로 열림)
- `.github/workflows/update.yml`: 나중에 GitHub Pages에 올려 하루 2번(07:20 / 15:45 KST) 무료 자동 업데이트할 때 쓰는 설정 파일

## 1단계: 패키지 설치 (최초 1회)
압축을 푼 폴더에서 터미널(명령 프롬프트 / PowerShell)을 열고 아래 명령어를 실행하세요.

```bash
pip install -r requirements.txt
```

## 2단계: 최신 데이터 수집하기
```bash
python fetch_market_data.py
```
실행이 끝나면 같은 폴더에 `data.json` 파일이 생성됩니다.

## 3단계: 내 PC에서 앱 열어보기
브라우저 보안 정책상 `index.html`을 더블클릭해서 열면 `data.json`을 읽지 못하므로, 파이썬 기본 웹 서버로 열어주세요.

```bash
python -m http.server 8000
```
그 다음 웹 브라우저 주소창에 `http://localhost:8000` 을 입력하면 방금 수집한 최신 데이터가 반영된 앱이 열립니다.

## 4단계: 나중에 핸드폰 앱처럼 자동화하려면
1. GitHub 무료 저장소를 만들고 이 폴더의 파일들을 모두 올립니다.
2. 저장소 **Settings → Pages**에서 `main` 브랜치를 선택해 무료 `https://...` 주소를 만듭니다.
3. GitHub Actions가 매일 오전 7:20, 오후 3:45(한국 시간)에 `data.json`을 자동 갱신합니다.
4. 핸드폰 브라우저로 해당 주소에 접속한 뒤 **'홈 화면에 추가'**를 누르면 앱처럼 사용할 수 있습니다.
