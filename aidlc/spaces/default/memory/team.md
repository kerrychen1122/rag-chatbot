# Team-Level Rules

> This team's affirmed practices and corrections. Loaded after `org.md` as
> strict-additive guidance.
> Populated by the practices-discovery affirmation gate. Edit at the gate,
> not directly.

## Way of Working

我們用 git 管理程式碼，只有一條主分支 `main`。開發者只有一人，直接提交到 `main`，不走 pull request，也不保留長期分支。

- **Integration branch**: main
- **Changes reach main**: by direct push
- 採主幹開發（trunk-based）。AI-DLC 在 Construction 階段為 Bolt 建立的短期工作分支，完成後在本機合併回 `main`（一個 Bolt 對應 `main` 上的一個 squash commit），不經 pull request。
- 你自己要求的 commit 直接落在你當下所在的分支上。
- 專案目前還不是 git repository。進入 Construction 之前，必須先執行 `git init`，並在 `main` 上建立初始 commit；這是選擇使用 git 的必要前提，AI-DLC 的 Bolt 工作分支也需要它。
- 目前沒有遠端倉庫；「直接推送」在此指直接提交到本機的 `main`。

## Walking Skeleton

我們先做一條從頭到尾跑得通的最小版本，證明各部分接得起來，再補上其他功能。

- 第一條細流程：上傳一份文件 → 勾選資料庫 → 提問 → 得到附出處文件的回答，整條端對端跑通。
- 其餘功能（AI 備援、其他資料庫、登入等）在細流程驗證並經你核准後才依序加入。
- 細流程以一個你同意的驗證指令證明真的跑得通（實際指令在技術選型後決定），再由你核准。

## Testing Posture

測試是每個 Bolt 的交付物之一。

- **Methodology**: test-after
- **Methodology evidence**: 訪談 Q3 選 A：先寫功能、再補該層的測試。理由是期限為今天，先實作再補測試最省時間；專案沒有既有測試可供推斷其他做法。
- **Ordering**: 每完成一個可測試的層（例如文件切分與檢索、問答 API、登入），就立刻為該層撰寫並執行測試，通過後才進入下一層。
- 使用所選語言常見的測試工具，在本機執行；實際框架與覆蓋率工具在技術選型時決定。
- 覆蓋率目標：80% 行覆蓋率（`mvp` 範圍下限）。此下限只能加嚴、不能為了讓步驟通過而放寬。
- 沒有遠端 CI 服務。「合併前執行 CI」以本機執行完整檢查來滿足：每次提交到 `main` 之前，先在本機跑完 lint + 全部測試 + 覆蓋率檢查，全部通過才提交。
- 測試量依目前的 Test Strategy（Standard）決定。
- 呼叫 OpenAI 的部分在測試中一律以替身（mock）取代；測試不需要真的 API 金鑰，也不產生費用。

## Guard Policy

<!-- Affirmed by the team. Mode: strict, relaxed, or off. Strict here holds for every intent, whatever one person asks in chat; relaxed or off here applies to every intent whose policy came from its scope, unless project.md or the person sets another; changing this line changes it. A section under the retired Change Control heading, written by an earlier release, is still read. -->

## Deployment

我們不部署到任何伺服器或雲端，也沒有 staging／production 環境；`org.md` 預設的「合併即部署到 staging、production 需人工核准」不適用。

- 在本機用一個指令啟動整個服務，README 寫清楚安裝與啟動步驟。
- OpenAI API 金鑰只從環境變數讀取，不寫入程式碼，也不提交到版本控制。
- 「交付」的定義：依 README 在本機啟動服務，並通過冒煙測試（至少：上傳一份文件、勾選資料庫後提問並看到出處）。
- 回復方式：demo 前在 `main` 上打一個 git 標籤（例如 `demo-v1`），出問題時回到該標籤。

## Code Style

我們遵循所選語言的慣例與常用工具，不另訂專案層級的風格規範。

- 格式化與 lint 工具在技術選型時一併定案，例如 Python 用 Black + Ruff、JavaScript 用 Prettier；設定檔放在專案根目錄。
- 命名遵循語言慣用寫法（Python 用 snake_case，JS/TS 用 camelCase）。
- lint 屬於每次提交前的本機完整檢查，有錯誤就不提交。
- AI 提出風格建議時，先讀專案的 linter 設定，只在 linter 沒有涵蓋時才提出。
## Forbidden

<!-- Team-specific forbidden patterns -->

## Mandated

<!-- Team-specific mandates -->

## Corrections

<!-- Self-learning loop appends here. -->
