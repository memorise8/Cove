import { useEffect, useState, useCallback, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import Lightbox, { type ControllerRef } from "yet-another-react-lightbox";
import "yet-another-react-lightbox/styles.css";
import api from "../api/client";

interface PhotoItem {
  name: string;
  size: number;
  modified: number;
  hidden?: boolean;
}

interface FolderItem {
  name: string;
  image_count: number;
  hidden?: boolean;
}

export default function Photos() {
  const [params, setParams] = useSearchParams();
  const currentPath = params.get("path") || "";
  const shared = params.get("shared") === "true";
  const showHidden = !shared && params.get("showHidden") === "true";
  const [folders, setFolders] = useState<FolderItem[]>([]);
  const [images, setImages] = useState<PhotoItem[]>([]);
  const [lightboxIndex, setLightboxIndex] = useState(-1);
  const lightboxControllerRef = useRef<ControllerRef | null>(null);
  const wheelIntentRef = useRef(0);
  const wheelResetRef = useRef<number | null>(null);

  const updateParams = (nextPath: string, nextShared: boolean, nextShowHidden = showHidden) => {
    const next: Record<string, string> = { path: nextPath, shared: String(nextShared) };
    if (!nextShared && nextShowHidden) {
      next.showHidden = "true";
    }
    setParams(next);
  };

  const load = useCallback(async () => {
    const { data } = await api.get("/photos/list", {
      params: { path: currentPath, shared, include_hidden: showHidden },
    });
    setFolders(data.folders || []);
    setImages(data.images);
  }, [currentPath, shared, showHidden]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (lightboxIndex < 0 || images.length < 2) {
      wheelIntentRef.current = 0;
      if (wheelResetRef.current !== null) {
        window.clearTimeout(wheelResetRef.current);
        wheelResetRef.current = null;
      }
      return;
    }

    const handleWheel = (event: WheelEvent) => {
      if (event.ctrlKey) {
        return;
      }

      const portal = document.querySelector(".yarl__portal_open");
      if (!(portal instanceof HTMLElement)) {
        return;
      }

      if (!(event.target instanceof Node) || !portal.contains(event.target)) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();

      const dominantDelta =
        Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;

      if (dominantDelta === 0) {
        return;
      }

      wheelIntentRef.current += dominantDelta;

      if (wheelResetRef.current !== null) {
        window.clearTimeout(wheelResetRef.current);
      }

      wheelResetRef.current = window.setTimeout(() => {
        wheelIntentRef.current = 0;
        wheelResetRef.current = null;
      }, 180);

      if (Math.abs(wheelIntentRef.current) < 45) {
        return;
      }

      const goNext = wheelIntentRef.current > 0;
      wheelIntentRef.current = 0;

      if (goNext) {
        lightboxControllerRef.current?.next();
      } else {
        lightboxControllerRef.current?.prev();
      }
    };

    window.addEventListener("wheel", handleWheel, { passive: false, capture: true });
    return () => {
      window.removeEventListener("wheel", handleWheel, true);
      if (wheelResetRef.current !== null) {
        window.clearTimeout(wheelResetRef.current);
        wheelResetRef.current = null;
      }
      wheelIntentRef.current = 0;
    };
  }, [images.length, lightboxIndex]);

  const navigate = (folderName: string) => {
    const newPath = currentPath ? `${currentPath}/${folderName}` : folderName;
    updateParams(newPath, shared);
  };

  const goUp = () => {
    const parts = currentPath.split("/").filter(Boolean);
    parts.pop();
    updateParams(parts.join("/"), shared);
  };

  const thumbUrl = (name: string) => {
    const p = currentPath ? `${currentPath}/${name}` : name;
    return `/api/photos/thumbnail?path=${encodeURIComponent(p)}&shared=${shared}`;
  };

  const fullUrl = (name: string) => {
    const p = currentPath ? `${currentPath}/${name}` : name;
    return `/api/photos/view?path=${encodeURIComponent(p)}&shared=${shared}`;
  };

  return (
    <div className="photos-page">
      <div className="files-toolbar">
        <div className="breadcrumb">
          <button
            className={`tab-btn ${!shared ? "active" : ""}`}
            onClick={() => updateParams("", false)}
          >
            My Photos
          </button>
          <button
            className={`tab-btn ${shared ? "active" : ""}`}
            onClick={() => updateParams("", true, false)}
          >
            Shared
          </button>
          <span className="path-display">/{currentPath}</span>
        </div>
        {!shared && (
          <div className="toolbar-actions">
            <button onClick={() => updateParams(currentPath, false, !showHidden)}>
              {showHidden ? "Hide Hidden" : "Show Hidden"}
            </button>
          </div>
        )}
      </div>

      {currentPath && (
        <div className="photo-nav-up" onClick={goUp}>
          <span>&#11013;&#65039;</span> Back
        </div>
      )}

      {folders.length > 0 && (
        <div className="photo-folders">
          {folders.map((f) => (
            <div key={f.name} className="photo-folder" onClick={() => navigate(f.name)}>
              <div className="folder-icon">&#128193;</div>
              <span className="folder-name">{f.name}</span>
              <span className="folder-count">
                {f.image_count} photos
                {f.hidden ? " · Hidden" : ""}
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="photo-grid">
        {images.map((img, i) => (
          <div
            key={img.name}
            className="photo-thumb"
            onClick={() => setLightboxIndex(i)}
          >
            <img src={thumbUrl(img.name)} alt={img.name} loading="lazy" />
            <span className="photo-name">
              {img.name}
              {img.hidden ? " · Hidden" : ""}
            </span>
          </div>
        ))}
        {images.length === 0 && folders.length === 0 && (
          <div className="empty-msg">No images found in this directory</div>
        )}
      </div>

      <Lightbox
        open={lightboxIndex >= 0}
        index={lightboxIndex}
        close={() => setLightboxIndex(-1)}
        controller={{
          ref: lightboxControllerRef,
          preventDefaultWheelX: true,
          preventDefaultWheelY: true,
        }}
        on={{ view: ({ index }) => setLightboxIndex(index) }}
        slides={images.map((img) => ({ src: fullUrl(img.name) }))}
      />
    </div>
  );
}
