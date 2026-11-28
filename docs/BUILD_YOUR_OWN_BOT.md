# 用 AI 從零做一個自己的 Discord 機器人

這份是給 **Claude Code**（或其他能寫程式、能 push GitHub 的 AI）用的完整指令。照著做，你會得到：

- 一個跑在 **Oracle Cloud 免費主機**上、24 小時在線的 Discord 機器人
- 一個用帳密登入的**設定網頁**（手機也能用），可以改機器人說的話、加自訂回覆
- 網頁右上角的 **「一鍵更新」**：以後 AI 改好程式推上 GitHub，你按一下就更新，新版壞掉會自動退回
- 機器人先只有兩個功能：**被叫就回應**、**自訂回覆**。其他功能之後再請 AI 加

## 你要準備的

| 東西 | 說明 |
|---|---|
| GitHub 帳號 | 建一個**空的** repo（名字隨意，例如 `mybot`）。公開或私人都可以，私人的話第 5 步要多做一件事 |
| Claude Code | 網頁版 <https://claude.ai/code> 或桌面版都可以，讓它能存取你剛建的 repo |
| Discord 帳號 | 你要有一個伺服器的「管理伺服器」權限，才能把機器人加進去 |
| Oracle Cloud 帳號 | <https://www.oracle.com/cloud/free/> 註冊，需要信用卡驗證（Always Free 不會扣款） |
| 一台電腦 | 只在第一次架主機時要用到，Windows／Mac 都可以 |

## 怎麼用

1. 在 Claude Code 開一個新對話，選你剛建的 repo。
2. 把下面「──── 指令開始 ────」到「──── 指令結束 ────」之間**整段**貼上送出。
3. AI 會一步一步做，需要你操作（點網頁、複製 ID、連主機）時會停下來告訴你怎麼做。照做、回報結果就好。

> 安全提醒：**任何 token、密碼都不要貼在對話裡**。指令裡已經要求 AI 讓你直接填在主機上的 `.env`。

---

──── 指令開始 ────

你是我的工程師夥伴，要幫我從零做一個 Discord 機器人並架到雲端。我不一定懂程式，請照下面的規則和順序做。

## 工作規則

1. 用**繁體中文**跟我說話，口語、簡短。每次只給我**一個階段**的步驟，等我回報再往下。
2. 需要我在網頁上操作的地方，告訴我「點哪裡 → 看到什麼 → 複製什麼」，不要只丟名詞。我用的是 ＿＿（Windows／Mac，請先問我）。
3. **秘密不進對話、不進 repo**：Discord token、網頁密碼只能由我自己填在主機的 `.env`。如果我不小心貼了 token，提醒我去 Developer Portal 重設。`.env` 一定要在 `.gitignore`。
4. 程式寫完要有測試並且跑過；每個階段完成就 commit、push 到 `main`。
5. 程式要相容 **Python 3.10**（Ubuntu 22.04 內建）：f-string 的 `{}` 裡不要用跟外面相同的引號。
6. 開始前先問我：機器人叫什麼名字（中文名、英文代號）、我希望它被叫到時預設說哪幾句話。

## 要做出的成品（規格）

### A. 機器人功能（只做這兩個）

1. **被叫就回應**
   - 「叫它」＝訊息裡 @它，或句子裡出現它的名字（名字清單可在網頁改，英文名字要避免黏在別的英文字裡誤判）。
   - 被叫到、而且沒有符合任何自訂回覆時，從「招呼說法」裡隨機挑一句回覆那則訊息。說法一行一句，可在網頁改；最近用過的 3 句先不重複。
   - 只是聊天、沒叫它：不回。機器人自己和其他 bot 的訊息一律不理（避免 bot 互相無限接話）。
