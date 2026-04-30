import { NavLink, useNavigate } from "react-router-dom";
import api from "../api/client";
import { useAuthStore } from "../store/auth";
import { useTheme } from "../hooks/useTheme";

export default function Layout({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);
  const navigate = useNavigate();
  const theme = useTheme();

  const handleLogout = async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      clearAuth();
      navigate("/login", { replace: true });
    }
  };

  return (
    <div className="layout">
      <header className="topbar">
        <div className="topbar-left">
          <span className="logo">Family NAS</span>
        </div>
        <nav className="topbar-nav">
          <NavLink to="/files">Files</NavLink>
          <NavLink to="/videos">Videos</NavLink>
          <NavLink to="/photos">Photos</NavLink>
          <NavLink to="/duplicates">Duplicates</NavLink>
          {user?.is_admin && <NavLink to="/admin">Admin</NavLink>}
        </nav>
        <div className="topbar-right">
          <button className="theme-toggle" onClick={theme.toggle} title="Toggle theme">
            {theme.dark ? "\u2600\uFE0F" : "\uD83C\uDF19"}
          </button>
          <span className="user-name">{user?.display_name}</span>
          <button className="logout-btn" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </header>
      <main className="content">{children}</main>
      <nav className="bottom-nav">
        <NavLink to="/files">Files</NavLink>
        <NavLink to="/videos">Videos</NavLink>
        <NavLink to="/photos">Photos</NavLink>
        <NavLink to="/duplicates">Duplicates</NavLink>
        {user?.is_admin && <NavLink to="/admin">Admin</NavLink>}
      </nav>
    </div>
  );
}
