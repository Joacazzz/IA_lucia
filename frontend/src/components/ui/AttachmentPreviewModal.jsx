import Modal from "./Modal";

export default function AttachmentPreviewModal({ attachment, onClose, onDownload }) {
  if (!attachment) return null;

  return (
    <Modal
      title={attachment.nome_arquivo}
      wide
      onClose={onClose}
      footer={<>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => onDownload(attachment)}
        >
          Baixar arquivo
        </button>
        <button type="button" className="btn btn-primary btn-sm" onClick={onClose}>
          Fechar
        </button>
      </>}
    >
      {attachment.content_type === "application/pdf" ? (
        <iframe
          className="attachment-preview-pdf"
          src={attachment.url}
          title={attachment.nome_arquivo}
        />
      ) : (
        <div className="attachment-preview-img-wrap">
          <img
            className="attachment-preview-img"
            src={attachment.url}
            alt={attachment.nome_arquivo}
          />
        </div>
      )}
    </Modal>
  );
}
