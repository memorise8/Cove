import { useSearchParams } from "react-router-dom";

export default function VideoPlayer() {
  const [params] = useSearchParams();
  const path = params.get("path") || "";
  const shared = params.get("shared") === "true";

  const streamUrl = `/api/video/stream?path=${encodeURIComponent(path)}&shared=${shared}`;
  const fileName = path.split("/").pop() || "Video";

  return (
    <div className="video-page">
      <h2>{fileName}</h2>
      <video controls autoPlay className="video-player" src={streamUrl}>
        Your browser does not support the video tag.
      </video>
    </div>
  );
}
