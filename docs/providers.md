# Gmail 與 Outlook 實作手冊

單元 10 先花 15 分鐘讀通知、20 分鐘轉換資料並驗收、15 分鐘設計中斷恢復、10 分鐘評估測試信箱權限。講師可視網路與組織授權，把真實測試信箱操作排在課後。這三個入口各有不同的成功條件。

| 入口 | 動手完成的事 | 驗收位置 |
| --- | --- | --- |
| [雙供應商離線轉接器](../integrations/providers/README.md) | 把不同格式的合成通知與已取得的合成郵件轉成相同事件，交給核心 CLI 分流。 | 本機資料庫 |
| [測試信箱實驗](../integrations/sandbox-mail/README.md) | 使用自己的短效 OAuth token，向 Gmail 或 Outlook 建立與讀取固定的自寄草稿。可選擇明確核准後寄給自己。 | 供應商的草稿、本人收件匣、本機操作紀錄 |
| 企業背景訂閱設計 | 設定 Gmail watch 或 Microsoft Graph subscription、驗證入口、補漏、續訂和對帳。 | 需在目標租戶部署並實測，以下是介接規格 |

## Gmail 從通知到可閱讀的郵件

1. 把 Google Cloud 專案、Gmail API、Pub/Sub topic 與訂閱準備好，依官方文件賦予 Gmail 發布通知的權限。對已授權的信箱呼叫 `users.watch`，保存傳回的 `historyId` 與到期時間。第一次同步要先決定起始資料範圍。
2. 通知內的 Pub/Sub `message.data` 經 Base64URL 解碼後提供 `emailAddress` 和 `historyId`。Pub/Sub `messageId` 是通知 ID，不能直接交給 `messages.get` 當信件 ID。
3. 在驗證推播來源後將通知可靠入列。Worker 讀取該信箱**上一次已完整處理**的位置，呼叫 `users.history.list(startHistoryId=...)`。處理所有分頁，從新增郵件事件取得真正的 message ID，再以 `users.messages.get` 取信、解析 MIME。
4. 用「供應商、信箱、郵件 ID」識別同一封信，把待辦工作可靠保存後才前移游標。若 history 已失效並取得 HTTP 404，安排完整同步。先處理完同步期間已經到達的通知，再回到增量模式。
5. Google 文件要求至少每七天更新一次 watch，並建議每天重新建立。請以每次回應的 expiration 驅動續訂及告警。用定期補同步涵蓋可能延遲或遺失的通知。

資料規格與時效見 [Gmail push notifications](https://developers.google.com/workspace/gmail/api/guides/push) 與 [Synchronize clients](https://developers.google.com/workspace/gmail/api/guides/sync)。

## Outlook 從 Graph 訂閱到本機事件

1. 在測試租戶建立應用程式，選擇 delegated 或 application 權限。課堂自寄實驗用 delegated 權限。針對目標信箱／資料夾建立 subscription，保存 `subscriptionId`、對應帳號、到期時間與預期的 `clientState`。
2. Graph 建立訂閱時會向公開 HTTPS endpoint 發送驗證要求。按照規格用純文字回傳解碼後的 validationToken。正常通知到達時核對 subscription 與 clientState；如採用 rich notifications，另須驗證其 token 並處理解密。
3. 一次 POST 可能含多筆通知。逐筆查出工作所屬帳號，從該帳號授權下取得訊息資料。對每筆資料完成可靠入列，再讓 worker 讀訊息。對「建立」和「已讀狀態更新」設定不同政策，避免自己的更新再次觸發回覆。
4. 欲在移動資料夾後維持識別一致，依 Graph 規格在建立訂閱與相關讀取請求時使用 Immutable ID。異動補抓以資料夾為單位，對 `@odata.nextLink` 取完所有頁，再保存完整的 `@odata.deltaLink`。不要自己解析或拼接 delta token。
5. 監看訂閱到期與生命週期通知。當訂閱中斷，先恢復接收能力，再用已保存的游標檢查缺口。清楚區分上次收到通知與上次成功完成補同步的時間。

規格見 [Outlook notifications](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview)、[Webhooks](https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks)、[delta query](https://learn.microsoft.com/en-us/graph/delta-query-messages) 與 [Immutable ID](https://learn.microsoft.com/en-us/graph/outlook-immutable-id)。

## 自建 OAuth 與代管工具怎麼選

| 方案 | 試辦時的好處 | 需要向管理員確認 |
| --- | --- | --- |
| Google Cloud／Microsoft Entra 應用程式 | 能明確掌握 scope、使用者、組織與撤權路徑。 | 租戶同意政策、授權保存與更新、應用程式驗證、允許的回呼位置。 |
| Composio 等代管連線 | 可把工具授權、token 保存與工具執行的一部分交給服務處理。 | 該 toolkit 的 auth config 是否支援所需 scope、背景觸發、帳號隔離、資料處理條款，以及是否需要自備 OAuth client。 |
| MCP 工具介面 | Agent 可用一致的方式列出與呼叫工具。 | 由誰持有 OAuth 授權？誰接收新信事件？服務如何限制可呼叫的工具？ |

ChatGPT 內已連線的信箱屬於該應用程式的授權範圍。獨立 Python 服務要自己的授權或代管連線。每位學員只在自己的測試帳號完成同意。代管能力請依 [Composio Gmail](https://docs.composio.dev/toolkits/gmail) 與 [Outlook](https://docs.composio.dev/toolkits/outlook) 當下文件及管理界面選擇。

## 實務題：週四彙整、草稿、排會

- **摘要與標籤**。將信件分類與摘要存本地就能做初步評估。若要回寫 Gmail label 或 Outlook category，另列為一種動作，記錄是誰允許回寫。
- **每週四待回覆摘要**。固定時區（例如 Asia/Taipei）和統計區間，由排程查未完成的工作，再把摘要草稿放入審核清單。排程用「帳號、週期、摘要種類」去重。一週零封也留下執行紀錄，方便區分沒有郵件和排程中斷。
- **安排會議**。先輸出候選時段與必要參與者，取得同意後才建立邀請。行事曆權限另外申請。課堂專案中，這三項延伸情境適合當設計作業；實際支援的命令見首頁。

## 故障演練

| 觀察 | 先查什麼 | 可交的驗收證據 |
| --- | --- | --- |
| 連續一段時間沒有新事件 | 訂閱到期、服務身分、目標信箱、補同步游標 | 從測試信箱投遞一封指定主旨，保存通知、取信與入列三個時間 |
| 同一筆通知來兩次 | 郵件唯一鍵、供應商類型、是否混入自己更新的事件 | 工作表和待審清單各只增加一筆 |
| 收到通知後 worker 中止 | 存好的事件、游標是否過早前移、重啟後會重播哪幾筆 | 重啟後不漏信，重播也不增加草稿 |
| 寄送請求逾時 | 授權、草稿／寄件備份、可用追蹤 ID、未知狀態的工作數 | 同一筆工作有對帳結論或交人工處理，沒有盲目重寄 |
