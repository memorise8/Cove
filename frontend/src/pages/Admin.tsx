import { useEffect, useState } from "react";
import api from "../api/client";
import { useAuthStore } from "../store/auth";

interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  is_admin: boolean;
  is_active: boolean;
  storage_quota_mb: number;
  storage_used_bytes: number | null;
  samba_enabled: boolean;
  samba_username: string;
  tailscale_login: string | null;
}

interface ActivityInfo {
  id: number;
  username: string;
  action: string;
  target_path: string | null;
  timestamp: string;
}

interface SharedGrantInfo {
  id: number;
  user_id: number;
  username: string;
  path_prefix: string;
  created_at: string;
}

interface FileIndexRebuildInfo {
  scopes_rebuilt: number;
  files_indexed: number;
}

export default function Admin() {
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [activities, setActivities] = useState<ActivityInfo[]>([]);
  const [sharedGrants, setSharedGrants] = useState<SharedGrantInfo[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    username: "",
    display_name: "",
    password: "",
    is_admin: false,
    storage_quota_mb: 10240,
    tailscale_login: "",
  });
  const [grantForm, setGrantForm] = useState({
    user_id: "",
    path_prefix: "",
  });
  const [rebuildingIndex, setRebuildingIndex] = useState(false);
  const [rebuildResult, setRebuildResult] = useState<FileIndexRebuildInfo | null>(null);
  const currentUser = useAuthStore((s) => s.user);

  const load = async () => {
    const [usersResponse, activitiesResponse, grantsResponse] = await Promise.all([
      api.get("/admin/users"),
      api.get("/admin/activities", { params: { limit: 20 } }),
      api.get("/admin/shared-grants"),
    ]);
    setUsers(usersResponse.data);
    setActivities(activitiesResponse.data);
    setSharedGrants(grantsResponse.data);
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async () => {
    const payload = { ...form, tailscale_login: form.tailscale_login.trim() || null };
    await api.post("/admin/users", payload);
    setForm({ username: "", display_name: "", password: "", is_admin: false, storage_quota_mb: 10240, tailscale_login: "" });
    setShowForm(false);
    load();
  };

  const setTailscaleLogin = async (u: UserInfo) => {
    const raw = prompt(
      `Tailscale 로그인(이메일) for ${u.username}\n빈 값으로 두면 매핑 해제:`,
      u.tailscale_login || ""
    );
    if (raw === null) return;
    await api.put(`/admin/users/${u.id}`, { tailscale_login: raw.trim() });
    load();
  };

  const toggleActive = async (u: UserInfo) => {
    await api.put(`/admin/users/${u.id}`, { is_active: !u.is_active });
    load();
  };

  const handleDelete = async (u: UserInfo) => {
    if (!confirm(`Delete user "${u.username}"?`)) return;
    await api.delete(`/admin/users/${u.id}`);
    load();
  };

  const resetPassword = async (u: UserInfo) => {
    const pw = prompt(`New password for ${u.username}:`);
    if (!pw) return;
    await api.put(`/admin/users/${u.id}`, { password: pw });
    alert("Password reset");
  };

  const formatUsage = (bytes: number | null) => {
    if (bytes === null) return "Syncing";
    if (bytes === 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(1024));
    return `${(bytes / Math.pow(1024, i)).toFixed(i > 0 ? 1 : 0)} ${units[i]}`;
  };

  const updateQuota = async (u: UserInfo) => {
    if (u.is_admin) {
      alert("Admins always have unlimited quota.");
      return;
    }
    const raw = prompt(`New quota in MB for ${u.username} (0 = unlimited):`, String(u.storage_quota_mb));
    if (raw === null) return;
    const quota = Number(raw);
    if (!Number.isFinite(quota) || quota < 0 || !Number.isInteger(quota)) {
      alert("Quota must be a non-negative integer.");
      return;
    }
    await api.put(`/admin/users/${u.id}`, { storage_quota_mb: quota });
    load();
  };

  const enableSamba = async (u: UserInfo) => {
    if (!u.is_active) {
      alert("Enable the user first.");
      return;
    }
    const pw = prompt(`New Samba password for ${u.username} (${u.samba_username}):`);
    if (!pw) return;
    await api.post(`/admin/users/${u.id}/samba/enable`, { password: pw });
    alert(`Samba enabled. Login account: ${u.samba_username}`);
    load();
  };

  const resetSambaPassword = async (u: UserInfo) => {
    const pw = prompt(`New Samba password for ${u.username} (${u.samba_username}):`);
    if (!pw) return;
    await api.post(`/admin/users/${u.id}/samba/password`, { password: pw });
    alert("Samba password updated");
  };

  const disableSamba = async (u: UserInfo) => {
    if (!confirm(`Disable Samba access for ${u.username}?`)) return;
    await api.post(`/admin/users/${u.id}/samba/disable`);
    load();
  };

  const createSharedGrant = async () => {
    if (!grantForm.user_id || !grantForm.path_prefix.trim()) return;
    await api.post("/admin/shared-grants", {
      user_id: Number(grantForm.user_id),
      path_prefix: grantForm.path_prefix,
    });
    setGrantForm({ user_id: "", path_prefix: "" });
    load();
  };

  const deleteSharedGrant = async (grant: SharedGrantInfo) => {
    if (!confirm(`Remove shared access for ${grant.username} on ${grant.path_prefix}?`)) return;
    await api.delete(`/admin/shared-grants/${grant.id}`);
    load();
  };

  const rebuildFileIndex = async () => {
    setRebuildingIndex(true);
    try {
      const { data } = await api.post<FileIndexRebuildInfo>("/admin/file-index/rebuild");
      setRebuildResult(data);
      load();
    } finally {
      setRebuildingIndex(false);
    }
  };

  if (!currentUser?.is_admin) {
    return <div className="admin-page"><h2>Access Denied</h2></div>;
  }

  return (
    <div className="admin-page">
      <div className="admin-header">
        <h2>User Management</h2>
        <button onClick={() => setShowForm(!showForm)}>
          {showForm ? "Cancel" : "+ New User"}
        </button>
      </div>

      {showForm && (
        <div className="admin-form">
          <input
            placeholder="Username"
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
          />
          <input
            placeholder="Display Name"
            value={form.display_name}
            onChange={(e) => setForm({ ...form, display_name: e.target.value })}
          />
          <input
            type="password"
            placeholder="Password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
          <input
            type="email"
            placeholder="Tailscale 로그인 (선택, 자동 로그인용)"
            value={form.tailscale_login}
            onChange={(e) => setForm({ ...form, tailscale_login: e.target.value })}
          />
          <input
            type="number"
            min="0"
            placeholder={form.is_admin ? "Admins are unlimited" : "Quota (MB, 0 = unlimited)"}
            value={form.is_admin ? 0 : form.storage_quota_mb}
            disabled={form.is_admin}
            onChange={(e) => setForm({ ...form, storage_quota_mb: Number(e.target.value) || 0 })}
          />
          <label>
            <input
              type="checkbox"
              checked={form.is_admin}
              onChange={(e) => setForm({ ...form, is_admin: e.target.checked })}
            />
            Admin
          </label>
          <button onClick={handleCreate}>Create</button>
        </div>
      )}

      <table className="admin-table">
        <thead>
          <tr>
            <th>Username</th>
            <th>Display Name</th>
            <th>Admin</th>
            <th>Active</th>
            <th>Used</th>
            <th>Quota (MB)</th>
            <th>Samba</th>
            <th>Tailscale</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td>
              <td>{u.display_name}</td>
              <td>{u.is_admin ? "Yes" : "No"}</td>
              <td>{u.is_active ? "Yes" : "No"}</td>
              <td>{formatUsage(u.storage_used_bytes)}</td>
              <td>{u.is_admin ? "Unlimited (Admin)" : u.storage_quota_mb === 0 ? "Unlimited" : u.storage_quota_mb}</td>
              <td>{u.samba_enabled ? u.samba_username : "Disabled"}</td>
              <td>{u.tailscale_login || "—"}</td>
              <td className="actions">
                <button onClick={() => toggleActive(u)}>
                  {u.is_active ? "Disable" : "Enable"}
                </button>
                <button onClick={() => updateQuota(u)} disabled={u.is_admin}>Quota</button>
                <button onClick={() => resetPassword(u)}>Reset PW</button>
                <button onClick={() => setTailscaleLogin(u)}>Tailscale</button>
                {u.samba_enabled ? (
                  <>
                    <button onClick={() => resetSambaPassword(u)}>Reset SMB PW</button>
                    <button onClick={() => disableSamba(u)}>Disable Samba</button>
                  </>
                ) : (
                  <button onClick={() => enableSamba(u)}>Enable Samba</button>
                )}
                {u.id !== currentUser.id && (
                  <button className="danger" onClick={() => handleDelete(u)}>Delete</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="admin-header">
        <h2>Recent Activity</h2>
      </div>

      <table className="admin-table">
        <thead>
          <tr>
            <th>Time</th>
            <th>User</th>
            <th>Action</th>
            <th>Target</th>
          </tr>
        </thead>
        <tbody>
          {activities.map((activity) => (
            <tr key={activity.id}>
              <td>{new Date(activity.timestamp).toLocaleString()}</td>
              <td>{activity.username}</td>
              <td>{activity.action}</td>
              <td>{activity.target_path || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="admin-header">
        <h2>Media Index</h2>
        <button onClick={rebuildFileIndex} disabled={rebuildingIndex}>
          {rebuildingIndex ? "Rebuilding..." : "Rebuild Index"}
        </button>
      </div>

      {rebuildResult && (
        <div className="info-msg">
          Rebuilt {rebuildResult.scopes_rebuilt} scopes and indexed {rebuildResult.files_indexed} files.
        </div>
      )}

      <div className="admin-header">
        <h2>Shared Access Grants</h2>
      </div>

      <div className="admin-form">
        <select
          value={grantForm.user_id}
          onChange={(e) => setGrantForm({ ...grantForm, user_id: e.target.value })}
        >
          <option value="">Select user</option>
          {users
            .filter((u) => !u.is_admin)
            .map((u) => (
              <option key={u.id} value={u.id}>
                {u.username}
              </option>
            ))}
        </select>
        <input
          placeholder="Shared path prefix (e.g. team/project)"
          value={grantForm.path_prefix}
          onChange={(e) => setGrantForm({ ...grantForm, path_prefix: e.target.value })}
        />
        <button onClick={createSharedGrant}>Grant Access</button>
      </div>

      <table className="admin-table">
        <thead>
          <tr>
            <th>User</th>
            <th>Path Prefix</th>
            <th>Created</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {sharedGrants.map((grant) => (
            <tr key={grant.id}>
              <td>{grant.username}</td>
              <td>{grant.path_prefix}</td>
              <td>{new Date(grant.created_at).toLocaleString()}</td>
              <td className="actions">
                <button className="danger" onClick={() => deleteSharedGrant(grant)}>
                  Remove
                </button>
              </td>
            </tr>
          ))}
          {sharedGrants.length === 0 && (
            <tr>
              <td colSpan={4}>No shared access grants configured.</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
