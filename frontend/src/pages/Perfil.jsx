import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { PresenceBadge, UserAvatar } from "../components/ui/Badges";
import { useToast } from "../components/ui/Toasts";
import { PRESENCE_STATUSES } from "../utils/constants";
import { resizeImageToDataUrl } from "../utils/files";
import { formatCpf, formatPhone, onlyDigits } from "../utils/format";

export default function Perfil({ user, deptosByKey, onUserUpdated, onOpenPasswordModal }) {
  const toast = useToast();
  const fileRef = useRef(null);
  const [nome, setNome] = useState(user?.nome || "");
  const [sobrenome, setSobrenome] = useState(user?.sobrenome || "");
  const [telefone, setTelefone] = useState(user?.telefone ? formatPhone(user.telefone) : "");
  const [statusPresenca, setStatusPresenca] = useState(user?.status_presenca || "disponivel");
  const [fotoPerfil, setFotoPerfil] = useState(user?.foto_perfil || null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setNome(user?.nome || "");
    setSobrenome(user?.sobrenome || "");
    setTelefone(user?.telefone ? formatPhone(user.telefone) : "");
    setStatusPresenca(user?.status_presenca || "disponivel");
    setFotoPerfil(user?.foto_perfil || null);
  }, [user]);

  const deptoObj = user?.departamento_chave ? deptosByKey?.[user.departamento_chave] : null;
  const setorNome = user?.departamento_nome || deptoObj?.nome || user?.departamento_chave || null;
  const setorIcone = user?.departamento_icone || deptoObj?.icone || "🏢";

  async function selecionarFoto(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      const dataUrl = await resizeImageToDataUrl(file, 256);
      setFotoPerfil(dataUrl);
      toast("Foto carregada. Clique em Salvar alterações para confirmar.", "info");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function atualizarStatusRapido(novoStatus) {
    setStatusPresenca(novoStatus);
    setSaving(true);
    try {
      const updated = await api.patch("/auth/me", { status_presenca: novoStatus });
      onUserUpdated(updated);
      toast("Status atualizado.");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function salvarPerfil(event) {
    event.preventDefault();
    const cleanedName = nome.trim();
    if (!cleanedName) {
      toast("Informe seu nome.", "error");
      return;
    }
    const phoneDigits = onlyDigits(telefone);
    if (phoneDigits && phoneDigits.length !== 10 && phoneDigits.length !== 11) {
      toast("Informe um telefone válido com DDD (10 ou 11 dígitos).", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.patch("/auth/me", {
        nome: cleanedName,
        sobrenome: sobrenome.trim() || null,
        telefone: phoneDigits || null,
        status_presenca: statusPresenca,
        foto_perfil: fotoPerfil || null,
      });
      onUserUpdated(updated);
      toast("Perfil atualizado com sucesso.");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      setSaving(false);
    }
  }

  const previewUser = {
    ...user,
    nome,
    foto_perfil: fotoPerfil,
    status_presenca: statusPresenca,
  };

  return (
    <div className="profile-layout">
      <section className="card profile-hero-card">
        <div className="profile-hero-top">
          <div className="profile-avatar-block">
            <UserAvatar user={previewUser} size={92} showStatus />
            <input
              ref={fileRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              hidden
              onChange={selecionarFoto}
            />
            <div className="profile-photo-actions">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => fileRef.current?.click()}
                disabled={saving}
              >
                {fotoPerfil ? "Trocar foto" : "Adicionar foto"}
              </button>
              {fotoPerfil && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setFotoPerfil(null)}
                  disabled={saving}
                >
                  Remover
                </button>
              )}
            </div>
          </div>

          <div className="profile-identity">
            <h2>{user?.nome}</h2>
            <div className="card-sub" style={{ fontSize: 13 }}>{user?.email}</div>
            <div className="profile-badges-row">
              <span className="role-tag role-admin">{user?.papel_nome || user?.papel}</span>
              <PresenceBadge status={statusPresenca} />
            </div>

            <div className="profile-sector-box">
              <span className="profile-sector-icon" aria-hidden="true">{setorIcone}</span>
              <div>
                <div className="profile-sector-lbl">Setor vinculado</div>
                <div className="profile-sector-val">
                  {setorNome || "Sem setor vinculado"}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="profile-presence-section">
          <div className="fl" style={{ marginBottom: 10 }}>Status de presença</div>
          <div className="presence-grid" role="radiogroup" aria-label="Status de presença">
            {PRESENCE_STATUSES.map((item) => {
              const active = statusPresenca === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  className={`presence-option ${active ? "active" : ""}`}
                  disabled={saving}
                  onClick={() => atualizarStatusRapido(item.key)}
                >
                  <span className="presence-option-dot" style={{ background: item.color }} />
                  <span className="presence-option-label">{item.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-hd">
          <div>
            <div className="card-title">Editar dados do perfil</div>
            <div className="card-sub">Atualize suas informações pessoais, foto e status</div>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onOpenPasswordModal}
          >
            Alterar senha
          </button>
        </div>

        <form className="role-form" onSubmit={salvarPerfil}>
          <div className="g2">
            <div className="fg">
              <label className="fl" htmlFor="profile-name">Nome *</label>
              <input
                id="profile-name"
                className="fi"
                required
                maxLength={200}
                value={nome}
                onChange={(event) => setNome(event.target.value)}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="profile-surname">Sobrenome</label>
              <input
                id="profile-surname"
                className="fi"
                maxLength={120}
                value={sobrenome}
                onChange={(event) => setSobrenome(event.target.value)}
              />
            </div>
          </div>

          <div className="g2">
            <div className="fg">
              <label className="fl" htmlFor="profile-phone">Telefone</label>
              <input
                id="profile-phone"
                className="fi"
                type="tel"
                inputMode="numeric"
                placeholder="(11) 99999-9999"
                maxLength={15}
                value={telefone}
                onChange={(event) => setTelefone(formatPhone(event.target.value))}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="profile-cpf">CPF</label>
              <input
                id="profile-cpf"
                className="fi"
                readOnly
                disabled
                value={user?.cpf ? formatCpf(user.cpf) : "Não informado"}
              />
            </div>
          </div>

          <div className="g2">
            <div className="fg">
              <label className="fl" htmlFor="profile-sector">Setor pertencente</label>
              <input
                id="profile-sector"
                className="fi"
                readOnly
                disabled
                value={setorNome ? `${setorIcone} ${setorNome}` : "Sem setor vinculado"}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="profile-role">Nível de acesso (Role)</label>
              <input
                id="profile-role"
                className="fi"
                readOnly
                disabled
                value={user?.papel_nome || user?.papel || "—"}
              />
            </div>
          </div>

          <div className="fg">
            <label className="fl" htmlFor="profile-email">E-mail</label>
            <input
              id="profile-email"
              className="fi"
              readOnly
              disabled
              value={user?.email || ""}
            />
          </div>

          <button className="btn btn-primary" type="submit" disabled={saving}>
            {saving ? "Salvando…" : "Salvar alterações"}
          </button>
        </form>
      </section>
    </div>
  );
}
