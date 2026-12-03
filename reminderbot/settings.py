"""可以在設定網頁調整的項目與預設值。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .food import DEFAULT_LIBRARY, DEFAULT_QUESTIONS

DEFAULTS: dict = {
    # 功能開關
    "respond": True,                 # 總開關：關掉就完全不理人（不回話、不按表符、不發天氣）
    "persona": "assistant",          # assistant = 賈維斯那套；relay = 蔣寶（轉介）；gallery = 雪豹（被 @ 就發一張圖）
    # 叫它時講到關鍵字就改自己的暱稱：一行一組「關鍵字/關鍵字｜暱稱/暱稱」（多個暱稱隨機挑，寫「原名」就改回來）
    "nick_rules": "",
    "echo_enabled": False,           # 應聲蟲：「<叫它的名字>說…」就把後面的內容講一次
    "echo_mode": "replace",          # replace = 只應聲；add = 應聲之後其他功能照跑（自訂回覆、轉介…）
    "listen_bots": True,             # 另一個 bot（賈維斯／蔣寶）講的話也會觸發，只接一層
    "self_loop": 0,                  # 自己講的話也會觸發自己：最多連幾次，0 = 不會
    "feature_reminder": True,
    "feature_note": True,
    "feature_timer": True,
    "feature_weather": True,
    "feature_mention_others": True,
    "all_channels": True,            # 所有頻道都聽、都回；提醒一律發到提醒頻道（CHANNEL_IDS 第一個）
    "owner_only": True,              # 只有主人能叫它做事、用 / 指令；其他人只會跟它打招呼
    "bot_names": "賈維斯,賈維思,賈維絲,假維斯,加維斯,賈威斯,傑維斯,jarvis,jvs",   # 講到這些名字就算在叫它
    "greet_words": "嗨,嘿,hi,hey,hello,哈囉,你好,您好,早安,午安,晚安,安安,yo",
    "greet_rare_percent": 5,         # 打招呼時有幾 % 機率回「稀有」那句
    "greet_image_percent": 100,
    "yesno_patterns": "要*嗎/要不要",
    "task_words": "幫我/給我/教我/能不能",  # 叫它時句子有這些詞就算在交代事情：做不到就拒絕（蔣寶轉給賈維斯）  # 叫它時句子符合就隨機回「要／再考慮看看」這類；* = 中間任何字，用 / 分開      # 打招呼時附圖的機率（圖庫有圖才會附）

    # bot 的口吻：一行一句，每次隨機挑，最近用過的 3 句不會馬上再用
    # 規則：短句（3～12 字）、不重述你說的內容、不加括號說明
    "confirm_phrases": "收到🫡\n好，我記著。\n到時候叫你。\n安排上了。\n記起來了。\n交給我吧。\n放心，我記得。",
    "confirm_when_phrases": "好，{when}叫你。\n收到，{when}再跟你說。\nOK，{when}提醒你。",
    "confirm_other_phrases": "好，到時候叫{who}。\n收到，會提醒{who}。\n交給我。",
    "repeat_phrases": "好，我定期提醒你。\n沒問題，交給我。\n收到，我會固定叫你。",
    "ask_phrases": "你是指什麼時候？\n大概什麼時候？\n要約幾點？",
    "ask_event_phrases": "你大概幾點{event}？\n{event}大概是幾點？",
    "ask_vague_phrases": "{vague}是指什麼時候？\n{vague}大概是幾點？",
    "snooze_phrases": "好，等等再叫你。\nOK，延後一下。\n晚點再提醒你。",
    "snooze_when_phrases": "好，{when}再叫你。\nOK，{when}再說。",
    "cancel_phrases": "好，拿掉了。\n刪掉了。\nOK，處理好了。",
    "cancel_all_phrases": "全部清掉了。\n好，{scope}的提醒都取消了。",
    "note_phrases": "記起來了。\n好，我記著。\n收好了。",
    "fire_phrases": "該{text}囉。\n別忘了{text}。\n{text}的時間到了。\n你之前交代我的事來了：{text}",
    "nag_phrases": "{text}還沒弄喔？\n還記得{text}嗎？\n提醒你一下：{text}",
    "rain_advice": "帶把傘吧☔\n有曬衣服的話記得收。\n{day}別跟天空賭運氣。",
    "hot_advice": "記得補充水分。\n注意避暑。\n{day}有點曬。",
    "cold_advice": "可以帶個外套。\n{day}偏涼。\n別穿太少。",
    "nice_advice": "天氣不錯，適合出門。\n{day}很舒服。\n出去走走吧。",
    "done_phrases": "👍\n好～\n辛苦了",
    "edit_phrases": "好，改好了。\n改好了👌\nOK，更新了。",
    "food_triggers": "吃什麼/吃啥/吃甚麼/吃什麼好/不知道吃/不知道要吃/該吃什麼",
    "food_questions": DEFAULT_QUESTIONS,
    "food_library": DEFAULT_LIBRARY,
    "food_result_phrases": "🍱 推薦這幾個：\n🍱 可以考慮：\n🍱 這幾個不錯：",
    "food_reject_words": "不想吃/不吃/別的/討厭/難吃/不好吃/不要/換一個/換別的/吃膩/不喜歡/不愛/沒興趣/不想要",
    "food_reject_phrases": "吃屎\n媽的問題一堆欸",
    "food_pick_phrases": "就決定是 {food}！\n吃 {food} 吧\n{food}，走",
    "handoff_phrases": "台北不會讓市民失望。我會親自盯緊這件事，朝讓台北成為世界一流城市的目標持續前進。\n"
                       "感謝市民朋友對任務的關心，這也是我一直以來非常在意的議題。\n"
                       "去年六月我們已建請中央協助處理，中央冷處理至今——希望中央地方一起合作，不要讓地方孤軍奮戰。\n"
                       "請市民朋友放心，我們會盡速處理，積極回應各界關切，讓台北成為一座讓所有人驕傲的城市\n"
                       "對於任務一事，我非常重視，也高度關切。",
    "kaomoji_phrases": "(=^･ω･^=)\n(=①ω①=)\n(^・ω・^ )\nฅ^•ﻌ•^ฅ\n(=ↀωↀ=)\n(ﾐゝᆺ・ﾐ)\n/ᐠ｡ꞈ｡ᐟ\\\n(=´ᆺ`=)\n"
                       "ฅ(´・ω・`)ฅ\n(ΦωΦ)\n(=ＴェＴ=)\n(^・x・^)\n(=｀ω´=)\n/ᐠ - ˕ -マ\n(=^ ◡ ^=)",
    "stock_phrases": "雪豹庫存不夠了",
    # 期間限定：開票回報（蔣寶）。頻道 ID 填了就開始，每 N 分鐘報一次，全部開完自動停
    "tally_channel": "",
    "tally_counties": "臺北市,桃園市,高雄市",
    "tally_minutes": 10,
    "tally_url": "https://news.pts.org.tw/projects/2026-election/api/public/election/2026/mayors",
    # Yahoo 22 縣市開票圖表（Datawrapper 代號，取自 Yahoo 開票專題的嵌入頁）
    "tally_yahoo": "臺北市=unnwd,新北市=4S1Xm,桃園市=thVRm,臺中市=Y7V9m,臺南市=lSWWG,高雄市=zPHdH,基隆市=jsgT5,新竹市=bOcyI,新竹縣=0EaYx,苗栗縣=BLLJ8,彰化縣=QVGAS,南投縣=RAkcH,雲林縣=R4sFB,嘉義市=ZKMWL,嘉義縣=kXTql,屏東縣=9vTga,宜蘭縣=EmqZ8,花蓮縣=hcIje,臺東縣=ryVCK,澎湖縣=Vr4QP,金門縣=FLtpv,連江縣=Gm1nO",
    "puppet_anyone": True,           # 大家都能用 /jbao 說（關掉就只有主人）
    # 隨機插話：有人講話時有幾 % 機率跳出來講一句（同一個頻道冷卻幾分鐘），附 says 圖庫的圖
    "random_percent": 0,
    "random_cooldown": 8,
    "random_image": True,
    "random_phrases": "你還真的是不了解市政\n我們一直都是有問必答\n這也是一次包裝與本質之間的選擇\n"
                      "從來沒有感受到臺灣甚至臺北的選民會變成這麼的不理性\n高鐵都喜歡靠走道，還是靠窗？我喜歡靠著你\n"
                      "烤肉你都先烤什麼？我都先考慮你\n這是我對台北市民的承諾。我們會持續溝通、持續追蹤、持續改善，讓台北真正有感。\n"
                      "我剛回答完問題，我要回去了\n生生有鮮乳，我負責哺乳\n我的免疫體位是包皮過長",
    "gallery_anyone": True,          # 右鍵選單「加到圖庫」：大家都能加（關掉就只有主人）
    "yesno_phrases": "要\n要啊\n當然要\n再考慮看看\n先不要\n不要好了",
    "greet_phrases": "嘿\n提到我嗎？\n？\n您好\n咪嗚\n{時段}，{名字}\n{時段}～外面{天氣}",
    "greet_rare_phrases": "史塔克的肛門",
    "settings_link_phrases": "設定在這裡：",
    "timer_phrases": "好，{duration}後叫你。\n開始計時⏱️",
    "rain_confirm_phrases": "好，下雨天叫你。\nOK，會下雨再跟你說。",
    "payday_ask_phrases": "你發薪日是幾號？",
    "payday_set_phrases": "記住了，每月 {day} 號。",
    "draft_cancel_phrases": "好，先不設。\nOK，那先不提醒。",
    "no_target_phrases": "現在沒有在響的提醒耶。",
    "location_phrases": "好，改看{place}的天氣。\n收到，你在{place}。",
    "ask_location_phrases": "你在哪？說個縣市就好\n在哪個縣市？\n你人在哪？例如台中、高雄",
    "weather_wait_phrases": "氣象署沒回應，{minutes} 分鐘後再試一次。\n天氣抓不到，等 {minutes} 分鐘再試。",
    "alert_phrases": "{hour}點後可能{what}\n注意，{hour}點後可能{what}",
    "rain_yes_phrases": "{when}可能下雨，降雨 {pop}%。\n{when}會下雨喔，{pop}%。",
    "rain_no_phrases": "{when}應該不會下雨。\n{when}看起來不會下雨。",
    "not_found_phrases": "找不到耶。",
    "unknown_phrases": "嗯？沒聽懂😅\n這句我還不會耶。\n換個說法試試？",
    "show_exact_time": False,         # 回覆下面用小字附上實際時間（預設關；按「查看」看得到）

    # 常見提醒：講到這些就建立同一種提醒，用固定的回法（一行一種：名稱｜關鍵字｜設好時的回覆｜時間到的訊息，多個用 / 隔開）
    # 看到關鍵字就幫那則訊息按表符：一行一組「關鍵字/關鍵字｜表符 表符」，[ ] 裡的字任一個都算
    "auto_reactions": "[雞机機級级及几幾計记記基吉擊击姬積积肌激鸡][吧巴八把叭爸芭霸捌粑扒8]/jiba｜:jibar:",
    "topics": "休息｜睡覺/休息/午睡/去睡/睡/躺一下/放鬆/小睡｜好，我會提醒你休息。/OK，到時候叫你休息。｜該休息囉。/去休息吧。\n"
              "喝水｜喝水/喝點水/補水/喝杯水/喝口水｜好，會叫你喝水。/OK，記得喝水。｜喝口水吧💧/該喝水囉💧\n"
              "吃飯｜吃飯/吃午餐/吃晚餐/吃早餐/吃午飯/吃晚飯/吃早飯/用餐/吃東西｜好，到時候叫你吃飯。/OK，會提醒你吃飯。｜該吃飯囉🍚/去吃飯吧🍚\n"
              "起床｜起床/起來/醒來/叫醒｜好，到時候叫你起床。/OK，會叫你起來。｜起床囉☀️/該起來囉☀️\n"
              "上線｜上線/上遊戲/開遊戲/打遊戲｜好，時間到叫你上線。/OK，會提醒你上線。｜該上線囉🎮/上線時間到🎮",

    # 時間到的訊息
    "timer_template": "⏱️ {mentions} 時間到！{text}",
    "rain_template": "☔ {mentions} 今天會下雨，{text}",

    # 提醒響的時候的按鈕
    "btn_done_label": "好",
    "btn_later_label": "等等做",
    "btn_later_minutes": 90,
    "btn_tomorrow_label": "明天再說",
    "btn_tomorrow_time": "15:00",
    "btn_stop_label": "之後都取消",

    # 時間
    "date_only_time": "09:00",       # 只講日期沒講幾點時
    "time_morning": "09:00",
    "time_noon": "12:00",
    "time_afternoon": "15:00",
    "time_evening": "18:00",
    "time_night": "20:00",
    "few_days": 2,                   # 「這幾天」= 幾天後
    "payday": 0,                     # 發薪日（每月幾號，0 = 沒設定；成員也可以跟 bot 說「發薪日是5號」）

    # 沒按完成時再提醒
    "nag_enabled": True,
    "nag_interval_minutes": 30,
    "nag_max": 2,

    # 天氣
    "weather_daily_enabled": True,
    "weather_daily_time": "07:30",
    "weather_county": "臺北市",
    "weather_rain_threshold": 50,    # 降雨機率超過多少提醒帶傘，也是「下雨天提醒我」的門檻
    "weather_slot_hours": "8,12,16,20",   # 卡片上列哪幾個時段
    "weather_slot_day": "auto",      # 看哪一天：auto（第一個時段之前看今天，之後看明天）／today／tomorrow
    "weather_hot": 32,               # 最高溫幾度以上算熱
    "weather_cold": 16,              # 最低溫幾度以下算冷
    "weather_retries": 3,            # 抓天氣失敗先連試幾次
    "weather_retry_wait": 5,         # 都失敗就等幾分鐘再來一輪，還是失敗才回報
    "weather_alert_enabled": True,   # 預報變成會下雨時通知
    "weather_check_minutes": 40,
    "weather_alert_hours": 12,       # 看未來幾小時
    "weather_quiet": "23:00-07:00",  # 這段時間不通知（等結束後再說）

    # 願望清單：聊天裡說「我想畫…」「之後想買…」「有點想追…」就自動記下來
    # 一行一個清單：「清單名稱：動詞,動詞」
    "wish_lists": "想看：看,追,讀,聽\n"
                  "想畫：畫畫,畫\n"
                  "想買：買,入手,敗",
    "wish_listen_ids": "",           # 沒 @ 也會記錄誰的願望（成員 ID，逗號分隔；空白 = 只有 OWNER_ID）
    "passive_ack": True,             # 沒 @ 時記下來要不要回一句
    # 記下願望時的回覆：一行一個清單「清單名稱：回覆/回覆」，「*」是其他清單
    "wish_acks": "想看：要看/支持/屁眼\n想買：買/要買/支持\n想畫：畫！/要畫/支持\n想學：學起來/支持\n"
                 "想去：去！/走/支持\n想吃：吃/要吃/支持\n想做：做！/支持\n*：我記住了/好～/記下來了",
    "suggest_count": 5,
    "suggest_half_life_days": 14,    # 越近期提到的越常被挑到；過了這麼多天，加成剩一半
    "suggest_phrases": "可以{verb}這些：\n挑了幾個：\n試試這些？",

    # 記事分類（說「記住…」「記一下…」時用）：一行一類，最後一行是沒對到時的預設分類
    "note_categories": "備忘：",
}

# 設定網頁、測試網頁共用的欄位名稱
LABELS = {
    "respond": "回應訊息：關掉就完全不理人", "feature_reminder": "提醒", "feature_note": "願望清單、記事", "feature_timer": "計時",
    "feature_weather": "天氣", "feature_mention_others": "提醒別人",
    "all_channels": "所有頻道都回應（提醒發到提醒頻道）",
    "owner_only": "只有主人能叫它做事", "bot_names": "叫它的名字（逗號分隔，含錯字）",
    "greet_words": "打招呼的字（逗號分隔）", "greet_rare_percent": "稀有招呼機率 %", "greet_image_percent": "打招呼附圖機率 %（圖片頁上傳）",
    "task_words": "交代事情的詞：叫它時有這些詞就算要它做事，賈維斯做不到會拒絕，蔣寶會轉給賈維斯。用 / 分開",
    "yesno_patterns": "問要不要：符合這些句型就隨機回，* 代表中間任何字，用 / 分開",
    "yesno_phrases": "問要不要的回答",
    "kaomoji_phrases": "每張圖附的貓咪顏文字，一行一個隨機挑",
    "stock_phrases": "圖庫整輪都發過一次時，賈維斯在它的提醒頻道跟主人講的話",
    "tally_channel": "回報到哪個頻道（頻道 ID；空白＝不回報）。在頻道打 /jbao 開票 開始 會自動填",
    "tally_counties": "要報哪些縣市，用逗號分開",
    "tally_minutes": "幾分鐘報一次",
    "tally_url": "開票資料網址（公視開票網頁背後的 JSON，中選會的數字）",
    "tally_yahoo": "Yahoo 開票圖表：縣市=Datawrapper 圖表代號，逗號分開。每個縣市跟中選會比，票數多的為準；空白＝不用 Yahoo",
    "random_percent": "有人講話時跳出來插一句的機率 %（0 = 不插話）",
    "random_cooldown": "插話後同一個頻道幾分鐘內不再插",
    "random_image": "插話時附 says 圖庫的圖",
    "random_phrases": "插話的句子，一行一句隨機挑",
    "puppet_anyone": "大家都能用 /jbao 說 讓它講話（關掉就只有主人）",
    "gallery_anyone": "大家都能用右鍵選單把圖加進圖庫（關掉就只有主人）",
    "handoff_phrases": "被叫去做賈維斯會的事時回的話，後面會自動 @賈維斯，然後賈維斯接手。可以用 {任務}，例如「提醒」「天氣」",
    "echo_mode": "應聲之後",
    "listen_bots": "另一個 bot 講的話也會觸發（只接一層，不會互相接龍）",
    "self_loop": "自己講的話也會觸發自己：最多連幾次，0 = 不會",
    "echo_enabled": "應聲蟲：有人打「名字說…」（名字是「叫它」裡任何一個，或 @它）就把後面的話照講一次",
    "nick_rules": "一行一組「關鍵字/關鍵字｜暱稱/暱稱」：叫它時講到關鍵字就把自己的暱稱改掉，好幾個暱稱就隨機挑，寫「原名」就改回來",
    "food_triggers": "叫它時句子有這些詞就開始問，用 / 分開",
    "food_questions": "問題樹：一行一題「題目｜欄位｜代碼=選項／代碼=選項／不知道」，題目有「複選」就是複選；第一題分路線，之後用【代碼】分段",
    "food_library": "食物庫：一行一項「編號. 品項　路線｜價位｜感覺｜形式｜冷熱｜畫面｜爽法｜吃法」，每個字是一個標記，— 是沒有",
    "food_result_phrases": "吃什麼：推薦清單的開頭",
    "food_reject_words": "推薦完之後，那個人接下來 3 則訊息有這些詞就回嘴，用 / 分開",
    "food_reject_phrases": "吃什麼：推薦完還嫌東嫌西時回的",
    "food_pick_phrases": "吃什麼：按「幫我選一個」，{food} 是選到的",
    "greet_phrases": "打招呼 {時段} {名字} {天氣}", "greet_rare_phrases": "稀有招呼 {時段} {名字} {天氣}",
    "settings_link_phrases": "/設定 的說明",
    "confirm_phrases": "一般", "confirm_when_phrases": "照著講時間 {when}", "confirm_other_phrases": "提醒別人 {who}",
    "repeat_phrases": "重複提醒", "ask_phrases": "一般", "ask_event_phrases": "看事件 {event}",
    "ask_vague_phrases": "太模糊 {vague}", "snooze_phrases": "一般", "snooze_when_phrases": "照著講時間 {when}",
    "cancel_phrases": "一個", "cancel_all_phrases": "一整批 {scope}", "done_phrases": "回覆「好」", "edit_phrases": "改好提醒",
    "note_phrases": "記事", "wish_acks": "願望（清單：回覆/回覆）", "suggest_phrases": "挑清單 {verb}",
    "fire_phrases": "時間到 {text}", "nag_phrases": "再催 {text}", "timer_template": "計時到 {mentions} {text}",
    "rain_template": "下雨天 {mentions} {text}", "timer_phrases": "開始計時 {duration}",
    "rain_confirm_phrases": "設好下雨天提醒", "payday_ask_phrases": "問發薪日", "payday_set_phrases": "記住發薪日 {day}",
    "draft_cancel_phrases": "不設了", "no_target_phrases": "沒有可延後的", "not_found_phrases": "找不到",
    "unknown_phrases": "聽不懂、別人叫它做事時",
    "rain_advice": "叮嚀：下雨 {day}", "hot_advice": "叮嚀：很熱 {day}", "cold_advice": "叮嚀：偏冷 {day}", "nice_advice": "叮嚀：舒服 {day}",
    "topics": "名稱｜關鍵字｜回覆｜時間到（多個用 / 隔開）",
    "auto_reactions": "一行一組：關鍵字｜表符。關鍵字用 / 分開，[ ] 裡的字任一個都算，例如 [雞機][吧巴]；表符寫 :名稱: 或直接放 emoji，多個用空白分開。會先去掉空白和標點再比對",
    "show_exact_time": "回覆附上實際時間",
    "btn_done_label": "完成", "btn_later_label": "晚點", "btn_later_minutes": "晚點＝幾分鐘後",
    "btn_tomorrow_label": "明天", "btn_tomorrow_time": "明天＝幾點", "btn_stop_label": "之後都取消",
    "date_only_time": "只講日期", "time_morning": "早上", "time_noon": "中午",
    "time_afternoon": "下午", "time_evening": "傍晚", "time_night": "晚上",
    "few_days": "這幾天＝幾天後", "payday": "發薪日（0＝沒設）",
    "nag_enabled": "沒按「好」會再催", "nag_interval_minutes": "間隔（分鐘）", "nag_max": "最多幾次",
    "weather_daily_enabled": "每天貼天氣", "weather_daily_time": "幾點", "weather_county": "縣市",
    "weather_rain_threshold": "降雨機率 % 算下雨",
    "weather_slot_hours": "卡片時段（逗號分隔）", "weather_slot_day": "看哪天（auto／today／tomorrow）",
    "weather_hot": "幾度以上算熱", "weather_cold": "幾度以下算冷",
    "weather_retries": "失敗先連試幾次", "weather_retry_wait": "都失敗等幾分鐘再試",
    "weather_wait_phrases": "抓不到時先說一聲",
    "weather_alert_enabled": "預報變成會下雨時通知", "weather_check_minutes": "幾分鐘檢查一次",
    "weather_alert_hours": "看未來幾小時", "weather_quiet": "不通知的時段",
    "location_phrases": "改地點 {place}", "ask_location_phrases": "問天氣但還不知道他在哪", "alert_phrases": "天氣變化 {hour} {what}",
    "rain_yes_phrases": "會下雨嗎→會 {when} {pop}", "rain_no_phrases": "會下雨嗎→不會 {when}",
    "note_categories": "記事分類（分類：關鍵字,關鍵字）", "wish_lists": "願望清單（清單：動詞,動詞）",
    "wish_listen_ids": "沒 @ 也聽誰（ID，空白＝只有你）", "passive_ack": "沒 @ 時回一句",
    "suggest_count": "一次挑幾個", "suggest_half_life_days": "近期加成半衰期（天）",
}
HINTS: dict = {}
# 設定頁
GROUPS = [
    ("功能", ["respond", "listen_bots", "self_loop", "feature_reminder", "feature_note", "feature_timer", "feature_weather", "feature_mention_others",
            "all_channels"]),
    ("叫它", ["owner_only", "bot_names", "greet_words", "greet_rare_percent", "greet_image_percent",
            "task_words", "yesno_patterns"]),
    ("按鈕", ["btn_done_label", "btn_later_label", "btn_later_minutes", "btn_tomorrow_label", "btn_tomorrow_time",
            "btn_stop_label"]),
    ("時間", ["date_only_time", "time_morning", "time_noon", "time_afternoon", "time_evening", "time_night",
            "few_days", "payday"]),
    ("再催", ["nag_enabled", "nag_interval_minutes", "nag_max"]),
    ("天氣", ["weather_daily_enabled", "weather_daily_time", "weather_county", "weather_rain_threshold",
            "weather_slot_hours", "weather_slot_day", "weather_hot", "weather_cold", "weather_retries",
            "weather_retry_wait"]),
    ("天氣變化通知", ["weather_alert_enabled", "weather_check_minutes", "weather_alert_hours", "weather_quiet"]),
    ("清單", ["wish_lists", "wish_listen_ids", "passive_ack", "suggest_count", "suggest_half_life_days",
            "note_categories"]),
    ("改暱稱", ["nick_rules"]),
    ("應聲蟲", ["echo_enabled", "echo_mode"]),
    ("其他", ["show_exact_time"]),
]
# 回覆頁：bot 會說的每一句話
REPLY_GROUPS = [
    ("設好提醒", ["confirm_phrases", "confirm_when_phrases", "confirm_other_phrases", "repeat_phrases",
              "rain_confirm_phrases", "timer_phrases"]),
    ("時間到", ["fire_phrases", "nag_phrases", "timer_template", "rain_template"]),
    ("問時間", ["ask_phrases", "ask_event_phrases", "ask_vague_phrases", "payday_ask_phrases"]),
    ("延後", ["snooze_phrases", "snooze_when_phrases", "no_target_phrases"]),
    ("取消／完成／修改", ["cancel_phrases", "cancel_all_phrases", "done_phrases", "edit_phrases", "draft_cancel_phrases",
                   "not_found_phrases"]),
    ("清單", ["wish_acks", "note_phrases", "suggest_phrases", "payday_set_phrases"]),
    ("天氣", ["rain_advice", "hot_advice", "cold_advice", "nice_advice", "rain_yes_phrases", "rain_no_phrases",
            "alert_phrases", "location_phrases", "ask_location_phrases", "weather_wait_phrases"]),
    ("常見提醒", ["topics"]),
    ("打招呼", ["greet_phrases", "greet_rare_phrases"]),
    ("問要不要", ["yesno_phrases"]),
    ("吃什麼", ["food_result_phrases", "food_pick_phrases", "food_reject_phrases"]),
    ("其他", ["unknown_phrases", "settings_link_phrases"]),
]
# 吃什麼頁：問題樹和食物庫
FOOD_GROUPS = [("吃什麼", ["food_triggers", "food_reject_words", "food_questions", "food_library"])]
FOOD_KEYS = [k for _, keys in FOOD_GROUPS for k in keys]
# 表情符號頁：看到關鍵字自動按表符
REACTION_GROUPS = [("自動按表符", ["auto_reactions"])]
REACTION_KEYS = ["auto_reactions"]

# 轉介模式（蔣寶）只看得到這些
RELAY_SETTING_GROUPS = [("功能", ["respond", "all_channels", "listen_bots", "self_loop", "puppet_anyone"]),
                        ("叫它", ["bot_names", "greet_words", "greet_rare_percent", "greet_image_percent", "task_words"]),
                        ("隨機插話", ["random_percent", "random_cooldown", "random_image", "random_phrases"]),
                        ("開票回報", ["tally_channel", "tally_counties", "tally_minutes", "tally_url", "tally_yahoo"]),
                        ("改暱稱", ["nick_rules"]), ("應聲蟲", ["echo_enabled", "echo_mode"])]
GALLERY_SETTING_GROUPS = [("功能", ["respond", "all_channels", "gallery_anyone"])]
GALLERY_REPLY_GROUPS = [("顏文字", ["kaomoji_phrases"]), ("圖庫整輪發完", ["stock_phrases"])]
RELAY_REPLY_GROUPS = [("轉給賈維斯", ["handoff_phrases"]), ("打招呼", ["greet_phrases", "greet_rare_phrases"])]
NICK_GROUP = ("改暱稱", ["nick_rules"])
REPLY_KEYS = [k for _, keys in REPLY_GROUPS for k in keys]
SETTING_KEYS = [k for _, keys in GROUPS for k in keys]
MULTILINE_KEYS = [k for k, v in DEFAULTS.items() if isinstance(v, str) and "\n" in v] + \
    [k for k in REPLY_KEYS if k not in ("timer_template", "rain_template")]
MULTILINE_KEYS = list(dict.fromkeys(MULTILINE_KEYS + ["auto_reactions", "nick_rules"]))

BOOL_KEYS = [k for k, v in DEFAULTS.items() if isinstance(v, bool)]
INT_KEYS = [k for k, v in DEFAULTS.items() if isinstance(v, int) and not isinstance(v, bool)]
TIME_KEYS = ["date_only_time", "time_morning", "time_noon", "time_afternoon",
             "time_evening", "time_night", "weather_daily_time", "btn_tomorrow_time"]

COUNTIES = ["臺北市", "新北市", "基隆市", "桃園市", "新竹市", "新竹縣", "苗栗縣", "臺中市",
            "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣", "臺南市", "高雄市", "屏東縣",
            "宜蘭縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣"]


def find_county(text: str) -> str | None:
    t = text.replace("台", "臺").replace("馬祖", "連江")
    for c in COUNTIES:
        if c in t:
            return c
    for c in COUNTIES:  # 簡稱：台中、新竹（預設市）
        if c[:2] in t:
            return c
    return None


def wish_lists(settings: dict) -> list[tuple[str, list[str]]]:
    return _lines(settings["wish_lists"])


def wish_verb(name: str) -> str:
    """清單「想畫」→ 動詞「畫」。"""
    return name[1:] if name.startswith("想") and len(name) > 1 else name


def wish_acks(settings: dict, category: str) -> list[str]:
    table = {}
    for line in str(settings["wish_acks"]).splitlines():
        name, _, rest = line.partition("：") if "：" in line else line.partition(":")
        table[name.strip()] = [x.strip() for x in rest.split("/") if x.strip()]
    return table.get(category) or table.get("*") or ["我記住了"]


@dataclass
class Topic:
    name: str
    keywords: list[str]
    confirm: list[str]
    fire: list[str]


def topics(settings: dict) -> list[Topic]:
    out = []
    for line in str(settings.get("topics", "")).splitlines():
        parts = [p.strip() for p in re.split(r"[｜|]", line)]
        if len(parts) < 2 or not parts[0]:
            continue
        split = lambda x: [i.strip() for i in x.split("/") if i.strip()]  # noqa: E731
        out.append(Topic(parts[0], split(parts[1]), split(parts[2]) if len(parts) > 2 else [],
                         split(parts[3]) if len(parts) > 3 else []))
    return out


def keyword_regex(word: str) -> str:
    """關鍵字 → 正規表示式：[ ] 裡的字任一個都算，其他照字面。"""
    out = []
    for m in re.finditer(r"\[([^\]]+)\]|(.)", word.lower()):
        out.append("[" + "".join(re.escape(c) for c in m.group(1)) + "]" if m.group(1) else re.escape(m.group(2)))
    return "".join(out)


def yesno_regex(settings: dict) -> re.Pattern | None:
    """「要*嗎/要不要」→ regex；* 和 … 代表中間任何字。"""
    pats = [".*?".join(re.escape(p) for p in re.split(r"\*|…+|\.{3}", w.strip()))
            for w in str(settings.get("yesno_patterns", "")).split("/") if w.strip()]
    return re.compile("|".join(pats)) if pats else None


def auto_reactions(settings: dict) -> list[tuple[re.Pattern, list[str]]]:
    """「關鍵字/關鍵字｜表符 表符」→ [(比對用的 regex, [表符…])]。"""
    out = []
    for line in str(settings.get("auto_reactions", "")).splitlines():
        words, _, marks = re.sub(r"[｜|]", "|", line, count=1).partition("|")
        pats = [keyword_regex(re.sub(r"\s+", "", w)) for w in words.split("/") if w.strip()]
        if pats and marks.split():
            out.append((re.compile("|".join(pats)), marks.split()))
    return out


def note_categories(settings: dict) -> list[tuple[str, list[str]]]:
    return _lines(settings["note_categories"]) or [("備忘", [])]


def _lines(raw) -> list[tuple[str, list[str]]]:
    out = []
    for line in str(raw).splitlines():
        if not line.strip():
            continue
        parts = re.split(r"[：:]", line, maxsplit=1)
        kws = re.split(r"[,，、]", parts[1]) if len(parts) > 1 else []
        out.append((parts[0].strip(), [k.strip() for k in kws if k.strip()]))
    return out


# 各個 bot 第一次啟動時的設定（之後在網頁改）。蔣寶先完全不反應，功能之後再開。
# 每個 bot 依序套用，套過的不會再套（之後加新的一步，舊資料也會補上）。
PROFILE_SEEDS: dict[str, list[dict]] = {
    "snow": [
        {"persona": "gallery", "respond": True, "bot_names": "", "auto_reactions": "", "weather_daily_enabled": False,
         "weather_alert_enabled": False, "passive_ack": False, "feature_reminder": False, "feature_note": False},
    ],
    "jbao": [
        {"respond": False, "bot_names": "蔣寶,jbao", "auto_reactions": "", "weather_daily_enabled": False,
         "weather_alert_enabled": False, "passive_ack": False},
        {"persona": "relay", "respond": True, "feature_reminder": False, "feature_note": False},
        {"echo_enabled": True, "bot_names+": "蔣萬安"},
        {"self_loop": 10},
        {"puppet_anyone": True},
        {"tally_minutes": 10},
        {"random_percent": 5},
        {"tally_yahoo": "臺北市=unnwd,新北市=4S1Xm,桃園市=thVRm,臺中市=Y7V9m,臺南市=lSWWG,高雄市=zPHdH,基隆市=jsgT5,新竹市=bOcyI,新竹縣=0EaYx,苗栗縣=BLLJ8,彰化縣=QVGAS,南投縣=RAkcH,雲林縣=R4sFB,嘉義市=ZKMWL,嘉義縣=kXTql,屏東縣=9vTga,宜蘭縣=EmqZ8,花蓮縣=hcIje,臺東縣=ryVCK,澎湖縣=Vr4QP,金門縣=FLtpv,連江縣=Gm1nO"},
    ],
}


def seed_profile(store, key: str):
    seeds = PROFILE_SEEDS.get(key, [])
    done = store.get_meta("_profile_v")
    if done is None:
        done = 1 if store.get_meta("_profile") is not None else 0
    for step in seeds[done:]:
        cur, values = store.settings(), {}
        for k, v in step.items():
            if k.endswith("+"):         # 「key+」= 加在原本的值後面（逗號分開、不重複），不蓋掉自己改過的
                k = k[:-1]
                v = ",".join(dict.fromkeys(x.strip() for x in f"{cur[k]},{v}".split(",") if x.strip()))
            values[k] = v
        store.save_settings(values)
    store.set_meta("_profile", key)
    store.set_meta("_profile_v", len(seeds))


def nick_rules(settings: dict) -> list[tuple[list[str], list[str]]]:
    out = []
    for line in str(settings.get("nick_rules", "")).splitlines():
        words, _, nicks = re.sub(r"[｜|]", "|", line, count=1).partition("|")
        w = [x.strip().lower() for x in re.split(r"[/、,，]", words) if x.strip()]
        n = [x.strip() for x in nicks.split("/") if x.strip()]
        if w and n:
            out.append((w, n))
    return out


def validate(form: dict, keys=None) -> tuple[dict, list[str]]:
    """把網頁表單轉成設定值，回傳 (新設定, 錯誤訊息)。只處理 keys（預設全部），其他設定不動。"""
    errors, out = [], {}
    for k in (keys or DEFAULTS):
        default = DEFAULTS[k]
        if k in BOOL_KEYS:
            out[k] = form.get(k) == "on"
            continue
        raw = str(form.get(k, default)).strip()
        if k in INT_KEYS:
            try:
                out[k] = int(raw)
            except ValueError:
                errors.append(f"{k} 要填數字")
                out[k] = default
        elif k in TIME_KEYS:
            if re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", raw):
                h, m = raw.split(":")
                out[k] = f"{int(h):02d}:{m}"
            else:
                errors.append(f"{k} 格式要像 07:30")
                out[k] = default
        elif k == "persona":
            out[k] = raw if raw in ("assistant", "relay", "gallery") else default
        elif k == "echo_mode":
            out[k] = raw if raw in ("replace", "add") else default
        elif k == "weather_slot_day":
            out[k] = raw if raw in ("auto", "today", "tomorrow") else default
        elif k == "weather_slot_hours":
            hours = [x for x in re.split(r"[,，\s]+", raw) if x.isdigit() and 0 <= int(x) <= 23]
            out[k] = ",".join(hours) if hours else default
        elif k == "weather_quiet":
            out[k] = raw if re.fullmatch(r"\d{1,2}:\d{2}-\d{1,2}:\d{2}", raw) or raw == "" else default
        elif k == "weather_county":
            out[k] = raw if raw in COUNTIES else default
        elif k in MULTILINE_KEYS:
            text = raw.replace("\r\n", "\n").strip()
            out[k] = text or default
        else:
            out[k] = raw or default
    return out, errors


_CLOSE = re.compile(r'^(.*?)["”]((?:\s*\{圖[:：]\s*\w+\s*\})*)\s*$', re.S)


def split_pool(raw: str) -> list[str]:
    """一行一句；用 " " 包起來的可以跨好幾行（後面可以接 {圖:代碼}）。引號沒收尾就照一行一句。"""
    out, buf = [], None
    for line in str(raw).replace("\r\n", "\n").split("\n"):
        if buf is None:
            st = line.strip()
            if st[:1] in ('"', "“"):
                m = _CLOSE.match(st[1:])
                if m and (m.group(1) or m.group(2)):
                    out.append((m.group(1) + m.group(2)).strip())
                    continue
                buf = [st]
            elif st:
                out.append(st)
            continue
        m = _CLOSE.match(line)
        if m:
            out.append(("\n".join([buf[0][1:], *buf[1:], m.group(1)]) + m.group(2)).strip())
            buf = None
        else:
            buf.append(line)
    if buf is not None:
        out += [x.strip() for x in buf if x.strip()]
    return out


def phrases(settings: dict, key: str) -> list[str]:
    return split_pool(settings[key]) or split_pool(DEFAULTS[key])
