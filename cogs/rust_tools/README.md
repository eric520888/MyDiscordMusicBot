# Discord Bot 的 Rust 功能

啟動 Bot 後，從 `/help` 選擇 **Rust**，或輸入 `/rust` 叫出子指令。Bot 會在啟動時註冊指令。

| 可用功能 | 指令 | 資料來源與權限 |
| --- | --- | --- |
| 搜尋公開伺服器 | `/rust search name:Rustoria` | BattleMetrics 公開搜尋 |
| 線上人數、地圖、上次 Wipe、遊戲連線位址 | `/rust status server:<BattleMetrics ID 或網址>` | BattleMetrics 伺服器頁面 |
| Wipe 通知、取消與訂閱清單 | `/rust watch`、`/rust unwatch`、`/rust watches` | 需要 Discord 的「管理伺服器」權限 |
| 查看可用 Steam 配對 | `/rust plus profiles` | 指令回覆只有本人看得到，按配對設定的 Discord 權限列出 |
| 排隊人數、遊戲時間、日出日落 | `/rust plus status` | Rust+ 伺服器配對 |
| 隊友在線、死亡與座標 | `/rust plus team` | Rust+ 隊伍 |
| 下載伺服器底圖 | `/rust plus map` | Rust+ 地圖 JPG |
| 貨輪、直升機、上鎖箱、旅行商人 | `/rust plus events` | Rust+ 地圖事件座標 |
| 販賣機座標、庫存、售價 | `/rust plus vendors` | Rust+ 地圖標記，物品及貨幣以遊戲 ID 顯示 |
| 隊伍與部族聊天 | `/rust plus chat`、`/rust plus send` | 加上 `clan:true` 切換成部族。發言使用已配對的 Steam 帳號 |
| 智慧開關、警報、儲物箱、TC 維護 | `/rust plus device`、`/rust plus switch` | 需要遊戲內已配對的裝置 ID。庫存以遊戲物品 ID 顯示 |
| 自動轉送遊戲隊伍聊天與智慧警報 | 以下列環境變數指定私人頻道 | Rust+ 連線期間接收變化，斷線後自動重連 |
| 自架服 FPS、實體數、排隊與玩家延遲 | `/rust rcon info`、`/rust rcon players` | WebRCON 與指定 Discord 伺服器的管理員權限 |

## 公開伺服器與 Wipe

- Bot 啟動後即可查詢。若 API 要求授權，可在部署平台設定 `RUST_BATTLEMETRICS_TOKEN`。
- `/rust watch server:<ID 或網址> channel:#rust` 約每五分鐘檢查 BattleMetrics 的最近 Wipe 時間。訂閱會以當時的紀錄為基準，等資料來源記錄到更新的 Wipe 才通知。每個 Discord 伺服器最多 10 個訂閱。
- 訂閱寫入 SQLite，預設位置為 `secrets/rust-watches.sqlite3`。如果 Bot 部署在 Railway，可掛載 Volume 並設定 `RUST_STATE_DB=/data/rust-watches.sqlite3`，跨部署保留訂閱。讓同一個資料庫由一個 Bot 實例處理通知。

## Rust+ 配對

