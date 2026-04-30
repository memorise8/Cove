import { useState } from "react";
import api from "../api/client";
import { useAuthStore } from "../store/auth";

interface DupFile {
  path: string;
  name: string;
}

interface DupGroup {
  hash: string;
  count: number;
  size: number;
  files: DupFile[];
}

function formatSize(bytes: number): string {
  if (bytes === 0) return "—";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return (bytes / Math.pow(1024, i)).toFixed(i > 0 ? 1 : 0) + " " + units[i];
}

export default function Duplicates() {
  const [shared, setShared] = useState(false);
  const [groups, setGroups] = useState<DupGroup[]>([]);
  const [scanning, setScanning] = useState(false);
  const [scanned, setScanned] = useState(false);
  const user = useAuthStore((s) => s.user);
  const canDelete = !shared || !!user?.is_admin;
  const canScan = !shared || !!user?.is_admin;

  const scan = async () => {
    setScanning(true);
    try {
      const { data } = await api.get("/duplicates/scan", { params: { shared } });
      setGroups(data.duplicates);
      setScanned(true);
    } finally {
      setScanning(false);
    }
  };

  const handleDelete = async (group: DupGroup, file: DupFile) => {
    if (!confirm(`Delete "${file.name}" at ${file.path}?`)) return;
    await api.post("/duplicates/delete", null, { params: { path: file.path, shared } });
    // Remove from local state
    setGroups((prev) =>
      prev
        .map((g) =>
          g.hash === group.hash
            ? { ...g, files: g.files.filter((f) => f.path !== file.path), count: g.count - 1 }
            : g
        )
        .filter((g) => g.files.length >= 2)
    );
  };

  const thumbUrl = (path: string) =>
    `/api/photos/thumbnail?path=${encodeURIComponent(path)}&shared=${shared}`;

  return (
    <div className="duplicates-page">
      <div className="files-toolbar">
        <div className="breadcrumb">
          <button className={`tab-btn ${!shared ? "active" : ""}`} onClick={() => { setShared(false); setScanned(false); }}>
            My Files
          </button>
          <button className={`tab-btn ${shared ? "active" : ""}`} onClick={() => { setShared(true); setScanned(false); }}>
            Shared
          </button>
        </div>
        <button onClick={scan} disabled={scanning || !canScan}>
          {scanning ? "Scanning..." : "Scan for Duplicates"}
        </button>
      </div>

      {shared && !canScan && (
        <div className="info-msg">Only admins can scan shared storage for duplicates.</div>
      )}

      {shared && !canDelete && (
        <div className="info-msg">Only admins can delete files from shared storage.</div>
      )}

      {scanned && groups.length === 0 && (
        <div className="empty-msg">No duplicates found!</div>
      )}

      {groups.map((group) => (
        <div key={group.hash} className="dup-group">
          <div className="dup-group-header">
            <span>{group.count} duplicates</span>
            <span className="dup-size">{formatSize(group.size)} each</span>
          </div>
          <div className="dup-files">
            {group.files.map((file, i) => (
              <div key={file.path} className="dup-file">
                <img src={thumbUrl(file.path)} alt={file.name} className="dup-thumb" onError={(e) => { (e.target as HTMLImageElement).style.display = 'none'; }} />
                <div className="dup-file-info">
                  <span className="dup-file-name">{file.name}</span>
                  <span className="dup-file-path">{file.path}</span>
                </div>
                {i > 0 && canDelete && (
                  <button className="danger" onClick={() => handleDelete(group, file)}>
                    Delete
                  </button>
                )}
                {i === 0 && <span className="dup-keep">Keep</span>}
                {i > 0 && !canDelete && <span className="dup-keep">Read only</span>}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
