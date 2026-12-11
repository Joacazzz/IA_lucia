import { useEffect, useRef, useState } from "react";
import EmojiPickerPopover from "./EmojiPickerPopover";
import { MAX_CHAT_FILES, fileIcon, fmtBytes } from "./constants";

export default function ChatComposer({
  conversationId,
  conversationName,
  draft,
  onDraftChange,
  pendingFiles,
  onAddFiles,
  onRemoveFile,
  sending,
  onSubmit,
}) {
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [emojiTab, setEmojiTab] = useState("frequentes");
  const [emojiQuery, setEmojiQuery] = useState("");
  const inputRef = useRef(null);
  const fileInputRef = useRef(null);
  const emojiWrapRef = useRef(null);

  useEffect(() => {
    setEmojiOpen(false);
  }, [conversationId]);

  useEffect(() => {
    if (!emojiOpen) return undefined;
    function onDocMouseDown(e) {
      if (emojiWrapRef.current && !emojiWrapRef.current.contains(e.target)) {
        setEmojiOpen(false);
      }
    }
    function onDocKeyDown(e) {
      if (e.key === "Escape") setEmojiOpen(false);
    }
    document.addEventListener("mousedown", onDocMouseDown);
    document.addEventListener("keydown", onDocKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocMouseDown);
      document.removeEventListener("keydown", onDocKeyDown);
    };
  }, [emojiOpen]);

  function inserirEmoji(emoji) {
    const el = inputRef.current;
    if (!el) {
      onDraftChange((prev) => prev + emoji);
      return;
    }
    const start = el.selectionStart ?? draft.length;
    const end = el.selectionEnd ?? draft.length;
    const next = draft.slice(0, start) + emoji + draft.slice(end);
    onDraftChange(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + emoji.length;
      el.setSelectionRange(pos, pos);
    });
  }

  function handleSubmit(event) {
    event?.preventDefault();
    setEmojiOpen(false);
    onSubmit();
  }

  return (
    <div className="chat-composer-wrap">
      {pendingFiles.length > 0 && (
        <div className="chat-pending-files">
          {pendingFiles.map((file) => (
            <div key={file.id} className="chat-pending-chip">
              <span aria-hidden="true">{fileIcon(file.content_type)}</span>
              <span className="chat-pending-name" title={file.nome_arquivo}>
                {file.nome_arquivo}
              </span>
              <span className="chat-pending-size">{fmtBytes(file.tamanho_bytes)}</span>
              <button
                type="button"
                className="chat-pending-rm"
                aria-label={`Remover ${file.nome_arquivo}`}
                onClick={() => onRemoveFile(file.id)}
              >
                ✕
              </button>
            </div>
          ))}
        </div>
      )}

      <form className="chat-composer" onSubmit={handleSubmit}>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.txt,.csv,.docx,.xlsx,.pptx,application/pdf,image/png,image/jpeg,image/webp,image/gif,text/plain,text/csv"
          onChange={(e) => {
            onAddFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <div className="chat-composer-tools">
          <button
            type="button"
            className="btn btn-ghost btn-sm chat-tool-btn"
            title="Anexar arquivo (PDF, imagem, TXT, CSV, DOCX, XLSX, PPTX — até 5 MB)"
            aria-label="Anexar arquivo"
            disabled={sending || pendingFiles.length >= MAX_CHAT_FILES}
            onClick={() => fileInputRef.current?.click()}
          >
            📎
          </button>
          <div className="chat-emoji-wrap" ref={emojiWrapRef}>
            <button
              type="button"
              className={`btn btn-ghost btn-sm chat-tool-btn ${emojiOpen ? "active" : ""}`}
              title="Inserir emoji"
              aria-label="Inserir emoji"
              aria-expanded={emojiOpen}
              onClick={() => setEmojiOpen((open) => !open)}
            >
              😊
            </button>
            {emojiOpen && (
              <EmojiPickerPopover
                activeTab={emojiTab}
                query={emojiQuery}
                onTabChange={setEmojiTab}
                onQueryChange={setEmojiQuery}
                onSelect={inserirEmoji}
              />
            )}
          </div>
        </div>

        <textarea
          ref={inputRef}
          className="ft chat-composer-input"
          rows={2}
          maxLength={4000}
          placeholder={`Mensagem para ${conversationName}… (Enter envia, Shift+Enter quebra linha, Ctrl+V cola imagem)`}
          value={draft}
          onChange={(e) => onDraftChange(e.target.value)}
          onPaste={(e) => {
            const files = Array.from(e.clipboardData?.files || []);
            if (files.length > 0) {
              e.preventDefault();
              onAddFiles(files);
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
        />
        <button
          type="submit"
          className="btn btn-primary"
          disabled={sending || (!draft.trim() && pendingFiles.length === 0)}
        >
          {sending ? "…" : "Enviar"}
        </button>
      </form>
    </div>
  );
}