在 PC 版 Rust 加入支援 Rust+ 的伺服器，於遊戲選單發出伺服器配對通知。每個 Steam 帳號都要使用自己那次配對的 `playerId` 和 `playerToken`。操作智慧裝置時，也要在遊戲內配對該裝置並記下 `entityId`。社群工具的 [Rust+.py 配對說明](https://rplus.ollieee.xyz/getting-started/getting-player-details) 有列出配對通知和 Relay 憑證的欄位。Rust+ Protobuf 轉碼需要 `protobuf>=4.22`。

### 多帳號設定

把所有配對放進 `RUST_PLUS_PROFILES`。在 Railway 將 JSON 陣列貼進同名環境變數的值。本機可將陣列縮成一行，於與 `main.py` 同層的 `.env` 設定 `RUST_PLUS_PROFILES='[...]'`。每組設定代表一個 Steam 帳號在一個 Rust 伺服器上的配對。填好後重新啟動 Bot，再用 `/rust plus profiles` 和 `/rust plus status profile:main` 確認。

```json
[
  {
    "name": "main",
    "guild_id": "111111111111111111",
    "user_ids": ["222222222222222222"],
    "steam_id": "76561198000000001",
    "player_token": "-123456",
    "server_id": "01234567-89ab-cdef-0123-456789abcdef",
    "auth_token": "填入這組配對用的 Relay 憑證",
    "alert_channel_id": "333333333333333333",
    "alarms": {"123456": "正門"}
  },
  {
    "name": "alt",
    "guild_id": "111111111111111111",
    "user_ids": ["222222222222222222"],
    "steam_id": "76561198000000002",
    "player_token": "-234567",
    "url": "ws://rust.example.com:28082"
  }
]
```

| 需要設定的欄位 | 用法 |
| --- | --- |
| `name`、`guild_id` | 配對名稱在同一個 Discord 伺服器內需唯一，可用英數、連字號及底線，最長 32 字元 |
| `user_ids`、`role_ids` | 至少填一個 Discord 使用者 ID 或身分組 ID。只填自己的使用者 ID 就只有本人能查詢或操作該配對 |
| `steam_id`、`player_token` | 該 Steam 帳號從遊戲配對取得的 `playerId`、`playerToken` |
| `server_id`、`auth_token` 或 `url` | Facepunch Relay 填前兩項。伺服器仍支援直接連線時可改填 Companion WebSocket 的 `url`，自架服可用 `app.info` 查埠號 |
| `chat_channel_id`、`alert_channel_id`、`alarms` | 選填。每組可指定遊戲內隊伍聊天與警報要送到哪個 Discord 私人文字頻道。`alarms` 以實體 ID 對應顯示名稱，最多 10 個 |

有一組可用配對時，指令會自動使用它。有多組時，`profile` 選項只會列出你有權使用的配對。Rust+ 查詢結果只有執行指令的人看得到。自動轉送則由各配對指定的私人頻道決定誰看得到。這些頻道需對 `@everyone` 隱藏，且允許 Bot 查看與傳送訊息。

### 既有單帳號設定

`RUST_PLUS_PROFILES` 留空時，Bot 會使用下列單帳號設定，指令會把它顯示為 `default`。此模式可由指定 Discord 伺服器的管理員及 `RUST_PLUS_ROLE_ID` 身分組使用。改用多帳號時，請把要保留的舊配對也加到 JSON 陣列。

```dotenv
RUST_GUILD_ID=
RUST_PLUS_ROLE_ID=
RUST_PLUS_STEAM_ID=
RUST_PLUS_PLAYER_TOKEN=

# Facepunch Relay 模式
RUST_PLUS_SERVER_ID=
RUST_PLUS_AUTH_TOKEN=

# 直接連線模式，填實際 Companion TCP 位址
RUST_PLUS_URL=

# 選填，啟用遊戲隊伍聊天和智慧警報轉送
RUST_PLUS_CHAT_CHANNEL_ID=
RUST_PLUS_ALERT_CHANNEL_ID=
RUST_PLUS_ALARM_IDS=
```

`RUST_PLUS_ALARM_IDS` 的格式是 `entityId:名稱,entityId:名稱`，例如 `123456:正門,234567:後門`。重新啟動 Bot 後生效。配對憑證放在 `.env` 或部署平台的 Secrets。Relay 驗證失效時，更新對應配對的憑證再重新啟動 Bot。

## 自架伺服器 WebRCON

由 Rust 服主啟用 `+rcon.web 1` 並設定 `rcon.port`、`rcon.password`。在 Bot 端填入 `RUST_GUILD_ID`、`RUST_RCON_URL`、`RUST_RCON_PASSWORD`。URL 使用 `ws://主機:埠號` 或已開啟 TLS 的 `wss://主機:埠號`，密碼由 Bot 加入 WebSocket 路徑。自架遠端連線可用私人網路或 TLS。

| 額外可接入的功能 | 需要的條件 |
| --- | --- |
| CCTV | Rust+ 伺服器須啟用攝影機並提供影像解碼及渲染，這版待接入 |
| WebRCON 公告及管理操作 | 服主可另指定操作、授權角色和記錄方式，這版已提供兩個查詢指令 |
| 擊殺榜、玩家進出、經濟、白名單、特殊 Wipe 規則 | 由服主安裝 Oxide 或 Carbon 插件並決定事件來源，這版待接入 |

- [Facepunch Rust+ 功能](https://rust.facepunch.com/companion)
- [Facepunch Companion Server 設定](https://wiki.facepunch.com/rust/rust-companion-server)
- [Rust+ Protobuf 協定參考](https://github.com/olijeffers0n/rustplus/blob/master/rustplus.proto)
- [BattleMetrics 伺服器搜尋](https://www.battlemetrics.com/servers/rust)
- [Facepunch WebRCON](https://github.com/Facepunch/webrcon)
- [Facepunch 伺服器插件 Hooks](https://wiki.facepunch.com/rust/Hooks)
