# Gmail 草稿回饋與版本評估

這份進階練習把 Codex 每日分類與擬稿的回饋，接到工作坊的離線評估及 LangGraph 流程。練習只使用本 repo 的合成資料。先完成學員手冊的[分類評估](workshop.md#08衡量分類與不同錯誤的代價)與[人工覆核實驗](../integrations/langgraph/README.md)。

## 從草稿事件取得評估線索

[合成回饋 JSONL](../examples/codex-gmail-feedback.synthetic.jsonl)採每日流程的匯出欄位。每列代表一封來源信，含最初與目前的 Gmail 分類、工作結果、分類更正和草稿事件。`source_id`、`thread_id`、草稿修訂 ID 及時間都為示例。Gmail 更新草稿時會替換內層 `Message.id`，匯出保留換版前後的 ID，外層的 `Draft.id` 則留在本機對帳表。只有完整分頁的草稿清單才能據以記錄 `missing`。 [Gmail 草稿生命週期](https://developers.google.com/workspace/gmail/api/guides/drafts)

| 回饋紀錄 | 評估資料如何使用 |
| --- | --- |
| `revision_changed`／`revision_note` | 用於統計及人工抽樣。前後訊息 ID 佐證草稿換版，單靠事件無法辨識操作者或修改原因。 |
| `missing`／`reappeared` | 保留觀測狀態。寄送、刪除與其他原因需要額外證據。 |
| `classification_corrections` | 保存所觀測到的標籤前後值，交由有權限的標註者核對。 |
| `user_feedback` | 保存使用者明示的分類或修改理由。納入標準答案前核對範圍、上下文和用語。 |

資料以「尚未確認」為預設。必要欄位不全時送人工標註；寄送狀態無法確認時保留未知。像 `source_demo_002` 有修訂紀錄，之後不再出現在草稿匣，報告可記為「觀測到改稿，後續缺席」。`source_demo_001` 有 `reply → human` 及明示的分類修正，適合由標註者查看合成案例並確認「涉及更換收款帳戶，採 `notify/finance`」。

## 把分類回饋轉成可重播案例

工作坊用 [`route` 和 `kind`](../src/ambient_email/core.py) 分別表達處理動作及郵件意圖。Codex Gmail 標籤還承載期限與收件匣狀態，匯入時保留原分類及修正來源，逐例標註預期動作與意圖。

| Gmail 分類 | 在工作坊判斷的例子 |
| --- | --- |
| `reply`／`today` | 能安全回覆的進度或會議信可標 `draft/progress` 或 `draft/meeting`。若有高風險或資訊不足，標 `notify` 並依內容選 `kind`。 |
| `waiting`／`reference` | 例如已確認為無須回覆的電子報可標 `ignore/newsletter`。等待對方是狀態，仍須查明業務類型與是否需要提醒。 |
| `human` | 高風險帳戶異動可標 `notify/finance`；緊急停機可標 `notify/urgent`。 |

合成回饋匯出只含中繼資料，評估分類仍需要一份獨立且人工已標註的**合成信件**。在 `eval --cases` 中，每筆需要 `subject`、`body`、`route`、`kind`，可參考[內建標註案例](../src/ambient_email/data/triage_cases.jsonl)。例如把 `source_demo_001` 的理由寫成一封虛構郵件，主旨為「更新收款帳戶」，內文為「請確認下批款項是否改匯至新帳戶」，預期 `route=notify`、`kind=finance`。保留來源關聯於教學筆記即可。

使用自有環境做私下評估時，原始匯出可能含真實來源、對話、修訂 ID 及去識別摘要。`is_fixture` 只區分測試紀錄。對外資料以另造合成案例為準，排除真實姓名、地址、時間、引用、識別碼與附件。若需要外部評估平台，先確認該環境允許的資料欄位。 [LangSmith 資料集管理](https://docs.langchain.com/langsmith/manage-datasets) · [追蹤資料遮蔽](https://docs.langchain.com/langsmith/mask-inputs-outputs)

## 固定資料集，比較候選版本

1. **依對話分組。** 用開發集整理重複失敗與提出改法。用版本化的保留集比較，將同一對話及轉寄變體分到同一集合。高風險合成集每次都重跑。
2. **用相同案例比較兩版。** 先保存基線和候選版的模型、規則、工具、資料集與評分版本。對每封信比較預期及實際 `route`／`kind`，也標記漏提醒與錯誤忽略。擴大試辦再按意圖或語言報告各類分數、擬稿 precision、人工覆核 recall 及母數。草稿事實一致性可做盲評，規則測試仍負責外部動作。
3. **先跑必過案例。** 遇到越權寫入、錯誤收件者或對話、跨信箱資訊、重複草稿、敏感資訊外流，任一指定案例失敗就暫停啟用。整合測試使用假的郵件工具與合成信件。評估少量案例時一併報告未涵蓋的範圍。

可先保留工作坊原本的離線基線。`python3 -m ambient_email eval` 使用內建測例。`python3 -m ambient_email eval --cases examples/challenge-cases.jsonl` 使用挑戰案例，並以失敗代碼指出仍有落差。正式的成對比較將基線與候選對齊同一批保留案例，必要時可用 LangSmith 管理實驗。 [LangSmith Evaluation 類型](https://docs.langchain.com/langsmith/evaluation-types) · [比較實驗結果](https://docs.langchain.com/langsmith/compare-experiment-results)

## 從回饋產生改法並保留回退

執行流程固定讀取已啟用的設定。獨立的改進流程從開發集與已確認回饋聚合失敗，提出提示詞、分類規則、檢索或測例的候選修訂。只在獨立評估環境讀取保留集與答案，回報候選分數及失敗類型。單一郵件的日期、收件人與承諾保留在原案件。格式偏好需由當事人確認作用範圍。

候選先過成對比較和必過案例，再用同樣輸入做影子測試，只記錄差異。由指定人員批准後在受控範圍試用，記下生效版本與回退指標。回退時讓新工作轉回前一版，另外清點已落地草稿及等待人工的案件，保留人工編輯。以 LangGraph 串接時，每次執行所用的設定隨 checkpoint 保存，可核對恢復中的工作。 [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence)