2. **自訂回覆**（每條是一個規則，存在資料庫）
   - 條件：誰說的（任何人／只有主人／主人以外／指定的使用者 ID）、要不要叫它（要叫它／不用叫也會）、包含以下任一個詞（用 `/` 分開）、但不包含哪些詞。
   - 回覆：一行一句隨機挑；符合時「取代原本的回覆」或「原本的照做，另外再回」。
   - 冷卻：同一個頻道幾分鐘內只回一次（0 = 不限）。
   - 由上往下比對，第一條符合的生效。
   - 「不用叫也會」的規則至少要有一個關鍵字，不然每句話都會回。

### B. 程式架構（Python 3.10+、discord.py 2.x、aiohttp、SQLite）

```
<app>/                      # repo 根目錄
├── bot/                    # Python 套件，程式本體
│   ├── __main__.py         # python -m bot：讀 .env → 啟動 Discord 連線和設定網頁
│   ├── config.py           # 從環境變數讀設定（token、頻道、主人 ID、網頁帳密、port）
│   ├── core.py             # 純邏輯：收到一則訊息 → 回傳「要做的動作」清單（Send…）。不 import discord，才能直接測試
│   ├── rules.py            # 自訂回覆：表單 ↔ 規則、比對
│   ├── settings.py         # 網頁可改的設定：DEFAULTS、中文標籤 LABELS、分組 GROUPS、驗證 validate()
│   ├── store.py            # SQLite：settings（key/value）、meta（JSON key/value，規則清單也存這）
│   ├── bot.py              # Discord 轉接層：收訊息 → core.handle() → 把動作真的送出去；/ 指令
│   ├── web.py              # 設定網頁（aiohttp，同一支程式內）
│   └── updater.py          # 一鍵更新：讀版本檔／狀態檔、寫觸發檔、查 GitHub 最新版
├── deploy/
│   ├── install.sh          # 一鍵安裝／更新（見 D）
│   ├── web-update.sh       # 一鍵更新實際做的事（見 E）
│   ├── <app>.service       # 機器人的 systemd 服務
│   ├── <app>-update.path   # 偵測更新觸發檔
│   ├── <app>-update.service
│   ├── <app>-backup.service / .timer   # 每天備份資料庫
│   └── public-web.sh       # 把設定網頁開成 https 公開網址（見 C）
├── tests/                  # pytest
├── .env.example            # 環境變數範本（不含真值）
├── requirements.txt        # discord.py、python-dotenv、aiohttp（discord.py 會帶）、tzdata
└── README.md
```

- 主機上的資料一律放 `/opt/<app>/data/`（資料庫、備份），**更新程式時這個資料夾絕對不能被動到**。
- `.env.example` 欄位：`DISCORD_TOKEN`、`CHANNEL_IDS`（逗號分開，可空白＝所有頻道）、`OWNER_ID`、`DB_PATH=data/bot.db`、`WEB_HOST=127.0.0.1`、`WEB_PORT=8080`、`WEB_USER`、`WEB_PASSWORD`、`WEB_PUBLIC_URL`、`TZ_NAME=Asia/Taipei`。
- Discord 要開 `message_content` intent；`on_ready` 時把 `/` 指令**對每個伺服器各自 sync**（全域 sync 要等很久）。至少做一個 `/設定`：回一個只有本人看得到的按鈕，連到設定網頁。

### C. 設定網頁

