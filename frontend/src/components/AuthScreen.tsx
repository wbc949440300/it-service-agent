import { useState, type FormEvent } from "react";
import { ArrowRight, LockKeyhole } from "lucide-react";
import { api, storeToken } from "../api";
import type { User } from "../types";

export function AuthScreen({ onAuthenticated }: { onAuthenticated: (user: User) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const email = String(form.get("email"));
      const password = String(form.get("password"));
      if (mode === "register") {
        await api.register({
          email,
          password,
          full_name: String(form.get("full_name")),
          department: String(form.get("department") || "") || undefined,
        });
      }
      const result = await api.login(email, password);
      storeToken(result.access_token);
      onAuthenticated(result.user);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "登录失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-brand">
        <div className="brand-mark"><span>IT</span></div>
        <div>
          <h1>IT Service Desk</h1>
          <p>企业服务请求与审批工作台</p>
        </div>
      </section>
      <section className="auth-panel" aria-labelledby="auth-title">
        <LockKeyhole size={22} aria-hidden="true" />
        <h2 id="auth-title">{mode === "login" ? "登录工作台" : "创建申请人账号"}</h2>
        <form onSubmit={submit}>
          {mode === "register" ? (
            <div className="field-row">
              <label>姓名<input name="full_name" required maxLength={100} /></label>
              <label>部门<input name="department" maxLength={100} /></label>
            </div>
          ) : null}
          <label>邮箱<input name="email" type="email" autoComplete="email" required /></label>
          <label>密码<input name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={mode === "register" ? 12 : 1} required /></label>
          {error ? <p className="form-error" role="alert">{error}</p> : null}
          <button className="primary-button" disabled={busy}>
            {busy ? "处理中" : mode === "login" ? "登录" : "注册并登录"}
            <ArrowRight size={16} />
          </button>
        </form>
        <button className="text-button" type="button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
          {mode === "login" ? "没有账号？创建账号" : "已有账号？返回登录"}
        </button>
      </section>
    </main>
  );
}
