# 實務探索證據

> 本檔記錄主導代理（aidlc-pipeline-deploy-agent）檢查了什麼、推論了什麼、訪談如何定案，以及仍未解決的不確定之處。本次範圍（`mvp`）關閉協作代理，Step 3（支援代理盲審）略過，沒有任何貢獻檔；初稿由訪談定案。

## 參與者

- **aidlc-pipeline-deploy-agent**（主導，單獨作業）：撰寫初稿並完成最終整合。

## 檢查的來源

| 來源 | 檢查結果 |
|------|----------|
| `aidlc/spaces/default/intents/261217-rag-chatbot-web/aidlc-state.md` | Project Type：Greenfield；Scope：`mvp`；Test Strategy：Standard；Collaborators：off；Operation 階段全部略過；計畫包含 `ci-pipeline`（3.7）。 |
| `aidlc/spaces/default/memory/org.md` | 五個區段皆有框架預設值，作為訪談的建議答案使用。 |
| `aidlc/spaces/default/memory/team.md` | 五個區段皆為空，沒有已確認的實務，因此不是重跑（re-run）。 |
| `aidlc/spaces/default/memory/project.md` | 皆為空。 |
| `aidlc/spaces/default/memory/phases/inception.md` | Inception 階段護欄，對本階段的實務內容沒有額外限制。 |
| `.claude/scopes/aidlc-mvp.md` | `skeleton: on`，Walking Skeleton 預設開啟。 |
| 專案根目錄 | 沒有 `.git`（不是 git repository）、沒有應用程式碼、沒有 CI 設定、沒有 lint／格式化設定檔。 |
| `aidlc/spaces/default/knowledge/` | 沒有團隊自有知識文件。 |
| 構想階段產出（`ideation/scope-definition/scope-document.md`、`ideation/feasibility/constraint-register.md`） | 一人開發、期限今天（C-O1）、只在本機執行（C-T2）、使用 OpenAI 並從環境變數讀取金鑰（C-T3、C-T7）、技術選型未定（C-T8）、需 demo 並交付原始碼與說明文件（C-O4）、開發順序以「上傳 → 問答 → 出處」優先。 |

## 初稿推論

- **Way of Working**：沒有 git 歷史可推斷；採 `org.md` 預設的主幹開發與 `main`。單人且無遠端倉庫，直接推送可能比 pull request 實際。
- **Walking Skeleton**：`mvp` 預設開啟；範圍文件的價值優先順序對應到「上傳 → 問答 → 出處」細流程。
- **Testing Posture**：沒有既有測試；採 `org.md` 預設的 test-after，加上 `mvp` 的 80% 行覆蓋率與合併前執行 CI 下限。
- **Deployment**：staging／production 預設不適用於只在本機執行的專案。
- **Code Style**：技術選型未定，只能採「依語言慣例與專案設定檔」的原則。

## 訪談決定

訪談檔：`practices-discovery-questions.md`。六題皆選 A，彙整摘要經你確認「Looks correct」。

| 題目 | 決定 | 整合到 |
|------|------|--------|
| Q1 程式碼管理 | 用 git，只用 `main`，單人直接提交到 `main`，不走 pull request。 | Way of Working：`Integration branch: main`、`Changes reach main: by direct push`；進入 Construction 前須 `git init` 並在 `main` 建立初始 commit。 |
| Q2 走路骨架 | 要：先讓「上傳一份文件 → 勾選資料庫 → 提問 → 附出處的回答」端對端跑通。 | Walking Skeleton。 |
| Q3 測試 | test-after；使用該語言常見測試工具在本機執行；80% 行覆蓋率目標。 | Testing Posture：`Methodology: test-after`；無遠端 CI，以「每次提交到 `main` 前在本機跑完 lint + 測試 + 覆蓋率」滿足合併前 CI 要求；OpenAI 呼叫在測試中以 mock 取代。 |
| Q4 部署 | 不部署到伺服器；本機一個指令啟動，README 寫清楚步驟。 | Deployment：API 金鑰只從環境變數讀取；以 git 標籤作為 demo 前的回復點。 |
| Q5 程式碼風格 | 依語言慣例與常用工具（例如 Python 用 Black + Ruff、JavaScript 用 Prettier），工具在技術選型時定案。 | Code Style。 |
| Q6 硬性規定 | 沒有額外的硬性規定。 | `discovered-rules.md` 的 `## Mandated` 與 `## Forbidden` 皆為 `None.`。 |

## 仍未解決的不確定之處

- **git 尚未初始化**：專案目前不是 git repository。Construction 開始前必須執行 `git init` 並在 `main` 建立初始 commit，否則 AI-DLC 無法建立 Bolt 工作分支，也無法記錄 commit 雜湊。這是 Q1 選擇的直接結果，尚未執行。
- **工具名稱未定**：測試框架、覆蓋率工具、格式化與 lint 工具都依技術選型決定；目前文件中的工具名稱僅為範例。
- **驗證指令未定**：走路骨架的端對端驗證指令與「一個指令啟動」的實際指令，要在技術選型後決定，並由你核准。
- **80% 行覆蓋率與今天完成的時程**：你已接受此目標；若之後時程衝突，需要明確的決定（例如更換範圍），不能在後續階段悄悄降低。
- **冒煙測試項目**：目前只定了最低項目（上傳、勾選後提問並看到出處）；AI 備援、登入等功能加入後，冒煙測試項目應隨之擴充。
- **`ci-pipeline` 階段**：沒有遠端 CI 服務，此階段的產出預期為本機檢查指令（以及日後可用的設定檔），於該階段確認。
