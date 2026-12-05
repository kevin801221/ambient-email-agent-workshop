# 收件實驗．把兩種通知轉成同一封信的格式

Gmail 推播裡的 `messageId` 指的是 Pub/Sub 這一次投遞；它和信箱裡信件的 ID 有不同用途。Microsoft Graph 的通知能指出變動的資源，多封信的通知也可能裝在同一批。這個練習將「收到事件」、「用對的帳號取得內文」、「把信交給 Agent」分成可觀察的步驟。[Gmail 推播格式](https://developers.google.com/workspace/gmail/api/guides/push) · [Graph 通知格式](https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks)

## 先看輸出，再重播

從 Repo 根目錄執行。轉換器只使用 Python 標準函式庫，預設讀取 [合成紀錄](fixtures/)；初次操作可直接觀看輸出。

```bash
python3 integrations/providers/normalize.py gmail
python3 integrations/providers/normalize.py outlook
```

兩者都會產生一行 UTF-8 JSON，欄位為 `id`、`mailbox`、`sender`、`subject`、`body`。接著寫出兩份教材檔，再將它們匯入同一個核心資料庫。請先依 [首頁](../../README.md) 設定核心 CLI。若 `--output` 指定的檔案已存在，請重用舊檔，或換一個檔名。

```bash
python3 integrations/providers/normalize.py gmail --output gmail-normalized.jsonl
python3 integrations/providers/normalize.py outlook --output outlook-normalized.jsonl
python3 -m ambient_email --db provider-lab.sqlite3 ingest gmail-normalized.jsonl
python3 -m ambient_email --db provider-lab.sqlite3 ingest outlook-normalized.jsonl
python3 -m ambient_email --db provider-lab.sqlite3 ingest gmail-normalized.jsonl
python3 -m ambient_email --db provider-lab.sqlite3 list
```

| 合成紀錄 | 核心應出現的信件 | 預期分流 |
|---|---|---|
| 客戶來信問進度 | `gmail:18f042000001` | `draft`，產生草稿等待審核 |
| 供應商來信變更收款帳戶 | `outlook:AAMkTraining001` | `notify`，交給人員確認 |

**驗收**：以新的 DB 執行清單應有兩封，且第三次匯入顯示為重複。用同一個測試信箱有一個好處：即使兩家公司提供相同格式的訊息 ID，核心仍可透過 `(mailbox, provider:message_id)` 獨立追蹤每封信。

## 兩份來源紀錄怎麼讀

| 步驟 | [Gmail](fixtures/gmail.json) | [Outlook](fixtures/outlook.json) |
|---|---|---|
| 收到通知 | 核對 Pub/Sub `subscription`，將 `message.data` 內的 Base64URL 資料還原成信箱與 `historyId`。 | 逐筆核對 `subscriptionId`、`tenantId`、`clientState`、`resource` 與 `resourceData.id`。 |
| 找到新信 | 從上一個已處理游標 `previous_history_id` 的 history 查詢錄製結果，讀取 `messagesAdded[].message.id`。 | 用 `created` 通知內的訊息 ID 關聯預取的 Graph message。 |
| 找到內文 | 比對取信帳號，從預取的 Gmail message 篩出 `INBOX`，讀取 headers 與 UTF-8 的 `text/plain` MIME 部分。 | 比對取信帳號，讀取 `from.emailAddress.address` 和純文字的 `body.content`。 |
| 處理重播 | 同一次 history 結果中重複提到某封信，只輸出該信一次。 | 同一批通知重複指向某封信，只輸出一次。跨批次重播由核心 SQLite 去重。 |

`notification` 與內層郵件欄位對應供應商格式。`fetch_mailbox`、`fetched_messages`、`previous_history_id`、`history_response` 是為了把不同請求的合成結果收在一起而加的教材欄位。[bindings.json](fixtures/bindings.json) 獨立記錄原本綁定的帳號與訂閱。裡面的示範用 `client_state` 是公開教材字串；正式值需由部署方產生並保存。這兩份紀錄足以練習資料關聯，線上通知驗證、OAuth、游標回補與訂閱續約請見 [供應商串接指南](../../docs/providers.md)。

Outlook 範例假設建立訂閱與擷取郵件時都已要求 `Prefer: IdType="ImmutableId"`，可在同一個信箱內保持穩定。練習使用單一已綁定帳號。企業若要支援帳號別名、位址更名或多租戶，宜用經驗證的穩定帳號 ID 保存綁定關係，再映射到顯示信箱。[Microsoft 的 Outlook ID 說明](https://learn.microsoft.com/en-us/graph/outlook-immutable-id)

## 動手改資料

1. 複製 [gmail.json](fixtures/gmail.json) 至專案外的練習位置，僅更換 `notification.message.messageId`。用 `python integrations/providers/normalize.py gmail --input 修改後的路徑` 重新輸出，再比對郵件 ID。
2. 複製 [outlook.json](fixtures/outlook.json)，只更改 `fetch_mailbox`。CLI 應以退出碼 2 回報信箱不符。回答「收到通知的使用者」與「執行取信的帳號」各要在哪一步被綁定。
3. 在 Outlook 通知的 `value` 陣列重複同一筆。先觀察重播，再只改第二筆的 `clientState`。轉換器應拒絕整份單帳號批次；此時不會寫出部分信件。線上服務若先依可信的訂閱對照分批，便可逐批重試。
4. 執行回歸測試，再在 Gmail 樣本移除 `INBOX` 標籤。學員觀察為何「收到信箱異動通知」不保證應該啟動回信。

```bash
python3 -m unittest discover -s integrations/providers -p "test_*.py" -v
```

本練習以已取得、已關聯的純文字教材信為範圍。Gmail 使用完整的一頁 history，缺少內文、缺少對應的已取信結果或仍有下一頁時會回報錯誤。Outlook 使用綁定在單一租戶與單一信箱的 `created` 訂閱、含完整訊息 ID 的路徑，以及已取得的純文字本文。進階設計可把下一頁查詢、HTML/附件抽取、永久 ID 與多人信箱隔離拆成獨立練習。