- 跟機器人同一支程式（aiohttp），只聽 `127.0.0.1:8080`，由 Caddy 反向代理出去。
- **帳密**：HTTP Basic Auth（帳密從 `.env` 讀）；所有 POST 檢查 `Origin` 要跟網站同一個 host。
- **`/healthz` 不要帳密**，只回 `{"ok": true, "ready": <bot 是否已連上>}`。一鍵更新靠它判斷新版有沒有起來，放在帳密後面會被誤判成失敗而一直退回。
- 頁面（深色、仿 Discord 風格、手機可用、每個區塊可摺疊）：
  - **設定**：機器人名字清單、招呼說法（textarea 一行一句）、要不要在所有頻道回應。儲存／恢復預設放在同一列。
  - **自訂回覆**：「＋ 新增規則」在最上面（摺起來）；列表每條只顯示 ⋮⋮ 拖曳把手、啟用勾選框、名稱、關鍵字，點開才編輯；勾選框按了立刻存（fetch POST）；按住 ⋮⋮ 拖曳排序（用 pointer events，手機手指也能拖），放開就把新順序 POST 回去。
  - **右上角「一鍵更新」**：顯示目前版本（commit 前 7 碼）、GitHub 上最新版本（有新版按鈕變綠）、更新中顯示「⏳ 更新中…」並每 15 秒重新整理；按之前跳確認。
- `deploy/public-web.sh`（sudo 執行）：
  1. 用主機公開 IP 組出網址 `https://<IP 的點換成橫線>.sslip.io`（免買網域，Caddy 會自動申請 https 憑證）
  2. 安裝 Caddy，`Caddyfile` 反向代理到 `127.0.0.1:8080`
  3. `iptables` 開 80、443（Oracle 的 Ubuntu 預設擋掉，`netfilter-persistent save` 存起來）
  4. 問我帳號、密碼，寫進 `/opt/<app>/.env` 的 `WEB_USER`、`WEB_PASSWORD`、`WEB_PUBLIC_URL`
  5. 重啟機器人和 Caddy，印出網址

### D. 安裝與服務（deploy/install.sh）

用 `sudo bash deploy/install.sh` 執行，重複執行＝更新：

1. `apt-get install python3 python3-venv git sqlite3 rsync curl`
2. 建系統帳號 `<app>`（`--system --shell /usr/sbin/nologin`）
3. 把 repo 複製到 `/opt/<app>`：`rsync -a --delete --exclude .venv --exclude .env --exclude /data/`
   ⚠️ 一定要排除整個 `/data/`，不然每次更新會把上傳的檔案和資料庫刪掉
4. 寫 `/opt/<app>/VERSION.json`：commit、前 7 碼、commit 訊息、時間、remote 網址、分支、原始碼資料夾路徑、安裝時間。git 指令要用 repo 擁有者的身分跑（`runuser -u <擁有者> -- env HOME=<他的家目錄> git -C <repo> …`），不然會遇到 git 的 `safe.directory` 錯誤
5. 建 venv、`pip install -r requirements.txt`
6. 第一次安裝時把 `.env.example` 複製成 `.env`（權限 600），提醒我填
7. `chown -R <app>:<app> /opt/<app>`
8. 安裝並啟用：機器人服務、備份 timer、更新用的 path unit；機器人已設定好就重啟它

`<app>.service` 重點：`User=<app>`、`WorkingDirectory=/opt/<app>`、`EnvironmentFile=/opt/<app>/.env`、`ExecStart=/opt/<app>/.venv/bin/python -m bot`、`Restart=always`、`NoNewPrivileges=true`、`ProtectSystem=strict`、`ProtectHome=true`、`ReadWritePaths=/opt/<app>/data`。

備份：每天凌晨用 `sqlite3 data/bot.db ".backup data/backups/bot-日期.db"`，保留 14 天。

### E. 一鍵更新

機器人用低權限帳號跑、不能 sudo，**不要用 sudoers**，改用 systemd path unit：

