import { useEffect, useRef } from "react";

interface Action {
  label: string;
  onClick: () => void;
}

interface Props {
  x: number;
  y: number;
  actions: Action[];
  onClose: () => void;
}

export default function ContextMenu({ x, y, actions, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [onClose]);

  return (
    <div ref={ref} className="context-menu" style={{ top: y, left: x }}>
      {actions.map((a) => (
        <button
          key={a.label}
          onClick={() => {
            a.onClick();
            onClose();
          }}
        >
          {a.label}
        </button>
      ))}
    </div>
  );
}
