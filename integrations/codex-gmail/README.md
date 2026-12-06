# Codex Gmail 每日分類與回覆草稿

這個選修讓 Codex 原生 Gmail connector 讀取自己授權的測試 Gmail、套用分類標籤，並把回覆放到原信的草稿匣。兩個 Python 程式只記錄本機工作狀態與人工修訂。線上收件與寫草稿由 Codex connector 執行，LangGraph 審核仍用[原本的離線實驗](../langgraph/README.md)。

| 元件 | 用途 |
| --- | --- |
| [scheduled-prompt.md](scheduled-prompt.md) | 可貼入 Codex 的每日執行規格，預設 08:30（Asia/Taipei） |
| [daily_state.py](daily_state.py) | 保存初始帳戶、分類、來源時間游標及已確認的分類更正 |
| [feedback.py](feedback.py) | 同串防重、Gmail 草稿對帳、改稿事件與回饋 |
| [合成匯出](../../examples/codex-gmail-feedback.synthetic.jsonl) | 演示草稿改版、分類更正與草稿消失 |
| [Evaluation 與改進](../../docs/evaluation-and-evolution.md) | 轉為可比較的測例與發布門檻 |

## 本機準備

需要 Codex 桌面 App、已可用的 Gmail connector、能執行 Python 3.10 以上的本機資料夾，以及自己的測試 Gmail。授權與測試都在同一個 Codex 執行環境完成。與這份工作綁定的本機路徑及郵件紀錄需在排程運行時可讀寫。 [Codex 排程](https://learn.chatgpt.com/docs/automations?surface=app) · [Codex Plugins](https://learn.chatgpt.com/docs/plugins)

從 repo 根目錄執行。地址為示例，改成自己的測試 Gmail。初次啟動預設最多回看建立設定前 24 小時，也可用 `--start-after` 指定帶時區的起點。每個信箱使用自己的狀態資料夾。

```sh
cd integrations/codex-gmail
python3 daily_state.py init --mailbox learner@example.test
python3 daily_state.py plan
```

真實帳號、SQLite、草稿識別碼和匯出紀錄放在本機受控位置。預設的 `data/` 由 repo 忽略。跨機器複製或改用其他執行環境前，核對狀態資料夾與 Gmail 帳戶的配對。

## 同一封測試信跑兩次

1. 先在 Codex 用 Gmail connector 確認目前帳戶。選擇已存在、只寄給自己且內容是合成的測試信，提供給 Codex 原信入口。要求只處理這一封，並用 `--fixture` 登錄。查看回覆是否在同一串、狀態為 `DRAFT`，記下返回的 Draft ID。
2. 用相同來源再驗證一次。維持同一份草稿。直接於 Gmail 修改這份草稿，再讓 Codex 回讀。相同 Draft ID 之下，Message ID 可能被 Gmail 換掉。台帳存前後版本，以及可以辨識的去識別化摘要。 [Gmail 草稿版本](https://developers.google.com/workspace/gmail/api/guides/drafts)
3. 貼上[排程規格](scheduled-prompt.md)並填入本機絕對路徑。在 Codex Scheduled 設每日 08:30（Asia/Taipei），回讀下次運行時間。第一次背景結果要再驗證 connector 讀寫權限、草稿匣與本機狀態可用。寄件由使用者在 Gmail 自行確認。 [ChatGPT App 動作權限](https://help.openai.com/en/articles/20001495-managing-app-permissions-in-chatgpt)

寫入失敗或結果不明時保留原本的預留並人工對帳。用 `feedback.py --db data/draft-feedback.sqlite3 pending` 取得待核對來源，核對草稿匣及原郵件串。有唯一且能確認的草稿才用 `record` 補登。當天草稿清單沒完整讀完時先暫停新建。草稿改完又在兩次觀測之間離開草稿匣時，台帳只留下缺席事件。

## 取得並驗證回饋

```sh
python3 feedback.py --db data/draft-feedback.sqlite3 report
python3 daily_state.py export
```

`export` 一行一筆 JSON 並跳過 fixture。來源、郵件串及草稿修訂 ID 可供本機對帳，整理成跨環境或雲端 Evaluation 資料前再替換。已觀察的改稿不自動變成標準答案，使用者明確核對後才用於規則候選的評估。離線測試從 repo 根目錄執行：

```sh
python3 -m unittest discover -s integrations/codex-gmail -v
```

## 何時加 Composio／MCP

| 要做的事 | 入口 |
| --- | --- |
| 一個 Codex 執行環境每天產草稿 | 原生 Gmail connector 通過讀、寫與背景排程驗收後可直接用 |
| 多個 Agent 共用郵件操作或需要代管 OAuth | 受限的 Composio Session MCP，或提供相同有限操作的自建 MCP |
| 單一程式自行管理信箱層 | 自建 Gmail／Graph adapter 或 Composio SDK |

Gmail `gmail.compose` 同時允許建立草稿與寄送。這個 Codex 入門流程以排程規格只使用草稿動作。企業若需嚴格封住寄送，應由工具端提供受控的讀取、標籤和草稿操作，將寄送工具與憑證隔離。Composio Session 可用工具允許清單，自行部署時仍要驗證 OAuth 和租戶政策。 [Google Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Composio Sessions via MCP](https://docs.composio.dev/docs/sessions-via-mcp) · [Composio 工具權限](https://docs.composio.dev/docs/governance/action-permissions)
