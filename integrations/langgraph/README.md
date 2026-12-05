# 用 LangGraph 接回昨天停在一半的草稿

你是今天的審核者。昨天同事收到三封信：一封電子報、一封要求變更收款帳戶、一封詢問晨星專案進度。同事處理到一半關掉終端機。你要能指出哪一封值得提醒、哪一封正在等你，以及你核准的文字存在哪裡。

本練習使用真正的 LangGraph `StateGraph`、`interrupt()`、`Command(resume=...)` 和 SQLite checkpointer。信件來自 [三封合成信](../../examples/inbox.jsonl)，分類及回覆範本沿用 [核心 Python 模組](../../src/ambient_email/core.py)。結果存在 `workshop-graph.sqlite3`；這個練習的核准範圍是草稿，最後狀態為 `approved`。要練習核准後如何寫進本機模擬寄件匣，請走 [核心 CLI 實驗](../../docs/workshop.md)。

## 從 Repo 根目錄安裝

建議使用 Python 3.11 或 3.12。已啟用虛擬環境的學員，可從安裝指令接續。首次下載套件需要網路，安裝後的三封信均可離線操作。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pip install -r integrations/langgraph/requirements.txt
```

Windows PowerShell 可用 `py -3 -m venv .venv` 建立環境。若無法啟用環境，直接使用 `.venv\Scripts\python.exe` 取代後續每條指令開頭的 `python`。

## 第一輪．先預測三封信要往哪裡走

先閱讀信件主旨，為每一封選 `ignore`、`notify` 或 `draft`，再執行下列三行。每一行都是新的 Python 程序。

```bash
python integrations/langgraph/lab.py start demo-001
python integrations/langgraph/lab.py start demo-002
python integrations/langgraph/lab.py start demo-003
```

| 信件 | 判斷依據 | 執行後該觀察的欄位 |
|---|---|---|
| demo-001 | 摘要訂閱含「電子報」 | `route=ignore`，`next=[]`。 |
| demo-002 | 來信要求變更收款帳戶 | `route=notify`，`next=[]`。這裡記錄提醒需求。 |
| demo-003 | 客戶詢問專案進度，信裡沒有完成日期 | `route=draft`、`status=awaiting_review`、`next=["human_review"]`，畫面列出草稿及對象。 |

**學員交付**：找出分類節點的條件分支，說明若所有 `notify` 都走草稿流程，第二封信會受到什麼影響。接著檢查第三封是否承諾了來信沒有提供的日期。

## 第二輪．換一個終端機接手審稿

關掉終端機後重新開啟，回到相同 Repo 根目錄並啟用同一虛擬環境。第一行會顯示原草稿，第二行將你的修訂連同核准決定送回同一個 thread。

```bash
python integrations/langgraph/lab.py show demo-003
python integrations/langgraph/lab.py review demo-003 approve --text "您好，請問這次想優先了解哪一個里程碑？我會向負責人確認後回覆。"
python integrations/langgraph/lab.py show demo-003
```

最後一次查詢應同時保留原始 `draft` 與 `approved_text`，且 `status=approved`、`next=[]`。如果再審核一次，CLI 會回報目前沒有待審草稿。接著用另一個資料庫練習退回：

```bash
python integrations/langgraph/lab.py --db graph-reject.sqlite3 start demo-003
python integrations/langgraph/lab.py --db graph-reject.sqlite3 review demo-003 reject
```

退回後 `status=rejected`，輸出中沒有 `approved_text`。程式使用信箱與訊息 ID 組合出 thread ID，SQLite 保存了當下狀態及下一個節點。重新執行 `start` 會顯示既有結果。以新的 `--db` 路徑可保留原本的實驗紀錄並重做一輪。

## 第三輪．一步一步改流程

1. **練分流**。在 [對應測試](test_graph.py) 加一封主旨同時有「電子報」與「收款帳戶」的信。先寫下應該抵達的路徑，再執行測試。打開 [分類函式](../../src/ambient_email/core.py)，找出決定優先順序的那一行。
2. **練審核資訊**。打開 [流程實作](lab.py)，在 `human_review` 傳給 `interrupt()` 的內容加上主旨，再對測試中的 `pending["subject"]` 寫斷言。改用新的 SQLite 路徑開始，讓新工作流程從頭建立。
3. **練恢復**。閱讀 `test_edit_and_approve_after_reopen`，指出第一次和第二次 `SqliteSaver` 開啟了什麼檔案。試著把第二個 thread ID 換掉，觀察為何找不到原本的待審工作，再改回。作答時交出你看到的 `status`、`next` 和 `approved_text`。
4. **練設計**。將組內一位同學當成收件人。請他只看 `approved_text`，圈出每個事實承諾。若希望某一段能提供確切進度，請列出系統還需要讀取的權威資料欄位。

執行真正的 LangGraph 測試：

```bash
python -m unittest discover -s integrations/langgraph -p "test_*.py" -v
```

測試涵蓋分流、核准前暫停、開啟同一個 SQLite 檔案續跑、退回，以及產稿節點的呼叫次數。若安裝下一節的選修套件，也會用固定假模型測試完整 LangChain prompt → chat model → 文字解析鏈。這些測試使用暫存資料庫。

## 選修．用 LangChain 連到模型產稿

先安裝下列依賴，再透過你慣用的憑證管理方式把 `OPENAI_API_KEY` 提供給本機程序。請將 `YOUR_MODEL_ID` 換成自己帳號可用的模型 ID。此步驟會將教材中的合成信件主旨、內文與範本送到 OpenAI API，可能產生模型費用。選用新的資料庫可以清楚對照兩次執行。

```bash
python -m pip install -r integrations/langgraph/requirements-model.txt
python integrations/langgraph/lab.py --db graph-model.sqlite3 start demo-003 --model YOUR_MODEL_ID
python integrations/langgraph/lab.py --db graph-model.sqlite3 show demo-003
python integrations/langgraph/lab.py --db graph-model.sqlite3 review demo-003 approve
```

[流程實作](lab.py) 的 `model_draft` 把 `ChatPromptTemplate`、`ChatOpenAI` 和 `StrOutputParser` 串起來。進度、時程及下一步均須由審核者查證。比較不同稿件時，可記錄三欄：「使用了信裡的哪些事實」、「是否新增無依據的承諾」與「審核者需要修改哪些字」。同一個 thread 已完成產稿後，審核時會使用 checkpoint 中保存的版本。

## 問題排除

| 看到什麼 | 如何定位 |
|---|---|
| 找不到 `ambient_email` 或 `langgraph` | 在 Repo 根目錄用同一個 `python -m pip` 安裝根套件與此練習的 requirements，檢查 `python -c "import sys; print(sys.executable)"`。 |
| `show` 說信件還沒執行 | 確認目前資料夾、`--db` 路徑及訊息 ID 與 `start` 相同。 |
| 開啟新終端機後拿到舊草稿 | 這正是持久化 checkpoint 的結果。用不同的資料庫檔名執行新的模型或範本實驗。 |
| 模型產稿失敗 | 確認該 API Key 可用、具備所選模型權限，以及模型服務可連線，再重跑同一條 `start` 以接回未完成的節點。要用固定範本完成練習，可選新資料庫並省略 `--model`。 |

官方延伸閱讀：[LangGraph 中斷與續跑](https://docs.langchain.com/oss/python/langgraph/interrupts)、[SQLite checkpointer](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver)、[LangChain 的 OpenAI 模型整合](https://docs.langchain.com/oss/python/integrations/chat/openai)。
