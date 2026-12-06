# Ambient Email Agent 實戰工作坊

**兩天、12 小時，用 Python 做出一個會自己收件、等待審核，還能從改稿學習的郵件助理。**

一封電子報、一封要求更換收款帳戶的信、一封客戶的進度詢問，同時進了團隊信箱。哪些可以自動歸類？哪一封需要立刻交給人？哪裡可以讓模型參與？這個工作坊讓你把三封信送進同一套系統，親自看它們走向不同結果。第四封新信則用來驗證，使用者上一輪的修改究竟改變了什麼。

**開課入口**　[PowerPoint 簡報（38 頁，含講者備忘稿）](slides/ambient-email-agent-12h.pptx) · [投影版 PDF](slides/ambient-email-agent-12h.pdf) · [學員逐節講義](docs/workshop.md) · [講師手冊、三分鐘開場與評分規準](docs/instructor.md)

**實務選修**　[Codex Gmail 每日分類與回覆草稿](integrations/codex-gmail/README.md) · [每日郵件 AI 助理補充簡報（45 頁）](slides/codex-claude-email-assistant.pptx) · [從改稿到 Evaluation 與版本改進](docs/evaluation-and-evolution.md)

## 先跑第一封信

適合會用 Python 的 Agent 初學者。核心使用 Python 3.10 以上與內建的 SQLite。從 Repo 根目錄，在 macOS／Linux 終端機執行以下三行。可離線操作，無須帳號或 API key。

~~~bash
export PYTHONPATH="$PWD/src"
python3 -m ambient_email demo
python3 -m ambient_email eval
~~~

Windows PowerShell 可先執行 `$env:PYTHONPATH = (Resolve-Path .\src).Path`，再以 `py -3` 取代 `python3`。替代安裝方式為在虛擬環境裡執行 `python -m pip install -e .`。LangGraph 進階實驗另有套件，建議課前用 Python 3.11 或 3.12 安裝。

| 在 demo 看到的東西 | 代表什麼 |
| --- | --- |
| `demo-001` → `ignore` | 把電子報留下紀錄，結束此次工作 |
| `demo-002` → `notify` | 帳戶異動進入本機提醒清單，由人接手 |
| `demo-003` → `draft` | 寫出進度回覆草稿，等待窗口核准或退回 |
| `demo-004` 的回信開始用條列 | 系統從人工改稿辨識格式差異，經確認後套用在同一信箱的下一封進度信 |

`demo` 每次使用獨立的暫存資料庫。想逐步觀察與隔天續跑，請使用下面的持久化流程。

## 讓信件在程式啟動後抵達

**終端機 A** 保持監聽。**終端機 B** 在同一個專案根目錄把合成郵件投至 incoming。每個要執行核心 CLI 的新終端機都先設定 PYTHONPATH，或啟用已安裝本專案的虛擬環境。

~~~bash
# 終端機 A
export PYTHONPATH="$PWD/src"
python3 -m ambient_email --db workshop.sqlite3 watch incoming --interval 1
~~~

~~~bash
# 終端機 B
export PYTHONPATH="$PWD/src"
cp examples/inbox.jsonl incoming/first-batch.jsonl
~~~

待 A 顯示處理結果後，從 B 執行以下步驟。若要演示拒絕，可用另一個新資料庫重做，或匯入一封全新 ID 的信。

~~~bash
python3 -m ambient_email --db workshop.sqlite3 list
python3 -m ambient_email --db workshop.sqlite3 show demo-003
python3 -m ambient_email --db workshop.sqlite3 review demo-003 --approve --edit-file examples/reviewed-reply.txt
python3 -m ambient_email --db workshop.sqlite3 outbox
python3 -m ambient_email --db workshop.sqlite3 learn demo-003
python3 -m ambient_email --db workshop.sqlite3 learn demo-003 --confirm
cp examples/followup.jsonl incoming/second-batch.jsonl
~~~

待監聽器處理第二批後，執行 `python3 -m ambient_email --db workshop.sqlite3 show demo-004`，核對新草稿的格式。把第一份 JSONL 再複製成另一個檔名，應能看到重播被辨認，清單仍然是四封。完成後在 A 按 Ctrl+C。學員講義還提供對照組，用相同的第四封信比較「已記住」和「尚未記住」的行為。

## 兩天的路線

每天 09:00–16:30，各有六個 60 分鐘的單元，午休與休息另計。

