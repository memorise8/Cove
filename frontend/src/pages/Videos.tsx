import { useEffect, useState, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import api from "../api/client";

interface VideoItem {
  name: string;
  path: string;
  size: number;
  modified: number;
  hidden?: boolean;
}

interface VideoFolder {
  name: string;
  path: string;
  video_count: number;
  modified: number;
  hidden?: boolean;
}

function formatSize(bytes: number): string {
  if (bytes === 0) return "—";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return (bytes / Math.pow(1024, i)).toFixed(i > 0 ? 1 : 0) + " " + units[i];
}

export default function Videos() {
  const [params, setParams] = useSearchParams();
  const shared = params.get("shared") === "true";
  const currentPath = params.get("path") || "";
  const playing = params.get("play") || "";
  const showHidden = !shared && params.get("showHidden") === "true";
  const [folders, setFolders] = useState<VideoFolder[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [playError, setPlayError] = useState(false);
  const [useTranscode, setUseTranscode] = useState(false);

  const updateParams = (nextPath: string, nextShared: boolean, nextPlay = "", nextShowHidden = showHidden) => {
    const next: Record<string, string> = { shared: String(nextShared), path: nextPath };
    if (nextPlay) {
      next.play = nextPlay;
    }
    if (!nextShared && nextShowHidden) {
      next.showHidden = "true";
    }
    setParams(next);
  };

  const load = useCallback(async () => {
    const { data } = await api.get("/video/list", { params: { shared, path: currentPath, include_hidden: showHidden } });
    setFolders(data.folders);
    setVideos(data.videos);
  }, [shared, currentPath, showHidden]);

  useEffect(() => {
    load();
  }, [load]);

  const playVideo = (path: string) => {
    setPlayError(false);
    setUseTranscode(needsTranscode(path));
    updateParams(currentPath, shared, path);
  };

  const closePlayer = () => {
    setPlayError(false);
    setUseTranscode(false);
    updateParams(currentPath, shared);
  };

  const openFolder = (path: string) => {
    updateParams(path, shared);
  };

  const goUp = () => {
    const parts = currentPath.split("/").filter(Boolean);
    parts.pop();
    updateParams(parts.join("/"), shared);
  };

  const needsTranscode = (path: string) => /\.(mkv|wmv|avi)$/i.test(path);

  const streamUrl = (path: string) =>
    `/api/video/stream?path=${encodeURIComponent(path)}&shared=${shared}`;

  const transcodeUrl = (path: string) =>
    `/api/video/transcode?path=${encodeURIComponent(path)}&shared=${shared}`;

  const downloadUrl = (path: string) =>
    `/api/files/download?path=${encodeURIComponent(path)}&shared=${shared}`;

  const handleVideoError = () => {
    if (playing && !useTranscode) {
      setUseTranscode(true);
      return;
    }
    setPlayError(true);
  };

  // Player mode
  if (playing) {
    const fileName = playing.split("/").pop() || "Video";
    return (
      <div className="video-page">
        <div className="video-header">
          <button onClick={closePlayer} className="back-btn">Back</button>
          <h2>{fileName}</h2>
        </div>
        <video
          key={`${playing}:${useTranscode ? "transcode" : "direct"}`}
          controls
          autoPlay
          className="video-player"
          src={useTranscode ? transcodeUrl(playing) : streamUrl(playing)}
          onError={handleVideoError}
        >
          Your browser does not support the video tag.
        </video>
        {playError && (
          <div className="info-msg">
            This browser could not play the video directly.
            {useTranscode ? " Server-side transcoding also failed." : " Retrying with server-side transcoding may help."}
            <a href={downloadUrl(playing)} style={{ marginLeft: 8 }}>
              Download
            </a>
          </div>
        )}
      </div>
    );
  }

  // Gallery mode
  return (
    <div className="videos-page">
      <div className="files-toolbar">
        <div className="breadcrumb">
          <button
            className={`tab-btn ${!shared ? "active" : ""}`}
            onClick={() => updateParams("", false)}
          >
            My Videos
          </button>
          <button
            className={`tab-btn ${shared ? "active" : ""}`}
            onClick={() => updateParams("", true, "", false)}
          >
            Shared
          </button>
          <span className="path-display">/{currentPath}</span>
        </div>
        {!shared && (
          <div className="toolbar-actions">
            <button onClick={() => updateParams(currentPath, false, "", !showHidden)}>
              {showHidden ? "Hide Hidden" : "Show Hidden"}
            </button>
          </div>
        )}
      </div>

      <div className="video-grid">
        {currentPath && (
          <div className="video-card folder-card" onClick={goUp}>
            <div className="video-thumb-placeholder">
              <span className="play-icon">↩</span>
            </div>
            <div className="video-info">
              <span className="video-title">..</span>
              <span className="video-meta">Go up</span>
            </div>
          </div>
        )}
        {folders.map((folder) => (
          <div key={folder.path} className="video-card folder-card" onClick={() => openFolder(folder.path)}>
            <div className="video-thumb-placeholder">
              <span className="play-icon">📁</span>
            </div>
            <div className="video-info">
              <span className="video-title">{folder.name}</span>
              <span className="video-meta">
                {folder.video_count} video{folder.video_count === 1 ? "" : "s"}
                {folder.hidden ? " · Hidden" : ""}
              </span>
            </div>
          </div>
        ))}
        {videos.map((v) => (
          <div key={v.path} className="video-card" onClick={() => playVideo(v.path)}>
            <div className="video-thumb-placeholder">
              <span className="play-icon">&#9654;</span>
            </div>
            <div className="video-info">
              <span className="video-title">{v.name}</span>
              <span className="video-meta">
                {formatSize(v.size)}
                {v.hidden ? " · Hidden" : ""}
              </span>
            </div>
          </div>
        ))}
        {folders.length === 0 && videos.length === 0 && (
          <div className="empty-msg">No videos found. Upload video files from the Files page.</div>
        )}
      </div>
    </div>
  );
}
