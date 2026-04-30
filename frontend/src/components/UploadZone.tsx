import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { useDropzone } from "react-dropzone";
import api from "../api/client";

interface Props {
  path: string;
  shared: boolean;
  onUpload: () => void;
}

type UploadableFile = File & {
  path?: string;
  webkitRelativePath?: string;
};

export default function UploadZone({ path, shared, onUpload }: Props) {
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const folderInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const input = folderInputRef.current;
    if (!input) {
      return;
    }
    input.setAttribute("webkitdirectory", "");
    input.setAttribute("directory", "");
  }, []);

  const getRelativePath = (file: File) => {
    const candidate = ((file as UploadableFile).webkitRelativePath || (file as UploadableFile).path || "")
      .replace(/\\/g, "/")
      .replace(/^\/+/, "")
      .replace(/^\.\//, "");
    return candidate;
  };

  const uploadFiles = useCallback(
    async (files: File[]) => {
      if (files.length === 0) {
        return;
      }
      setError("");
      setUploading(true);
      try {
        for (let i = 0; i < files.length; i++) {
          const form = new FormData();
          form.append("file", files[i]);
          const relativePath = getRelativePath(files[i]);
          if (relativePath) {
            form.append("relative_path", relativePath);
          }
          await api.post("/files/upload", form, {
            params: { path, shared },
            headers: { "Content-Type": "multipart/form-data" },
            onUploadProgress: (e) => {
              const fileProgress = ((i + (e.loaded / (e.total || 1))) / files.length) * 100;
              setProgress(Math.round(fileProgress));
            },
          });
        }
        onUpload();
      } catch (err) {
        const responseDetail =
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
            : "";
        setError(responseDetail || "Upload failed");
      } finally {
        setUploading(false);
        setProgress(0);
      }
    },
    [path, shared, onUpload]
  );

  const handleFolderSelect = useCallback(
    (event: ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(event.target.files || []);
      event.target.value = "";
      void uploadFiles(files);
    },
    [uploadFiles]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop: uploadFiles });

  return (
    <div {...getRootProps()} className={`upload-zone ${isDragActive ? "drag-active" : ""}`}>
      <input {...getInputProps()} />
      <input
        ref={folderInputRef}
        type="file"
        hidden
        multiple
        onChange={handleFolderSelect}
      />
      {uploading ? (
        <div className="upload-progress">
          <div className="progress-bar" style={{ width: `${progress}%` }} />
          <span>{progress}%</span>
        </div>
      ) : isDragActive ? (
        <p>Drop files or folders here...</p>
      ) : (
        <>
          <p>Drag & drop files or folders, or click to select files</p>
          <div className="upload-zone-actions">
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                folderInputRef.current?.click();
              }}
            >
              Upload Folder
            </button>
          </div>
        </>
      )}
      {error && <p className="upload-error">{error}</p>}
    </div>
  );
}