| 時段 | 第一天：做出可審核的工作流程 | 第二天：驗證學習與真實介接條件 |
| --- | --- | --- |
| 09:00–10:00 | 需求訪談，替三封信定義驗收條件 | 比較改稿與原稿，決定哪些偏好可跨信使用 |
| 10:00–11:00 | 郵件事件格式、風險優先順序與分流 | 基本題與挑戰題，實算漏判及人工覆核代價 |
| 11:15–12:15 | 背景監聽、工作程序重啟和事件重送 | 用 Claude Code／Codex 加回歸案例並交叉驗證 |
| 13:15–14:15 | 用 Claude Code／Codex 找出一封信的程式路徑 | 把 Gmail、Outlook 合成通知轉為相同的輸入 |
| 14:15–15:15 | 編修、核准、拒絕及模擬寄件 | 為企業試辦設計 ROI、監控、停用與恢復條件 |
| 15:30–16:30 | 用 LangGraph 實作條件分支與跨程序審核 | 展示端到端流程、重播與反例，互評試辦提案 |

## 想先解決哪個問題？

| 你的目標 | 開啟這份材料 |
| --- | --- |
| 我需要可以直接投影和照著教的內容 | [投影片](slides/ambient-email-agent-12h.pptx)、[講師手冊](docs/instructor.md) |
| 我想請 Claude Code 或 Codex 幫我讀程式、寫一個真正能抓到錯誤的測試 | [四張 AI Coding 任務卡](docs/ai-coding.md) |
| 我想執行真正的 LangGraph，關掉終端機再回來核准 | [LangGraph + LangChain 實驗](integrations/langgraph/README.md) |
| 我想知道 Pub/Sub 和 Graph 的通知到底給了什麼資料 | [雙供應商轉接實驗](integrations/providers/README.md) |
| 我想用自己的測試帳號，真的建草稿、讀草稿、寄給自己 | [選修測試信箱實驗](integrations/sandbox-mail/README.md) |
| 我想從 Codex 直接定時分類 Gmail、儲存草稿並記錄改稿 | [Codex Gmail 選修](integrations/codex-gmail/README.md)、[排程提示](integrations/codex-gmail/scheduled-prompt.md) |
| 我想把人工改稿轉成可重跑的測例與版本發布門檻 | [Evaluation 與改進](docs/evaluation-and-evolution.md)、[合成回饋匯出](examples/codex-gmail-feedback.synthetic.jsonl) |
| 我想把這一套放進企業，知道 OAuth、續訂和漏信怎麼處理 | [Gmail／Outlook 介接手冊](docs/providers.md)、[企業架構與 SWOT](docs/architecture.md) |
| 我想研究 Inbox Zero、Jev、LangMem、Deep Agents 等原始實作 | [九個參考專案與官方規格](docs/references.md) |

## 哪些部分已經實作？

| 功能 | 這個 Repo 提供什麼 |
| --- | --- |
| 背景處理與記憶 | 可執行的資料夾監聽器、SQLite 狀態、已確認的格式偏好；用第二封信驗收 |
| 真實框架 | LangGraph 狀態圖、SQLite checkpoint、interrupt 與 resume；可另加 LangChain 模型產稿 |
| 實際郵件服務 | 兩種離線通知轉接器，加上一個需自行授權的測試帳號自寄程式；本教材以模擬測試驗證郵件服務分支 |
| 生產導入 | 設計指南含 FastAPI、worker、PostgreSQL、續訂、補同步、遠端寄送對帳和試辦門檻 |
| 模型與觀測延伸 | Jev 作為分流候選。LangMem、LangSmith、Deep Agents 提供選型與對照閱讀；學員可依自己的模型或追蹤服務繼續實驗 |

## 重跑測試，觀察已知缺口

~~~bash
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s integrations/providers -v
python3 -m unittest discover -s integrations/sandbox-mail -v
python3 -m unittest discover -s integrations/codex-gmail -v
python3 -m ambient_email eval --cases examples/challenge-cases.jsonl
~~~

最後一行刻意保留失敗案例，原始規則對挑戰集的「路由和業務類型皆正確」為 **2/6**，內建基本集為 **12/12**。兩者都是小型合成資料。舉例來說，客戶問進度時引用了含「取消訂閱」的舊頁尾，規則可能將整封誤判為電子報。學員要在不增加其他誤判的前提下修正，並提出能被重播的證據。進階組另依 [LangGraph 測試指引](integrations/langgraph/README.md) 執行框架測試。
