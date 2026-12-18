# 使用者故事評估

上游依據：`inception/requirements-analysis/requirements.md`（requirements）、`inception/practices-discovery/team-practices.md`（team-practices）

- **決定**：Execute（執行）
- **理由**：這是有使用者介面的網頁，包含登入、文件管理、問答與 AI 備援四個功能區，每個都有使用者看得到的行為與錯誤情境（requirements FR1～FR4）。把需求寫成故事和驗收條件，可以直接拿來寫測試，對應團隊 80% 覆蓋率與先寫功能再補測試的做法（team-practices Testing Posture）。
- **考量因素**：新專案、全部是面向使用者的功能、商業規則中等複雜（相關度門檻、AI 備援判斷、只查勾選資料庫）。只有一位使用者，所以人物角色很少。
- **最能發揮價值的地方**：
  - 「只從勾選的資料庫回答」與「找不到時改用 AI 並標註」的驗收條件，這是 demo 的核心。
  - 上傳時的錯誤情境（格式、大小、沒有文字的 PDF）。
- **協作方式**：這次由產品經理獨自撰寫，沒有其他專家協作，之後由產品負責人審查。
