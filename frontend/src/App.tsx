import { useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import api from "./api/client";
import { useAuthStore } from "./store/auth";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Files from "./pages/Files";
import Photos from "./pages/Photos";
import Videos from "./pages/Videos";
import Admin from "./pages/Admin";
import Duplicates from "./pages/Duplicates";

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const ready = useAuthStore((s) => s.ready);
  const user = useAuthStore((s) => s.user);

  if (!ready) {
    return <div className="app-loading">Loading...</div>;
  }

  return user ? <>{children}</> : <Navigate to="/login" replace />;
}

export default function App() {
  const user = useAuthStore((s) => s.user);
  const ready = useAuthStore((s) => s.ready);
  const setUser = useAuthStore((s) => s.setUser);
  const setReady = useAuthStore((s) => s.setReady);
  const clearAuth = useAuthStore((s) => s.clearAuth);

  useEffect(() => {
    let active = true;

    api
      .get("/auth/me")
      .then(({ data }) => {
        if (active) setUser(data);
      })
      .catch(() => {
        if (active) clearAuth();
      })
      .finally(() => {
        if (active) setReady(true);
      });

    return () => {
      active = false;
    };
  }, [clearAuth, setReady, setUser]);

  if (!ready) {
    return <div className="app-loading">Loading...</div>;
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/files" replace /> : <Login />} />
        <Route
          path="/*"
          element={
            <PrivateRoute>
              <Layout>
                <Routes>
                  <Route path="/" element={<Navigate to="/files" replace />} />
                  <Route path="/files/*" element={<Files />} />
                  <Route path="/photos/*" element={<Photos />} />
                  <Route path="/videos/*" element={<Videos />} />
                  <Route path="/duplicates" element={<Duplicates />} />
                  <Route path="/admin" element={<Admin />} />
                </Routes>
              </Layout>
            </PrivateRoute>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}
