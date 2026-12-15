import { useEffect, useState } from "react";
import { api } from "../services/api";
import { formatCpf, formatPhone, isValidCpf, onlyDigits } from "../utils/format";
import ThemeToggle from "../components/ui/ThemeToggle";

const EMPTY_REGISTER = {
  nome: "",
  sobrenome: "",
  email: "",
  telefone: "",
  cpf: "",
  senha: "",
  confirmarSenha: "",
};

const EMPTY_RESET = {
  token: "",
  senhaNova: "",
  confirmarSenha: "",
};

export function readPasswordResetUrl() {
  if (typeof window === "undefined") return { isResetPath: false, token: "" };
  const params = new URLSearchParams(window.location.search);
  const token = (params.get("token") || "").trim();
  const pathname = window.location.pathname.replace(/\/+$/, "");
  return {
    isResetPath: pathname === "/reset-password",
    token,
  };
}

function clearResetUrl(targetPath = "/") {
  if (typeof window === "undefined") return;
  if (window.location.pathname !== targetPath || window.location.search) {
    window.history.replaceState({}, "", targetPath);
  }
}

export default function LoginPage({
  onLogin,
  onPasswordReset,
  onExitResetFlow,
  initialMode = "login",
  initialResetToken = "",
  theme,
  onToggleTheme,
}) {
  const [mode, setMode] = useState(() => (
    initialMode === "reset" || initialResetToken ? "reset" : initialMode
  ));
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [cadastro, setCadastro] = useState(EMPTY_REGISTER);
  const [resetForm, setResetForm] = useState(() => ({
    ...EMPTY_RESET,
    token: initialResetToken || "",
  }));
  const [tokenFromLink, setTokenFromLink] = useState(() => Boolean(initialResetToken));
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const { isResetPath, token } = readPasswordResetUrl();
    if (token) {
      setResetForm((current) => ({ ...current, token: current.token || token }));
      setTokenFromLink(true);
      setMode("reset");
      clearResetUrl("/reset-password");
    } else if (isResetPath) {
      setMode("reset");
    }
  }, []);

  function switchMode(nextMode, { preserveNotice = false } = {}) {
    if (nextMode === mode) return;
    setMode(nextMode);
    setErro("");
    if (!preserveNotice) setAviso("");
    if (nextMode === "login" || nextMode === "register") {
      clearResetUrl("/");
      onExitResetFlow?.();
    }
  }

  function setCadastroField(field, formatter) {
    return (event) => {
      const raw = event.target.value;
      const value = formatter ? formatter(raw) : raw;
      setCadastro((current) => ({ ...current, [field]: value }));
    };
  }

  function setResetField(field) {
    return (event) => {
      const value = event.target.value;
      if (field === "token") setTokenFromLink(false);
      setResetForm((current) => ({ ...current, [field]: value }));
    };
  }

  async function entrar(e) {
    e.preventDefault();
    setLoading(true);
    setErro("");
    setAviso("");
    try {
      const data = await api.login(email.trim(), senha);
      clearResetUrl("/");
      onLogin(data.access_token, data.user);
    } catch (err) {
      setErro(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function cadastrar(e) {
    e.preventDefault();
    setErro("");

    const nome = cadastro.nome.trim();
    const sobrenome = cadastro.sobrenome.trim();
    const telefoneDigits = onlyDigits(cadastro.telefone);
    const cpfDigits = onlyDigits(cadastro.cpf);

    if (!nome || !sobrenome) {
      setErro("Informe seu nome e sobrenome.");
      return;
    }
    if (telefoneDigits.length !== 10 && telefoneDigits.length !== 11) {
      setErro("Informe um telefone válido com DDD (10 ou 11 dígitos).");
      return;
    }
    if (!isValidCpf(cpfDigits)) {
      setErro("Informe um CPF válido.");
      return;
    }
    if (cadastro.senha.length < 8) {
      setErro("A senha deve ter pelo menos 8 caracteres.");
      return;
    }
    if (cadastro.senha !== cadastro.confirmarSenha) {
      setErro("A confirmação não corresponde à senha informada.");
      return;
    }

    setLoading(true);
    setAviso("");
    try {
      const emailNorm = cadastro.email.trim();
      const data = await api.register({
        nome,
        sobrenome,
        email: emailNorm,
        telefone: telefoneDigits,
        cpf: cpfDigits,
        senha: cadastro.senha,
      });
      if (data?.access_token && data?.user) {
        onLogin(data.access_token, data.user);
        return;
      }
      setCadastro(EMPTY_REGISTER);
      setEmail(emailNorm);
      setSenha("");
      setMode("login");
      setAviso(
        data?.mensagem
        || "Cadastro enviado! Aguarde um administrador aprovar sua conta e definir seu setor.",
      );
    } catch (err) {
      setErro(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function solicitarRecuperacao(e) {
    e.preventDefault();
    setErro("");
    setAviso("");
    const emailNorm = email.trim();
    if (!emailNorm) {
      setErro("Informe o e-mail da sua conta.");
      return;
    }
    setLoading(true);
    try {
      const data = await api.forgotPassword(emailNorm);
      setAviso(
        data?.mensagem
        || "Se o e-mail estiver cadastrado e ativo, você receberá as instruções para redefinir sua senha.",
      );
    } catch (err) {
      setErro(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function redefinirSenha(e) {
    e.preventDefault();
    setErro("");
    setAviso("");

    const tokenValue = resetForm.token.trim();
    if (tokenValue.length < 16) {
      setErro("Informe o código de recuperação válido enviado para o seu e-mail.");
      return;
    }
    if (resetForm.senhaNova.length < 8) {
      setErro("A nova senha deve ter pelo menos 8 caracteres.");
      return;
    }
    if (resetForm.senhaNova !== resetForm.confirmarSenha) {
      setErro("A confirmação não corresponde à nova senha informada.");
      return;
    }

    setLoading(true);
    try {
      const data = await api.resetPassword(tokenValue, resetForm.senhaNova);
      setResetForm(EMPTY_RESET);
      setTokenFromLink(false);
      setSenha("");
      clearResetUrl("/");
      setMode("login");
      setAviso(
        data?.mensagem
        || "Senha redefinida com sucesso. Faça login com sua nova senha.",
      );
      onPasswordReset?.();
    } catch (err) {
      setErro(err.message);
    } finally {
      setLoading(false);
    }
  }

  const isRegister = mode === "register";
  const isForgot = mode === "forgot";
  const isReset = mode === "reset";
  const isRecovery = isForgot || isReset;

  const subtitle = isRegister
    ? "Crie sua conta para acessar o sistema."
    : isForgot
      ? "Informe seu e-mail para receber o link de redefinição de senha."
      : isReset
        ? "Defina uma nova senha usando o código enviado para o seu e-mail."
        : "Organize solicitações internas entre setores.";

  const handleSubmit = isRegister
    ? cadastrar
    : isForgot
      ? solicitarRecuperacao
      : isReset
        ? redefinirSenha
        : entrar;

  return (
    <div className="login-wrap">
      <form
        className={`login-card ${isRegister ? "login-card-register" : ""}`}
        onSubmit={handleSubmit}
      >
        <div className="login-card-head">
          <div className="login-logo">Lucía</div>
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
        <div className="login-sub">{subtitle}</div>

        {!isRecovery && (
          <div className="auth-tabs" role="tablist" aria-label="Modo de acesso">
            <button
              type="button"
              role="tab"
              aria-selected={!isRegister}
              className={`auth-tab ${!isRegister ? "active" : ""}`}
              onClick={() => switchMode("login")}
              disabled={loading}
            >
              Entrar
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={isRegister}
              className={`auth-tab ${isRegister ? "active" : ""}`}
              onClick={() => switchMode("register")}
              disabled={loading}
            >
              Cadastrar
            </button>
          </div>
        )}

        {erro && <div className="login-err" role="alert">{erro}</div>}
        {aviso && <div className="login-ok" role="status">{aviso}</div>}

        {mode === "login" && (
          <>
            <div className="fg">
              <label className="fl" htmlFor="login-email">E-mail</label>
              <input
                id="login-email"
                className="fi"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div className="fg">
              <div className="auth-field-head">
                <label className="fl" htmlFor="login-password">Senha</label>
                <button
                  type="button"
                  className="auth-link"
                  onClick={() => switchMode("forgot")}
                  disabled={loading}
                >
                  Esqueci minha senha
                </button>
              </div>
              <input
                id="login-password"
                className="fi"
                type="password"
                autoComplete="current-password"
                value={senha}
                onChange={(e) => setSenha(e.target.value)}
                required
              />
            </div>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={loading}
              style={{ width: "100%", justifyContent: "center", marginTop: 4 }}
            >
              {loading ? "Entrando…" : "Entrar"}
            </button>
            <div className="auth-switch">
              Ainda não tem conta?{" "}
              <button
                type="button"
                className="auth-link"
                onClick={() => switchMode("register")}
                disabled={loading}
              >
                Cadastre-se
              </button>
            </div>
          </>
        )}

        {isForgot && (
          <>
            <div className="fg">
              <label className="fl" htmlFor="forgot-email">E-mail cadastrado</label>
              <input
                id="forgot-email"
                className="fi"
                type="email"
                autoComplete="email"
                placeholder="nome@empresa.com.br"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div className="form-hint" style={{ marginBottom: 14 }}>
              Enviaremos um link e um código temporário para redefinir sua senha.
            </div>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={loading}
              style={{ width: "100%", justifyContent: "center" }}
            >
              {loading ? "Enviando…" : "Enviar instruções"}
            </button>
            <div className="auth-switch-stack">
              <div>
                Já recebeu o código?{" "}
                <button
                  type="button"
                  className="auth-link"
                  onClick={() => switchMode("reset")}
                  disabled={loading}
                >
                  Informar código e nova senha
                </button>
              </div>
              <div>
                <button
                  type="button"
                  className="auth-link"
                  onClick={() => switchMode("login")}
                  disabled={loading}
                >
                  Voltar para o login
                </button>
              </div>
            </div>
          </>
        )}

        {isReset && (
          <>
            <div className="fg">
              <label className="fl" htmlFor="reset-token">Código de recuperação *</label>
              <input
                id="reset-token"
                className="fi"
                type="text"
                autoComplete="off"
                spellCheck={false}
                placeholder="Cole o código recebido por e-mail"
                value={resetForm.token}
                onChange={setResetField("token")}
                required
                autoFocus={!tokenFromLink}
              />
              {tokenFromLink && (
                <div className="form-hint">
                  Código preenchido automaticamente pelo link de recuperação.
                </div>
              )}
            </div>
            <div className="fg">
              <label className="fl" htmlFor="reset-password">Nova senha *</label>
              <input
                id="reset-password"
                className="fi"
                type="password"
                autoComplete="new-password"
                minLength={8}
                maxLength={72}
                placeholder="Mínimo 8 caracteres"
                value={resetForm.senhaNova}
                onChange={setResetField("senhaNova")}
                required
                autoFocus={tokenFromLink}
              />
            </div>
            <div className="fg">
              <label className="fl" htmlFor="reset-password-confirm">Confirmar nova senha *</label>
              <input
                id="reset-password-confirm"
                className="fi"
                type="password"
                autoComplete="new-password"
                minLength={8}
                maxLength={72}
                value={resetForm.confirmarSenha}
                onChange={setResetField("confirmarSenha")}
                required
              />
            </div>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={loading}
              style={{ width: "100%", justifyContent: "center", marginTop: 4 }}
            >
              {loading ? "Redefinindo…" : "Redefinir senha"}
            </button>
            <div className="auth-switch-stack">
              <div>
                Precisa de um novo código?{" "}
                <button
                  type="button"
                  className="auth-link"
                  onClick={() => switchMode("forgot")}
                  disabled={loading}
                >
                  Solicitar novamente
                </button>
              </div>
              <div>
                <button
                  type="button"
                  className="auth-link"
                  onClick={() => switchMode("login")}
                  disabled={loading}
                >
                  Voltar para o login
                </button>
              </div>
            </div>
          </>
        )}

        {isRegister && (
          <>
            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="register-name">Nome *</label>
                <input
                  id="register-name"
                  className="fi"
                  type="text"
                  autoComplete="given-name"
                  maxLength={80}
                  value={cadastro.nome}
                  onChange={setCadastroField("nome")}
                  required
                  autoFocus
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="register-surname">Sobrenome *</label>
                <input
                  id="register-surname"
                  className="fi"
                  type="text"
                  autoComplete="family-name"
                  maxLength={120}
                  value={cadastro.sobrenome}
                  onChange={setCadastroField("sobrenome")}
                  required
                />
              </div>
            </div>

            <div className="fg">
              <label className="fl" htmlFor="register-email">E-mail *</label>
              <input
                id="register-email"
                className="fi"
                type="email"
                autoComplete="email"
                placeholder="nome@empresa.com.br"
                value={cadastro.email}
                onChange={setCadastroField("email")}
                required
              />
            </div>

            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="register-phone">Telefone *</label>
                <input
                  id="register-phone"
                  className="fi"
                  type="tel"
                  inputMode="numeric"
                  autoComplete="tel"
                  placeholder="(11) 99999-9999"
                  maxLength={15}
                  value={cadastro.telefone}
                  onChange={setCadastroField("telefone", formatPhone)}
                  required
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="register-cpf">CPF *</label>
                <input
                  id="register-cpf"
                  className="fi"
                  type="text"
                  inputMode="numeric"
                  placeholder="000.000.000-00"
                  maxLength={14}
                  value={cadastro.cpf}
                  onChange={setCadastroField("cpf", formatCpf)}
                  required
                />
              </div>
            </div>

            <div className="g2">
              <div className="fg">
                <label className="fl" htmlFor="register-password">Senha *</label>
                <input
                  id="register-password"
                  className="fi"
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={72}
                  placeholder="Mínimo 8 caracteres"
                  value={cadastro.senha}
                  onChange={setCadastroField("senha")}
                  required
                />
              </div>
              <div className="fg">
                <label className="fl" htmlFor="register-password-confirm">Confirmar senha *</label>
                <input
                  id="register-password-confirm"
                  className="fi"
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={72}
                  value={cadastro.confirmarSenha}
                  onChange={setCadastroField("confirmarSenha")}
                  required
                />
              </div>
            </div>

            <div className="form-hint" style={{ marginBottom: 14 }}>
              Seu cadastro ficará pendente até que um administrador aprove sua conta e defina o seu setor.
            </div>

            <button
              className="btn btn-primary"
              type="submit"
              disabled={loading}
              style={{ width: "100%", justifyContent: "center" }}
            >
              {loading ? "Enviando…" : "Solicitar cadastro"}
            </button>
            <div className="auth-switch">
              Já possui uma conta?{" "}
              <button
                type="button"
                className="auth-link"
                onClick={() => switchMode("login")}
                disabled={loading}
              >
                Entrar
              </button>
            </div>
          </>
        )}
      </form>
    </div>
  );
}
