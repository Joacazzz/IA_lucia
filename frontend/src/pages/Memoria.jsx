import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { useToast } from "../components/ui/Toasts";
import SemanticSearchSection from "../components/memoria/SemanticSearchSection";
import ShortTermMemorySection from "../components/memoria/ShortTermMemorySection";
import LongTermMemorySection from "../components/memoria/LongTermMemorySection";
import SnapshotsSection from "../components/memoria/SnapshotsSection";
import MemoryAuditSection from "../components/memoria/MemoryAuditSection";

export default function Memoria({
  deptos,
  user,
  canWrite,
  canGlobalManage,
  canAudit,
  refreshKey,
  onOpenProtocol,
}) {
  const toast = useToast();
  const isAdmin = ["admin", "master"].includes(user?.papel);
  const defaultDept = user?.departamento_chave || deptos[0]?.chave || "";
  const [auditData, setAuditData] = useState(null);
  const [longItems, setLongItems] = useState([]);
  const [snapshots, setSnapshots] = useState([]);
  const [searchHits, setSearchHits] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadPersistent = useCallback(() => {
    Promise.all([
      api.get("/memoria/longo-prazo?limit=50"),
      api.get("/memoria/snapshots?limit=20"),
    ])
      .then(([memories, snaps]) => {
        setLongItems(memories);
        setSnapshots(snaps);
      })
      .catch((error) => toast(error.message, "error"));
  }, [toast]);

  const reloadAudit = useCallback(() => {
    if (!canAudit) return;
    api.get("/admin/memories/audit?limit=100").then(setAuditData).catch(() => {});
  }, [canAudit]);

  useEffect(() => {
    loadPersistent();
  }, [loadPersistent, refreshKey]);

  useEffect(() => {
    if (!canAudit) {
      setAuditData(null);
      return;
    }
    api.get("/admin/memories/audit?limit=100")
      .then(setAuditData)
      .catch((error) => toast(error.message, "error"));
  }, [canAudit, refreshKey, toast]);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <SemanticSearchSection
        user={user}
        isAdmin={isAdmin}
        busy={busy}
        setBusy={setBusy}
        searchHits={searchHits}
        setSearchHits={setSearchHits}
      />

      <div className="roles-grid">
        <ShortTermMemorySection
          deptos={deptos}
          defaultDept={defaultDept}
          isAdmin={isAdmin}
          canWrite={canWrite}
          busy={busy}
          setBusy={setBusy}
          refreshKey={refreshKey}
          onConsolidatedOrSnapshot={loadPersistent}
        />

        <LongTermMemorySection
          deptos={deptos}
          defaultDept={defaultDept}
          user={user}
          isAdmin={isAdmin}
          canWrite={canWrite}
          canGlobalManage={canGlobalManage}
          longItems={longItems}
          busy={busy}
          setBusy={setBusy}
          onReloadPersistent={loadPersistent}
          onReloadAudit={reloadAudit}
          onArchived={(id) => {
            if (searchHits) {
              setSearchHits((current) => current.filter((hit) => hit.memoria.id !== id));
            }
          }}
        />
      </div>

      <SnapshotsSection snapshots={snapshots} onOpenProtocol={onOpenProtocol} />

      {canAudit && auditData && <MemoryAuditSection auditData={auditData} />}
    </div>
  );
}
