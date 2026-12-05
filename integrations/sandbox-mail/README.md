# 在自己的測試信箱建立、讀取與寄出一封信

這個選修實驗使用 Python 標準庫呼叫 Gmail 或 Microsoft Graph。收件人固定是 token 所屬的本人；正文採用程式內固定的教學文字。可親自從供應商介面開啟草稿。核心 CLI 與 LangGraph 的模擬核准維持在本機，這裡是獨立的外部服務驗收範例。

## 取得可用的測試身分

| 供應商 | 測試帳號的準備 | 本實驗需要的 delegated 權限組合 |
| --- | --- | --- |
| Gmail | 在自己的測試專案啟用 Gmail API，完成使用者同意，透過既有的授權流程取得短效 access token。 | `gmail.compose` 用於草稿與寄送，另需 `gmail.readonly` 讀帳戶身分與原始草稿，或依官方文件選擇覆蓋這些操作的權限。 |
| Outlook | 在自己的 Entra 測試租戶使用 delegated OAuth，或使用已獲准的 Graph 測試工具。確認 token 的 audience 為 Microsoft Graph。 | `User.Read` 查本人，`Mail.ReadWrite` 管理草稿，`Mail.Send` 寄出。 |

完整 scope 及帳戶限制見 [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)、[Google 的 Python 授權快速入門](https://developers.google.com/workspace/gmail/api/quickstart/python)、[Microsoft Graph permissions](https://learn.microsoft.com/en-us/graph/permissions-reference)、[Graph delegated access](https://learn.microsoft.com/en-us/graph/auth-v2-user)。設定環境變數 `WORKSHOP_MAIL_TOKEN`。可用祕密管理器注入，或在 Bash 執行 `read -rsp 'Access token: ' WORKSHOP_MAIL_TOKEN` 後執行 `export WORKSHOP_MAIL_TOKEN`。Token 不是帳號密碼，取得授權和更新 token 由自己的 OAuth 工具負責。

## 一次驗收

從 Repo 根目錄執行，以下以 Gmail 為例；Outlook 把第一個參數換成 `outlook`。同一組指令在同一目錄執行，或每次用相同 `--journal`。若要重做，先完成上一筆的核對，再選全新的 run ID。

~~~bash
python3 integrations/sandbox-mail/mailbox.py gmail draft --run class-01
python3 integrations/sandbox-mail/mailbox.py gmail inspect --run class-01
python3 integrations/sandbox-mail/mailbox.py gmail status --run class-01
~~~

登入自己的測試信箱，在草稿夾找 `[Ambient Workshop] class-01`，核對主旨、唯一收件人和內文。要保留草稿，可以到此結束。需要測試真正寄送時，將下一行的地址換成 **inspect 顯示的本人地址**。執行會使用外部寄信 API。在這段驗收期間請獨佔測試帳戶，避免其他郵件客戶端在程式核對草稿和提交寄送之間改動內容。

~~~bash
python3 integrations/sandbox-mail/mailbox.py gmail send --run class-01 --confirm-to learner@example.test
~~~

程式會重新向供應商讀取草稿，再核對收件人、主旨與內文。送出請求前先把工作標為 `sending_unknown`，多人同時執行時，只有取得該筆工作的程序能寄送。供應商受理後記為 `accepted`。請前往自己的收件匣核對是否收到。建立草稿或寄送途中斷線時，狀態可能停在 `creating` 或 `sending_unknown`。此時使用相同主旨查遠端草稿、寄件備份和本人收件匣以對帳，保留本機 journal。新建另一筆 run 無法釐清上一筆是否已寄出。

這份教材發行前執行了本機交易與模擬 HTTP 測試。測試租戶的 API 授權、網路連線、遠端草稿與收件結果需由該帳號實測。程式不負責訂閱信箱，也不接受任意收件人或真實客戶郵件。

~~~bash
python3 -m unittest discover -s integrations/sandbox-mail -v
~~~

API 參考：[Gmail Drafts](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts)、[Graph 建立草稿](https://learn.microsoft.com/en-us/graph/api/user-post-messages?view=graph-rest-1.0)、[Graph 讀取郵件](https://learn.microsoft.com/en-us/graph/api/message-get?view=graph-rest-1.0)、[Graph 寄出草稿](https://learn.microsoft.com/en-us/graph/api/message-send?view=graph-rest-1.0)。