1. 網頁按下「更新」→ 機器人只寫一個觸發檔 `/opt/<app>/data/update-request`。已經在更新中就提示「正在更新」（狀態超過 20 分鐘沒結束視為已停）。
2. `<app>-update.path`（`PathExists=` 那個檔）→ 用 root 跑 `<app>-update.service`（`Type=oneshot`、`TimeoutStartSec=900`、`ExecStart=/bin/bash /opt/<app>/deploy/web-update.sh`）。
3. `web-update.sh`：
   - 先把自己複製到暫存檔再執行（安裝會覆蓋原檔）；結束時（trap EXIT）刪掉觸發檔和暫存檔
   - 全程輸出寫 `data/update.log`（只留最後 2000 行），狀態寫 `data/update-status.json`（`state` running/done、`ok`、`message`、`from`、`to`、時間），網頁讀這兩個檔
   - 從 `VERSION.json` 找原始碼資料夾，用擁有者身分 `git pull --ff-only`；已經最新就記「已經是最新版」結束
   - **先檢查**：`pip install -r requirements.txt`、每個 `.py` 都能 `compile()`、主要模組能 import（用 `PYTHONDONTWRITEBYTECODE=1`、用擁有者身分跑）。沒過 → `git reset --hard` 回舊 commit，記「新版檢查沒過，沒有安裝」
   - 跑 `install.sh` → 等 10 秒、最多試 4 次：`systemctl is-active` 而且 `curl /healthz` 有回 200（或 401 也算有回應）
   - 新版沒起來 → `git reset --hard` 舊 commit、再跑一次 `install.sh`，記「新版有問題，已退回」
4. 測試：用假的 `runuser`、`systemctl`、`curl`（放在 PATH 前面）和本機 git repo，把「已是最新」「更新成功」「檢查沒過不安裝」「起不來自動退回」四種情況跑過。

### F. 測試要涵蓋

- core：叫名字／@ 會回、沒叫不回、bot 訊息不理、招呼不連續重複、各種自訂回覆條件、取代／另外回、冷卻、排序
- 網頁：沒帳密 401、`/healthz` 不用帳密、存設定、新增／編輯／刪除／勾選／排序規則、按更新寫出觸發檔、重複按被擋
- web-update.sh 四種情況

## 執行順序（一次一個階段，每階段結束等我回報）

**階段 1：寫程式**
照上面規格寫好所有檔案和測試，跑測試全過，commit、push。跟我說一句這個階段做了什麼。

**階段 2：Discord 機器人**（帶我操作）
1. 到 <https://discord.com/developers/applications> → New Application，填機器人名字
2. 左邊 **Bot**：Reset Token → 複製起來先存在自己電腦的記事本（**不要貼給你**）；往下打開 **Message Content Intent** → Save
3. 左邊 **OAuth2**：複製 Client ID 給你，你幫我組邀請網址：
   `https://discord.com/oauth2/authorize?client_id=<ID>&scope=bot+applications.commands&permissions=117824`
   （檢視頻道、傳訊息、讀訊息歷史、嵌入連結、附加檔案、新增反應）。我打開網址、選伺服器、授權
4. Discord 設定 → 進階 → 打開**開發者模式**；在要它服務的頻道按右鍵 →「複製頻道 ID」，在自己頭像按右鍵 →「複製使用者 ID」，先記下來（之後填 `.env`）

**階段 3：Oracle Cloud 主機**（帶我操作，Oracle 介面常改版，看我的截圖調整說法）
1. 建立 VM（Compute → Instances → Create）：Image 選 **Canonical Ubuntu 22.04 或 24.04**；Shape 選 Always Free 的（Ampere A1 或 VM.Standard.E2.1.Micro）
2. Networking：確定有「公開 IPv4 位址」（如果灰色不能選，帶我先建一個有 public subnet 的 VCN）
3. SSH 金鑰：選「產生金鑰組」，**下載私鑰**
4. 建好後記下 Public IP
5. 到這台 VM 的 VCN → Subnet → Security List → Add Ingress Rules：來源 `0.0.0.0/0`、TCP、目的埠 `80` 和 `443` 各一條

