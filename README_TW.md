# Nanafey Assistant

[简体中文](./README.md) | **繁體中文** | [English](./README_EN.md) | [日本語](./README_JA.md) | [한국어](./README_KR.md)

> 本文件由簡體中文版經 OpenCC 簡繁轉換產生；內容如有差異，請以簡體中文版為準。

<p align="center"><img src="tools/logo/Nanafey.svg" width="128" height="128" alt="Nanafey Assistant"></p>

《崩壞：因緣精靈》的 Windows 啟動器與自動化助手。

> 早期開發中。Nanafey Assistant 分叉自 [March7thAssistant](https://github.com/moesnow/March7thAssistant)，正在為《崩壞：因緣精靈》重新打造。遊戲內的自動化任務會在遊戲正式上線後加入。

## 現在可以使用

- **主頁**：參考 FufuLauncher 的風格，顯示遊戲官方背景（也可以換成自己的圖片、輪播或影片）、橫幅和公告。主頁按鈕跟隨遊戲狀態：安裝、更新、啟動或結束遊戲；用其他方式開啟的遊戲也能識別。
- **遊戲檔案**：找到已安裝的客戶端，從官方伺服器安裝、更新、預下載和修復遊戲。
- **[HNAUnlocker](https://github.com/Schrodingers-Neko/HNAUnlocker)**（幀率、視場角、反虛化）：安裝、更新和解除安裝官方釋出版，通過它啟動遊戲或附加到正在執行的遊戲，修改設定後立即生效。第一次使用前需要你確認一次風險說明。
- **米遊社 / HoYoLAB 登入**（掃碼、簡訊驗證碼、密碼），並為賬號下的米哈遊遊戲自動**每日簽到**，包括星布谷地。《崩壞：因緣精靈》開放簽到活動後也會加入。
- 每日刷新跟隨遊戲伺服器（伺服器時間 4:00，按你電腦的時間顯示）。
- 定時執行、流程編排（自己搭建點選 / 文字識別 / 等待步驟）、訊息推送、桌面分身、截圖快捷鍵和截圖庫，以及繼承自 March7thAssistant 的截圖 / 文字識別工具。
- 設定、幫助和設定嚮導支援五種語言（簡體中文、繁體中文、English、日本語、한국어）。

## 下載和使用

1. 從 [Releases](https://github.com/Schrodingers-Neko/NanafeyAssistant/releases) 下載 `NanafeyAssistant_full.zip`（或 `.7z`），解壓到一個資料夾。
2. 執行 `Nanafey Launcher.exe`。開機自啟、定時執行和自動更新都依靠它，請不要直接開啟資料夾裡的其他 exe。

- 程式會請求管理員許可權，HNAUnlocker 需要它。
- 程式暫未進行程式碼簽名，第一次執行時 Windows 可能提示「Windows 已保護您的電腦」。確認檔案來自上面的 Releases 頁面後，點選「其他資訊」→「仍要執行」。
- 目前釋出的都是預覽版。想自動收到之後的預覽版，在「設定 → 更新 → 更新來源」右側選擇「預覽版」。
- 使用方法和常見問題都在程式的「幫助」頁面。

## 計劃

里程碑見 [PLAN.md](PLAN.md)（英文）。簡單來說：

- **賬號切換**：在儲存的遊戲登入之間切換（需要先找到可靠區分賬號的方法）。
- **遊戲資料**：等米遊社 / HoYoLAB 支援本遊戲後，加入即時便箋、資料中心、抽卡記錄和兌換碼。
- **自動化任務**：遊戲正式上線後加入。

已從分叉中移除：《崩壞：星穹鐵道》的全部任務和工具、雲遊戲、安卓（ADB）後端、Epic 啟動、Docker 和安卓應用。

## 從原始碼執行

僅用於開發和測試。需要 Windows、Python 3.12–3.14 和 [uv](https://docs.astral.sh/uv/)。

```powershell
uv sync --group dev
uv run python app.py          # 圖形介面（會請求管理員許可權）
uv run pytest tests/          # 測試
```

參與開發請先閱讀 [CONTRIBUTING.md](CONTRIBUTING.md)，翻譯相關的約定見 [I18N.md](I18N.md)。

## 許可與致謝

GPL-3.0。基於 moesnow 及貢獻者的 March7thAssistant；所有上游專案及其許可見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

非官方工具，與米哈遊 / HoYoverse 無關。修改遊戲程序或自動操作遊戲可能違反遊戲的服務條款，並給你的賬號帶來風險。
