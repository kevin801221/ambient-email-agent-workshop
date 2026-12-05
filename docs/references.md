# 參考專案與官方文件

查核日期為 2026-12-05。本表記錄可從原始專案讀到的用途，以及在本課適合拿來回答的問題。產品的更新日期、速度與成本會受版本、資料與供應商影響。課程實測成績以本機合成資料為準。

| 專案 | 課堂閱讀重點 | 可做的比較 |
| --- | --- | --- |
| [LangChain Agents From Scratch](https://github.com/langchain-ai/agents-from-scratch) | 用 Email Assistant 教分類、工具、人工回饋與記憶。 | 比較三種分流在範例與本課中的定義。 |
| [Ambient Agent 101](https://github.com/langchain-ai/ambient-agent-101) | 以事件驅動的郵件助理解說 LangGraph。 | 標出事件入口、狀態與下一個節點。 |
| [Inbox Zero](https://github.com/elie222/inbox-zero) | 觀察完整的信箱助理產品、規則與草稿體驗。 | 使用者要在哪裡看見 Agent 的判斷？[版本紀錄](https://github.com/elie222/inbox-zero/releases) |
| [MailPilot AI](https://github.com/alexinwebs/mailpilot-ai) | 讀作者的審核與寄信政策設計。 | 把判斷是否需要回信、允許誰寄信畫成兩個責任。 |
| [DaMail](https://github.com/gopkg-dev/damail) | 自架郵件服務提供 MCP 與 REST 介面。 | 如果已有信箱基礎設施，Agent 應該接在哪一層？ |
| [Microsoft Local Email Agent](https://github.com/microsoft/local-email-agent) | Python、LangChain、MCP、Foundry Local 的組合。 | 本地模型推論與雲端信箱存取，各走哪一條資料路徑？ |
| [Jevmail](https://github.com/fazlerocks/jevmail) | 以 Jev 決策模型進行唯讀 Gmail 分類。 | 用同一組標註郵件測試規則與模型分流，分別記錄延遲與漏判。 |
| [LangMem](https://github.com/langchain-ai/langmem) | 記憶擷取、管理與背景處理。 | 對照本課「人確認後寫入格式偏好」的簡化作法。 |
| [Agent Inbox](https://github.com/langchain-ai/agent-inbox) | 參考人工審核介面的設計與資訊需求。 | 審核者至少需要原信、候選回覆、收件人與執行結果。 |

## 依設計問題查原始規格

| 想釐清的問題 | 來源 |
| --- | --- |
| LangGraph 如何暫停與續跑？ | [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)、[Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) |
| 如何比較修正策略前後的行為？ | [LangSmith Evaluation](https://docs.langchain.com/langsmith/evaluation) |
| 任務真的需要多步研究與分工時怎麼做？ | [Deep Agents overview](https://docs.langchain.com/oss/python/deepagents/overview) |
| Gmail 如何通知、補抓、續訂？ | [Push notifications](https://developers.google.com/workspace/gmail/api/guides/push)、[Synchronize clients](https://developers.google.com/workspace/gmail/api/guides/sync) |
| Outlook 如何通知、續訂、補資料？ | [Outlook change notifications](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview)、[Webhook delivery](https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks)、[訊息 delta query](https://learn.microsoft.com/en-us/graph/delta-query-messages) |
| 該要求哪些權限？ | [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)、[Microsoft Graph permissions](https://learn.microsoft.com/en-us/graph/permissions-reference) |
| 代管工具有哪些連線選項？ | [Composio Gmail](https://docs.composio.dev/toolkits/gmail)、[Composio Outlook](https://docs.composio.dev/toolkits/outlook) |
| 草稿與寄出分別呼叫什麼？ | [Gmail 建立草稿](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create)、[Gmail 寄信](https://developers.google.com/workspace/gmail/api/guides/sending)、[Graph 建立回覆草稿](https://learn.microsoft.com/en-us/graph/api/message-createreply?view=graph-rest-1.0)、[Graph 寄出已存在的草稿](https://learn.microsoft.com/en-us/graph/api/message-send?view=graph-rest-1.0) |
| 如何用 AI 協助開發？ | [OpenAI Codex](https://developers.openai.com/codex/)、[Claude Code](https://code.claude.com/docs/en/overview) |

本教材使用原創情境與合成郵件。上述連結指向原作者的文件與程式，各專案的使用及再散布條件請見其原始授權。
