# 🤖 Discord 多功能機器人 (Music + Werewolf + AI)

![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python&logoColor=white)
![Discord.py](https://img.shields.io/badge/Discord.py-2.7.1-5865F2?logo=discord&logoColor=white)
![Gemini AI](https://img.shields.io/badge/AI-Gemini%201.5%20Flash-4285F4?logo=google&logoColor=white)

這是一個基於 `discord.py` 開發的模組化 Discord 機器人，整合了 **音樂播放**、**狼人殺遊戲** 以及 **Google Gemini AI 對話** 功能。旨在為伺服器提供全方位的娛樂體驗。

---

## ✨ 主要功能

### 🎵 音樂系統 (Music)
支援從 YouTube 播放音樂，具備播放器面板、封面與進度條、按鈕控制、指定時間播放、佇列管理與多種循環模式。

| 指令 | 說明 | 範例 |
| :--- | :--- | :--- |
| `/play <關鍵字/網址>` | 搜尋並播放音樂 | `/play Never Gonna Give You Up` |
| `/play_at <時間> <關鍵字/網址>` | 從指定時間開始播放 | `/play_at 1:30 Never Gonna Give You Up` |
| `/seek <時間>` | 跳轉目前歌曲；也可按播放器的「跳轉」 | `/seek 1:30` |
| `!pause` / `!resume` | 暫停 / 恢復播放 | |
| `!skip` | 跳過目前歌曲 | |
| `!stop` | 停止播放並清空佇列 | |
| `!queue` | 查看目前的播放清單 | |
| `!loop` | 切換循環模式 | 關閉 ➡ 單曲 ➡ 佇列 |

### 🐺 狼人殺 (Werewolf)
內建互動式按鈕介面的狼人殺遊戲，全自動化主持流程，無需人工上帝。

* **大廳系統**：使用 `/ww_create` 建立圖形化大廳，提供人數進度、陣容預覽與 **23 套正式 12 人板型**。
* **身分分配**：
    * 🐺 **狼人陣營**：狼人、狼王、狼美人、覺醒石像鬼、覺醒白狼王等
    * 🔮 **神職陣營**：預言家、女巫、獵人、奇跡商人、覺醒守衛、覺醒攝夢人等
    * 🌾 **村民／第三方**：平民、覺醒孤獨少女等
* **全按鈕操作**：
    * 🌑 **夜晚**：狼人透過按鈕討論戰術與殺人；神職透過下拉選單發動技能 (查驗、救藥/毒藥、給予技能)。
    * ☀️ **白天**：公開頻道討論，使用按鈕介面進行投票，支援平票處理與遺言/開槍環節。
    * 🏆 **復盤系統**：遊戲結束後自動顯示復盤介面，可查看 **遊戲總覽**、**身分揭曉** 以及 **每一回合的詳細過程**。
* **自動判定**：系統即時判斷陣營勝利條件。
* **板型百科與戰況卡**：使用 `/ww_rules` 查看配置與技能，使用 `/ww_status` 查看目前階段、回合與存活名單。
* **完整主線覺醒系列**：收錄截至 2026 年 7 月已正式上線的 10 套覺醒板型與 12 個覺醒角色；未上線角色不會提前加入。

### 未來更新

* **遊戲優化** : 狼人殺警徽制。
* **多語言系統** : 未來會加入多語言系統請耐心等候。
## 若對狼人殺系統有興趣，可以協助貢獻開發或聯絡狐狸鬆餅ovo


### 🧠 AI 對話 (Chat)
整合 Google Gemini API，讓機器人擁有智慧對話能力。

* **Tag 即回**：在任何頻道 `@機器人` 並輸入文字，即可觸發回應。
* **智慧模型**：採用 **Google Gemini 2.5 Flash** 模型，反應快速且支援繁體中文語意理解。

---

## 🛠️ 安裝與執行

### 1. 環境需求
* [Python 3.11](https://www.python.org/) 或以上
* **FFmpeg** (由系統環境變數呼叫，用於音樂播放)

### 2. 安裝依賴套件
請確保目錄下有 `requirements.txt`，然後執行：
### 🛠️ 安裝與執行

```bash
├── main.py              # 主程式 (負責載入 Cogs 與啟動)
├── requirements.txt     # 套件清單
├── .env                 # 環境變數 (請勿上傳到 GitHub)
└── cogs/                # 功能模組資料夾
    ├── music.py         # 音樂功能
    ├── werewolf_bot.py  # 狼人殺主程式
    ├── werewolf_system/ # 狼人殺核心系統 (遊戲邏輯/身分/技能/UI)
    ├── chat.py          # AI 對話功能
    ├── custom_help.py   # 自定義 Help 指令
    └── General.py       # 一般指令 (Ping, Info 等)
```

```bash
 python -m pip install -r requirements.txt
```

### 3. 設定環境變數
先複製 `.env.example` 為 `.env`，再填入新的環境變數。`.env` 不可提交到 Git 或打包進 Docker image：
```bash
# Discord 機器人 Token (從 Discord Developer Portal 取得)
DISCORD_BOT_TOKEN=你的_Discord_Bot_Token

# Google Gemini API Key (從 Google AI Studio 取得)
GEMINI_API_KEY=你的_Gemini_API_Key

# YouTube 出現「請登入以確認不是機器人」時使用。
# auto 會在 Windows 偵測本機瀏覽器；Firefox 通常最穩定。
YTDLP_COOKIES_FROM_BROWSER=auto

# 伺服器或 Docker 建議改用放在專案外的 Netscape cookies.txt。
# 設定此值時會優先於瀏覽器 cookie。
YTDLP_COOKIE_FILE=

# Railway 可把 Netscape cookies.txt 做 Base64 後存為 Secret。
YTDLP_COOKIES_B64=

# auto 使用驗證元件與 yt-dlp 最新預設播放器；無 JS runtime 才用低資源模式。
YTDLP_LOW_RESOURCE=auto

# 只有出口 IP 被限制時才需要；請使用自己的 HTTP/HTTPS/SOCKS 代理。
# 解析與音訊下載均走同一代理，含密碼的網址只存入主機 Secret。
YTDLP_PROXY=

# 選填；Railway 未設定時會自動使用 --max-old-space-size=64。
YTDLP_DENO_V8_FLAGS=

# 選填；Railway 未設定時會自動使用 --max-old-space-size=192。
YTDLP_NODE_OPTIONS=
```

### Railway Free：部署與驗證

在機器人服務的根目錄使用本專案的 `Dockerfile`（不要把根目錄設成 `cogs/`），保留現有 Variables；
不需新增服務，也不用更換 Cookie。部署來源要包含全部 Cogs、`sounds/`、`tools/check_startup.py`；
若用 GitHub 自動部署，本機未提交的功能不會包含在內。若有 Rust Wipe 訂閱，
請使用已掛載的持久磁碟路徑作為 `RUST_STATE_DB`，避免換版時遺失訂閱。

映像在建置階段編譯 YouTube 驗證元件，執行階段仍含 Node、Deno、FFmpeg、Opus 及音效檔。
AI 指令及 @ 提及共用 Gemini REST 連線；點歌時才載入 yt-dlp，不同公會的歌曲解析會排隊，
但已開始的播放、跳轉、語音控制不必等其他公會的搜尋完成（需重新解析的操作除外）。

部署前可在專案根目錄執行：

```sh
docker build -t discordbot-free .
docker run --rm --cpus=1 --memory=500m --memory-swap=500m discordbot-free python tools/check_startup.py
```

離線檢查會列出載入的 Cogs、前綴與斜線指令以及當時的程序記憶體，不需要 Token，也不會登入 Discord。
部署後在 Railway 的 Metrics 觀察閒置與點歌時的記憶體、CPU，在 Usage 觀察整月花費。
[Railway Free](https://docs.railway.com/pricing/free-plan) 有每月用量額度；
Discord 長連線通常會使服務保持喚醒，因此能成功部署不等於一定能免費在線一整個月。

### 4. 執行機器人
```bash
python main.py
```

### YouTube 登入驗證與部署

Docker 會安裝固定版本的 yt-dlp、EJS 與 BgUtils 驗證元件，並建置 Node.js 的
`generate_once.js`。公開影片先嘗試匿名 PO Token；需要登入時再讀取 Cookie，
並保留同一登入資料切換驗證播放器與 yt-dlp 預設播放器。
解析完成後會先檢查實際音訊連結；若 CDN 回傳 403，會先嘗試登入備援，
避免歌曲資料正常卻在進入語音頻道後立刻播放失敗。
一般音訊沿用解析完成的網址，以 1 MiB HTTP Range 分段餵給 FFmpeg，
避免 CDN 接受小範圍驗證、卻拒絕一般或過大下載的 403；不會整首載入記憶體。
跳轉時會略過目標時間前的資料，因此長影片的跳轉可能比直接連線稍慢。

只有 YouTube 明確回報 Cookie 已過期或被輪替，機器人才要求更新
`YTDLP_COOKIES_B64`。若只出現「Sign in to confirm you're not a bot」，
不能據此斷定 Cookie 已過期；請比較同一影片在本機與部署主機的結果。
若本機可播放、部署主機失敗，請檢查出口 IP，必要時設定自己的 `YTDLP_PROXY`。
代理模式由 yt-dlp 下載音訊再交給 FFmpeg，避免解析和播放使用不同 IP。

匯出 Cookie 時，依 [yt-dlp 官方步驟](https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies)
使用獨立的無痕登入工作階段，在同一分頁開啟 YouTube `robots.txt` 後匯出，
再關閉該無痕視窗，避免瀏覽器持續輪替已匯出的登入資料。

可在實際部署主機執行 `python -m cogs.music_tools <YouTube網址>`：
診斷會測試解析與首批音訊，僅輸出版本、錯誤類型及音訊狀態，
不輸出 Cookie、代理密碼或簽名音訊網址。

---


## 📚 文件
* [Discord.py 官方文件](https://discordpy.readthedocs.io/)
* [Google Gemini API 文件](https://cloud.google.com/ai-platform/gemini)

### Owner / 開發者指令

* 本機器人包含少量僅供 bot 擁有者使用的開發與維護指令（例如遊戲強制結束、重載配置、同步指令樹等）。
* 這些指令只會影響狼人殺遊戲本身的狀態，不會進行伺服器層級的管理操作（如 ban/kick）。


### 版權 / License

本專案以 **AGPL-3.0** 授權。

這代表：
* 任何人可以自由使用、修改、部署本專案的程式碼。
* 若以本專案為基礎進行修改，並將其部署為公開可連線使用的服務（例如 Discord Bot 伺服器），則必須公開其對應的原始碼。


### 額外須知
請注意，本專案中包含的以下檔案 **不在** 狐狸鬆餅的版權範圍內：
```bash
├── sounds/
    ├── night.mp3
```
該檔案僅供測試或展示用途，**請使用者務必自行更換為合法授權的音效檔案**，以免侵犯第三方權利。