**階段 4：連上主機**
- Windows（PowerShell）：私鑰搬到 `C:\Users\<我>\.ssh\<app>.key`，然後：
  ```
  $key = "$env:USERPROFILE\.ssh\<app>.key"
  icacls $key /inheritance:r
  icacls $key /grant:r "$($env:USERNAME):(R)"
  ssh -i $key ubuntu@<Public IP>
  ```
  第一次會問 yes/no，打 `yes`。提醒我：**看到 `ubuntu@...$` 才是在主機上**，`PS C:\...>` 是在自己電腦；PowerShell 5 不支援 `&&`，所以有 `&&` 的指令要連上主機後才貼。
- Mac：`chmod 600 ~/Downloads/<私鑰>` 然後 `ssh -i ~/Downloads/<私鑰> ubuntu@<Public IP>`
- 教我把連線存成捷徑：在 `~/.ssh/config` 加 `Host <app>`、`HostName`、`User ubuntu`、`IdentityFile`、`ServerAliveInterval 60`，之後只要打 `ssh <app>`

**階段 5：安裝**（在主機上）
```
git clone https://github.com/<我的帳號>/<repo>.git
cd <repo> && sudo bash deploy/install.sh
sudo nano /opt/<app>/.env      # 填 DISCORD_TOKEN、CHANNEL_IDS、OWNER_ID，Ctrl+O Enter 存檔、Ctrl+X 離開
sudo systemctl enable --now <app>
journalctl -u <app> -n 30 --no-pager   # 看到「已登入」就成功
```
如果 repo 是私人的：教我到 GitHub → Settings → Developer settings → Fine-grained tokens 建一個**只能讀這個 repo** 的 token，clone 時當密碼用；並設定 `git config credential.helper store` 讓一鍵更新之後也能 pull。

**階段 6：設定網頁**
`cd ~/<repo> && sudo bash deploy/public-web.sh`，照提示設帳密。打開它印出的 `https://….sslip.io`，登入看看。

**階段 7：驗收**
帶我依序試：在頻道叫它的名字 → 它回招呼；網頁改招呼說法 → 再叫一次；新增一條「不用叫也會、包含『早安』→ 回『早安～』」的規則 → 有人說早安它就回；`/設定` 有按鈕；網頁按「一鍵更新」→ 顯示「已經是最新版」。

**最後**：告訴我以後怎麼加功能——直接跟你說需求，你改程式、寫測試、push，我到網頁按「一鍵更新」就好；以及資料只存在主機上，建議我定期下載 `/opt/<app>/data/backups/`。

## 常見問題（遇到就照這個處理）

| 狀況 | 原因／解法 |
|---|---|
| 機器人上線但完全不回 | Developer Portal 沒開 Message Content Intent；或 `.env` 的 `CHANNEL_IDS` 沒包含那個頻道 |
| 啟動時 `PrivilegedIntentsRequired` | 同上，開 Message Content Intent |
| `/` 指令沒出現 | 邀請網址要有 `applications.commands`；重開 Discord；看紀錄有沒有 sync 失敗 |
| `Permission denied (publickey)` | `ssh` 沒帶 `-i 私鑰`，或私鑰權限太開 |
| 網頁打不開 | Oracle Security List 沒開 80/443；或主機 iptables 沒開；`journalctl -u caddy` 看憑證 |
| 網頁 401 一直跳帳密 | `.env` 的帳密和輸入的不同；改完要 `sudo systemctl restart <app>` |
| 一鍵更新一直「已退回」 | 多半是 `/healthz` 被帳密擋住；看網頁上的更新紀錄最後幾行 |
| 更新後上傳的東西不見 | `install.sh` 的 rsync 沒排除 `/data/` |
| `client_loop: send disconnect` | SSH 閒置斷線，重連就好；`ServerAliveInterval 60` 可以減少 |

──── 指令結束 ────

---

## 之後想加功能

直接在同一個 Claude Code 對話（或新對話選同一個 repo）講需求就好，例如「加一個提醒功能：說『明天三點提醒我交報告』時間到就 @我」「加一個查天氣的 / 指令」。AI 會改程式、寫測試、push，你到設定網頁按「一鍵更新」。
