import type { FormEvent, ReactNode } from 'react';

// The signed-out screens: a short wait while a saved login is restored, then the login form.
export default function LoginScreen({
  restoring,
  register,
  busy,
  notice,
  offlineBar,
  onSubmit,
  onToggleRegister,
}: {
  restoring: boolean;
  register: boolean;
  busy: boolean;
  notice: string;
  offlineBar: ReactNode;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onToggleRegister: () => void;
}) {
  if (restoring)
    return (
      <main className="login">
        <div className="wordmark">
          SoloMeal<span>一人食，也认真吃</span>
        </div>
        <p className="muted" role="status">
          正在恢复登录…
        </p>
        {offlineBar}
      </main>
    );
  return (
    <main className="login">
      <div className="wordmark">
        SoloMeal<span>一人食，也认真吃</span>
      </div>
      <section className="login-card">
        <p className="eyebrow">我的厨房</p>
        <h1>{register ? '建立你的厨房' : '欢迎回来'}</h1>
        <p className="muted">记住冰箱里有什么，从下一顿饭开始。</p>
        <form onSubmit={onSubmit}>
          <label>
            用户名
            <input
              name="username"
              required
              minLength={3}
              maxLength={64}
              pattern="[A-Za-z0-9_]+"
              autoComplete="username"
              placeholder="字母、数字或下划线"
            />
          </label>
          <label>
            密码
            <input
              name="password"
              type="password"
              required
              minLength={10}
              maxLength={128}
              autoComplete={register ? 'new-password' : 'current-password'}
              placeholder="至少 10 个字符"
            />
          </label>
          <button disabled={busy}>{busy ? '正在处理…' : register ? '创建账号' : '登录'}</button>
        </form>
        <button className="text-button" onClick={onToggleRegister}>
          {register ? '已有账号？登录' : '第一次使用？创建账号'}
        </button>
        <p role="alert" className="error">
          {notice}
        </p>
      </section>
      {offlineBar}
    </main>
  );
}
