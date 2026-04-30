import { useEffect, useState, useCallback, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import api from "../api/client";
import UploadZone from "../components/UploadZone";
import ContextMenu from "../components/ContextMenu";
import { useAuthStore } from "../store/auth";

interface FileItem {
  name: string;
  is_dir: boolean;
  size: number;
  mime_type: string | null;
  modified: number;
  hidden?: boolean;
}

function formatSize(bytes: number): string {
  if (bytes === 0) return "—";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return (bytes / Math.pow(1024, i)).toFixed(i > 0 ? 1 : 0) + " " + units[i];
}

export default function Files() {
  const [params, setParams] = useSearchParams();
  const currentPath = params.get("path") || "";
  const shared = params.get("shared") === "true";
  const showHidden = !shared && params.get("showHidden") === "true";
  const [items, setItems] = useState<FileItem[]>([]);
  const [selectedNames, setSelectedNames] = useState<string[]>([]);
  const [viewMode, setViewMode] = useState<"grid" | "list">("list");
  const [draggedNames, setDraggedNames] = useState<string[]>([]);
  const [dropTargetPath, setDropTargetPath] = useState<string | null>(null);
  const [movingItems, setMovingItems] = useState(false);
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    item: FileItem;
  } | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const dragPayloadRef = useRef<string[]>([]);
  const suppressClickRef = useRef(false);
  const user = useAuthStore((s) => s.user);
  const canEditShared = !!user?.is_admin;
  const canWrite = !shared || canEditShared;
  const canShareCurrentScope = !shared || canEditShared;
  const allSelected = items.length > 0 && selectedNames.length === items.length;
  const canBulkHide = shared ? canEditShared : true;
  const selectedItems = items.filter((item) => selectedNames.includes(item.name));
  const allSelectedHidden = selectedItems.length > 0 && selectedItems.every((item) => item.hidden);

  const updateParams = (nextPath: string, nextShared: boolean, nextShowHidden = showHidden) => {
    const next: Record<string, string> = { path: nextPath, shared: String(nextShared) };
    if (!nextShared && nextShowHidden) {
      next.showHidden = "true";
    }
    setParams(next);
  };

  const relativePathForName = useCallback(
    (name: string) => (currentPath ? `${currentPath}/${name}` : name),
    [currentPath]
  );

  const parentPath = useCallback(() => {
    const parts = currentPath.split("/").filter(Boolean);
    parts.pop();
    return parts.join("/");
  }, [currentPath]);

  const load = useCallback(async () => {
    const { data } = await api.get("/files/list", {
      params: { path: currentPath, shared, include_hidden: showHidden },
    });
    setItems(data.items);
    setSelectedNames((prev) => prev.filter((name) => data.items.some((item: FileItem) => item.name === name)));
  }, [currentPath, shared, showHidden]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setSelectedNames([]);
  }, [currentPath, shared, showHidden]);

  const navigate = (name: string) => {
    const newPath = currentPath ? `${currentPath}/${name}` : name;
    updateParams(newPath, shared);
  };

  const goUp = () => {
    updateParams(parentPath(), shared);
  };

  const handleDownload = (name: string) => {
    const filePath = currentPath ? `${currentPath}/${name}` : name;
    window.open(
      `/api/files/download?path=${encodeURIComponent(filePath)}&shared=${shared}`,
      "_blank"
    );
  };

  const handleDelete = async (name: string) => {
    if (!confirm(`Delete "${name}"?`)) return;
    const filePath = currentPath ? `${currentPath}/${name}` : name;
    await api.delete("/files/delete", { params: { path: filePath, shared } });
    load();
  };

  const handleRename = async (name: string) => {
    const newName = prompt("New name:", name);
    if (!newName || newName === name) return;
    const filePath = currentPath ? `${currentPath}/${name}` : name;
    await api.put("/files/rename", { path: filePath, new_name: newName }, { params: { shared } });
    load();
  };

  const handleMkdir = async () => {
    const name = prompt("Folder name:");
    if (!name) return;
    const dirPath = currentPath ? `${currentPath}/${name}` : name;
    await api.post("/files/mkdir", { path: dirPath }, { params: { shared } });
    load();
  };

  const handleShare = async (name: string) => {
    const filePath = currentPath ? `${currentPath}/${name}` : name;
    try {
      const { data: link } = await api.post("/share", { path: filePath, shared, expires_minutes: 10 });
      const { data: cfg } = await api.get("/share/public-url");
      const base = cfg.public_url || window.location.origin;
      const url = `${base}/api/share/d/${link.token}`;
      setShareUrl(url);
      await navigator.clipboard.writeText(url);
    } catch {
      alert("Failed to create share link");
    }
  };

  const handleHiddenToggle = async (item: FileItem) => {
    const filePath = relativePathForName(item.name);
    await api.post("/files/hidden", { path: filePath, hidden: !item.hidden }, { params: { shared } });
    load();
  };

  const handleBulkHiddenToggle = async (hidden: boolean) => {
    if (selectedItems.length === 0) return;
    const actionLabel = hidden ? "hide" : "unhide";
    if (!confirm(`${actionLabel[0].toUpperCase()}${actionLabel.slice(1)} ${selectedItems.length} selected item(s)?`)) {
      return;
    }
    await Promise.all(
      selectedItems.map((item) => {
        const filePath = currentPath ? `${currentPath}/${item.name}` : item.name;
        return api.post("/files/hidden", { path: filePath, hidden }, { params: { shared } });
      })
    );
    setSelectedNames([]);
    load();
  };

  const handleItemClick = (item: FileItem) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    if (item.is_dir) {
      navigate(item.name);
    } else if (item.mime_type?.startsWith("video/")) {
      const filePath = currentPath ? `${currentPath}/${item.name}` : item.name;
      const search = new URLSearchParams({ play: filePath, shared: String(shared), path: currentPath });
      if (!shared && showHidden) {
        search.set("showHidden", "true");
      }
      window.open(`/videos?${search.toString()}`, "_blank");
    } else if (item.mime_type?.startsWith("image/")) {
      const filePath = currentPath ? `${currentPath}/${item.name}` : item.name;
      window.open(
        `/api/photos/view?path=${encodeURIComponent(filePath)}&shared=${shared}`,
        "_blank"
      );
    } else {
      handleDownload(item.name);
    }
  };

  const handleContextMenu = (e: React.MouseEvent, item: FileItem) => {
    e.preventDefault();
    setContextMenu({ x: e.clientX, y: e.clientY, item });
  };

  const toggleSelection = (name: string) => {
    setSelectedNames((prev) => (prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]));
  };

  const toggleSelectAll = () => {
    if (allSelected) {
      setSelectedNames([]);
      return;
    }
    setSelectedNames(items.map((item) => item.name));
  };

  const isValidDropTarget = useCallback(
    (targetPath: string) => {
      const activeDraggedNames = dragPayloadRef.current.length > 0 ? dragPayloadRef.current : draggedNames;
      if (!canWrite || movingItems || activeDraggedNames.length === 0) return false;
      return activeDraggedNames.every((name) => {
        const srcPath = relativePathForName(name);
        return targetPath !== srcPath && !targetPath.startsWith(`${srcPath}/`);
      });
    },
    [canWrite, draggedNames, movingItems, relativePathForName]
  );

  const moveDraggedItems = async (targetPath: string) => {
    if (!isValidDropTarget(targetPath)) return;
    const namesToMove = [...(dragPayloadRef.current.length > 0 ? dragPayloadRef.current : draggedNames)];
    setMovingItems(true);
    setDropTargetPath(null);
    const failures: string[] = [];
    try {
      for (const name of namesToMove) {
        try {
          await api.post("/files/move", { src: relativePathForName(name), dst: targetPath }, { params: { shared } });
        } catch (err) {
          const detail =
            typeof err === "object" &&
            err !== null &&
            "response" in err &&
            typeof err.response === "object" &&
            err.response !== null &&
            "data" in err.response &&
            typeof err.response.data === "object" &&
            err.response.data !== null &&
            "detail" in err.response.data &&
            typeof err.response.data.detail === "string"
              ? err.response.data.detail
              : "Move failed";
          failures.push(`${name}: ${detail}`);
        }
      }
    } finally {
      dragPayloadRef.current = [];
      setDraggedNames([]);
      setMovingItems(false);
      await load();
    }
    if (failures.length > 0) {
      alert(failures.join("\n"));
      setSelectedNames(namesToMove.filter((name) => failures.some((failure) => failure.startsWith(`${name}:`))));
      return;
    }
    setSelectedNames([]);
  };

  const handleDragStart = (item: FileItem) => (e: React.DragEvent<HTMLDivElement>) => {
    if (!canWrite) return;
    const namesToDrag = selectedNames.includes(item.name) ? selectedNames : [item.name];
    dragPayloadRef.current = namesToDrag;
    if (!selectedNames.includes(item.name)) {
      setSelectedNames([item.name]);
    }
    setDraggedNames(namesToDrag);
    suppressClickRef.current = true;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", namesToDrag.join("\n"));
  };

  const handleDragHandleMouseDown = (e: React.MouseEvent<HTMLSpanElement>) => {
    e.stopPropagation();
  };

  const handleDragEnd = () => {
    dragPayloadRef.current = [];
    setDraggedNames([]);
    setDropTargetPath(null);
    window.setTimeout(() => {
      suppressClickRef.current = false;
    }, 0);
  };

  const handleDragOverTarget = (targetPath: string) => (e: React.DragEvent<HTMLElement>) => {
    if (!isValidDropTarget(targetPath)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dropTargetPath !== targetPath) {
      setDropTargetPath(targetPath);
    }
  };

  const handleDropOnTarget = (targetPath: string) => async (e: React.DragEvent<HTMLElement>) => {
    e.preventDefault();
    e.stopPropagation();
    await moveDraggedItems(targetPath);
  };

  return (
    <div className="files-page">
      <div className="files-toolbar">
        <div className="breadcrumb">
          <button
            className={`tab-btn ${!shared ? "active" : ""}`}
            onClick={() => updateParams("", false)}
          >
            My Files
          </button>
          <button
            className={`tab-btn ${shared ? "active" : ""}`}
            onClick={() => updateParams("", true, false)}
          >
            Shared
          </button>
          <span className="path-display">
            /{currentPath}
          </span>
        </div>
        <div className="toolbar-actions">
          {canWrite && <button onClick={handleMkdir} title="New Folder">+ Folder</button>}
          {!shared && (
            <button onClick={() => updateParams(currentPath, false, !showHidden)}>
              {showHidden ? "Hide Hidden" : "Show Hidden"}
            </button>
          )}
          {items.length > 0 && (
            <>
              <button
                className={`selection-toggle-btn ${allSelected ? "active" : ""}`}
                onClick={toggleSelectAll}
              >
                <span className="selection-toggle-box">{allSelected ? "✓" : ""}</span>
                <span>{allSelected ? "Clear All" : "Select All"}</span>
              </button>
              {selectedNames.length > 0 && canBulkHide && (
                <button onClick={() => handleBulkHiddenToggle(!allSelectedHidden)}>
                  {allSelectedHidden ? "Unhide Selected" : "Hide Selected"}
                </button>
              )}
              {selectedNames.length > 0 && <span className="file-selection-count">{selectedNames.length} selected</span>}
            </>
          )}
          <button onClick={() => setViewMode(viewMode === "grid" ? "list" : "grid")}>
            {viewMode === "grid" ? "List" : "Grid"}
          </button>
        </div>
      </div>

      {!canWrite && (
        <div className="info-msg">Shared storage is read-only for non-admin users.</div>
      )}
      {canWrite && draggedNames.length > 0 && (
        <div className="info-msg">Drop on a folder to move {draggedNames.length} selected item(s).</div>
      )}

      {canWrite && <UploadZone path={currentPath} shared={shared} onUpload={load} />}

      <div className={`file-list ${viewMode}`}>
        {currentPath && (
          <div
            className={`file-item ${dropTargetPath === parentPath() ? "drop-target" : ""}`}
            onClick={goUp}
            onDragOver={handleDragOverTarget(parentPath())}
            onDrop={handleDropOnTarget(parentPath())}
          >
            <span className="file-icon">⬆</span>
            <span className="file-name">..</span>
          </div>
        )}
        {items.map((item) => (
          <div
            key={item.name}
            className={`file-item ${selectedNames.includes(item.name) ? "selected" : ""} ${
              dropTargetPath === relativePathForName(item.name) ? "drop-target" : ""
            }`}
            onClick={() => handleItemClick(item)}
            onContextMenu={(e) => handleContextMenu(e, item)}
            draggable={canWrite}
            onDragStart={handleDragStart(item)}
            onDragEnd={handleDragEnd}
            onDragOver={item.is_dir ? handleDragOverTarget(relativePathForName(item.name)) : undefined}
            onDrop={item.is_dir ? handleDropOnTarget(relativePathForName(item.name)) : undefined}
          >
            <label className="file-select-hitbox" onClick={(e) => e.stopPropagation()}>
              <input
                type="checkbox"
                className="file-select-checkbox"
                checked={selectedNames.includes(item.name)}
                onChange={() => toggleSelection(item.name)}
              />
            </label>
            {canWrite && (
              <span
                className="file-drag-handle"
                title="Drag to move"
                onMouseDown={handleDragHandleMouseDown}
              >
                ⋮⋮
              </span>
            )}
            <span className="file-icon">
              {item.is_dir
                ? "📁"
                : item.mime_type?.startsWith("image/")
                ? "🖼"
                : item.mime_type?.startsWith("video/")
                ? "🎬"
                : "📄"}
            </span>
            <span className="file-name">{item.name}</span>
            {item.hidden && <span className="file-size">Hidden</span>}
            <span className="file-size">{item.is_dir ? "" : formatSize(item.size)}</span>
          </div>
        ))}
        {items.length === 0 && !currentPath && (
          <div className="empty-msg">Empty — drag files here to upload</div>
        )}
      </div>

      {shareUrl && (
        <div className="share-modal-overlay" onClick={() => setShareUrl(null)}>
          <div className="share-modal" onClick={(e) => e.stopPropagation()}>
            <h3>Share Link Created</h3>
            <p>Link copied to clipboard!</p>
            <input type="text" value={shareUrl} readOnly onClick={(e) => (e.target as HTMLInputElement).select()} />
            <button onClick={() => setShareUrl(null)}>Close</button>
          </div>
        </div>
      )}

      {contextMenu && (
        <ContextMenu
          x={contextMenu.x}
          y={contextMenu.y}
          onClose={() => setContextMenu(null)}
          actions={[
            ...(contextMenu.item.is_dir
              ? []
              : [
                  { label: "Download", onClick: () => handleDownload(contextMenu.item.name) },
                  ...(canShareCurrentScope
                    ? [{ label: "Share Link", onClick: () => handleShare(contextMenu.item.name) }]
                    : []),
                ]),
            ...(canWrite ? [{ label: "Rename", onClick: () => handleRename(contextMenu.item.name) }] : []),
            ...((shared ? canEditShared : true)
              ? [
                  {
                    label: contextMenu.item.hidden ? "Unhide" : "Hide",
                    onClick: () => handleHiddenToggle(contextMenu.item),
                  },
                ]
              : []),
            ...(canWrite ? [{ label: "Delete", onClick: () => handleDelete(contextMenu.item.name) }] : []),
          ]}
        />
      )}
    </div>
  );
}
