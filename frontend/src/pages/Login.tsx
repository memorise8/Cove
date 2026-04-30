import { useEffect, useState, FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import api from "../api/client";
import { useAuthStore } from "../store/auth";
import { useTheme } from "../hooks/useTheme";

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [autoTrying, setAutoTrying] = useState(true);
  const setUser = useAuthStore((s) => s.setUser);
  const navigate = useNavigate();

  // Tailscale 신원 자동 로그인 (사이드카가 부착한 헤더가 있을 때만 성공)
  // raw fetch 사용 — axios 401 인터셉터의 logout/redirect 부수효과 회피
  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/tailscale", {
      method: "POST",
      credentials: "include",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(async (res) => {
        if (cancelled || !res.ok) return;
        const data = await res.json();
        setUser(data);
        navigate("/files", { replace: true });
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setAutoTrying(false);
      });
    return () => {
      cancelled = true;
    };
  }, [navigate, setUser]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const { data } = await api.post("/auth/login", { username, password });
      setUser(data);
      navigate("/files", { replace: true });
    } catch (err: any) {
      setError(err.response?.data?.detail || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const theme = useTheme();

  return (
    <div className="login-page">
      <button className="theme-toggle login-theme-toggle" onClick={theme.toggle} title="Toggle theme">
        {theme.dark ? "\u2600\uFE0F" : "\uD83C\uDF19"}
      </button>
      <form className="login-form" onSubmit={handleSubmit}>
        <h1>Cove</h1>
        {autoTrying && <div className="info-msg">Tailscale 신원 확인 중…</div>}
        {error && <div className="error-msg">{error}</div>}
        <input
          type="text"
          placeholder="Username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoFocus
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <button type="submit" disabled={loading}>
          {loading ? "Logging in..." : "Login"}
        </button>
      </form>
    </div>
  );
}
