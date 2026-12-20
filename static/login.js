// Login page. A separate file, not an inline <script>: the Content-Security-Policy only runs this site's own files.
const form = document.getElementById("login-form");
const errorEl = document.getElementById("login-error");
const btn = document.getElementById("login-btn");
document.getElementById("username").focus();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorEl.textContent = "";
  const username = form.username.value.trim();
  const password = form.password.value;
  if (!username || !password) {
    errorEl.textContent = "請輸入帳號和密碼。";
    (username ? form.password : form.username).focus();
    return;
  }
  btn.disabled = true;
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      window.location.href = "/";
      return;
    }
    errorEl.textContent = data.error || "登入失敗，請再試一次。";
    form.password.value = "";
    form.password.focus();
  } catch {
    errorEl.textContent = "無法連線到伺服器，請確認服務已啟動。";
  } finally {
    btn.disabled = false;
  }
});
