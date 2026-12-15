import { useEffect } from "react";

export default function Modal({ title, onClose, footer, children, size = "default" }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${size === "wide" ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <div className="modal-hd">
          <div className="modal-title" id="modal-title">{title}</div>
          <button className="close-btn" onClick={onClose}>×</button>
        </div>
        <div className="modal-bd">{children}</div>
        <div className="modal-ft">{footer}</div>
      </div>
    </div>
  );
}
