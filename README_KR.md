# Nanafey Assistant

[简体中文](./README.md) | [繁體中文](./README_TW.md) | [English](./README_EN.md) | [日本語](./README_JA.md) | **한국어**

<p align="center"><img src="tools/logo/Nanafey.svg" width="128" height="128" alt="Nanafey Assistant"></p>

Windows용 「붕괴: 인연정령」 런처 겸 자동화 도우미입니다.

> 초기 개발 단계입니다. Nanafey Assistant는 [March7thAssistant](https://github.com/moesnow/March7thAssistant)에서 포크해 「붕괴: 인연정령」에 맞게 다시 만들고 있습니다. 게임 안의 자동화 작업은 게임 정식 출시 후에 추가됩니다.
>
> 이 README는 중국어 간체 버전을 번역한 것입니다. 내용이 다를 경우 중국어 간체 버전을 기준으로 합니다.

## 지금 사용할 수 있는 기능

- **홈**: FufuLauncher 스타일로 게임 공식 배경(내 사진, 슬라이드쇼, 동영상으로도 변경 가능), 배너, 공지를 보여 줍니다. 버튼은 게임 상태에 맞춰 설치, 업데이트, 게임 실행 또는 종료로 바뀌며, 다른 방법으로 실행한 게임도 알아봅니다.
- **게임 파일**: 설치된 클라이언트를 찾고, 공식 서버에서 게임을 설치·업데이트·사전 다운로드·복구합니다.
- **[HNAUnlocker](https://github.com/Schrodingers-Neko/HNAUnlocker)**(프레임 레이트, 시야각, 캐릭터 페이드 방지): 공식 릴리스를 설치·업데이트·제거하고, HNAUnlocker로 게임을 실행하거나 실행 중인 게임에 연결하며, 설정 변경은 바로 적용됩니다. 처음 한 번 위험 안내를 확인한 뒤에만 사용됩니다.
- **Miyoushe / HoYoLAB 로그인**(QR 코드, SMS 인증 코드, 비밀번호)과 계정에 있는 miHoYo 게임의 자동 **일일 출석**(쁘띠플래닛 포함). 「붕괴: 인연정령」은 출석 이벤트가 열리면 추가됩니다.
- 일일 초기화는 게임 서버를 따릅니다(서버 시간 4:00, 내 PC 시간으로 표시).
- 예약 실행, 워크플로우 편집(클릭 / 문자 인식 / 대기 단계를 직접 구성), 알림 푸시, 데스크톱 분신, 스크린샷 단축키와 스크린샷 갤러리, March7thAssistant에서 이어받은 스크린샷 / 문자 인식 도구.
- 설정, 도움말, 설정 마법사는 5개 언어를 지원합니다(简体中文, 繁體中文, English, 日本語, 한국어).

## 다운로드와 사용

1. [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases)에서 `NanafeyAssistant_full.zip`(또는 `.7z`)을 내려받아 폴더에 압축을 풉니다.
2. `Nanafey Launcher.exe`를 실행합니다. 자동 시작, 예약 실행, 자동 업데이트가 이 파일을 기준으로 동작하므로 폴더 안의 다른 exe를 직접 열지 마세요.

- 관리자 권한을 요청합니다. HNAUnlocker에 필요합니다.
- 프로그램에 아직 코드 서명이 없어서 처음 실행할 때 Windows가 "Windows의 PC 보호"를 표시할 수 있습니다. 위의 Releases 페이지에서 받은 파일인지 확인한 뒤 "추가 정보" → "실행"을 누르세요.
- 지금까지 나온 버전은 모두 프리릴리스입니다. 이후 프리릴리스를 자동으로 받으려면 「설정 → 업데이트 → 업데이트 소스」 오른쪽에서 「프리릴리스」를 고르세요.
- 사용 방법과 자주 묻는 질문은 프로그램의 「도움말」 페이지에 있습니다.

## 계획

마일스톤은 [PLAN.md](PLAN.md)(영어)를 참고하세요. 요약:

- **계정 전환**: 저장된 게임 로그인 사이를 전환(계정을 확실히 구별할 방법을 찾은 뒤).
- **게임 데이터**: Miyoushe / HoYoLAB가 이 게임을 지원하면 실시간 메모, 데이터 센터, 뽑기 기록, 리딤 코드를 추가.
- **자동화 작업**: 게임 정식 출시 후 추가.

포크 원본에서 제거한 것: 「붕괴: 스타레일」의 모든 작업과 도구, 클라우드 게임, Android(ADB) 백엔드, Epic 실행, Docker, Android 앱.

## 소스에서 실행

개발과 테스트용입니다. Windows, Python 3.12–3.14, [uv](https://docs.astral.sh/uv/)가 필요합니다.

```powershell
uv sync --group dev
uv run python app.py          # GUI(관리자 권한을 요청합니다)
uv run pytest tests/          # 테스트
```

개발에 참여하려면 먼저 [CONTRIBUTING.md](CONTRIBUTING.md)를, 번역은 [I18N.md](I18N.md)를 읽어 주세요(둘 다 중국어).

## 라이선스와 크레딧

GPL-3.0. moesnow와 기여자들의 March7thAssistant를 기반으로 합니다. 모든 업스트림 프로젝트와 라이선스는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다.

비공식 도구이며 miHoYo / HoYoverse와 관계가 없습니다. 게임 프로세스를 수정하거나 게임을 자동으로 조작하면 게임 이용 약관을 위반할 수 있고 계정이 위험해질 수 있습니다.
