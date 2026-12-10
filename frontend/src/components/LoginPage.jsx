import { useState } from "react";
import { api } from "../api";
import { formatCpf, formatPhone, isValidCpf, onlyDigits } from "../utils";
import ThemeToggle from "./ThemeToggle";

const EMPTY_REGISTER = {
  nome: "",
  sobrenome: "",
  email: "",
  telefone: "",
  cpf: "",
  senha: "",
  confirmarSenha: "",
};

export default function LoginPage({ onLogin, theme, onToggleTheme }) {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [cadastro, setCadastro] = useState(EMPTY_REGISTER);
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  function switchMode(nextMode) {
    if (nextMode === mode) return;
    setMode(nextMode);
    setErro("");
    setAviso("");
  }

  function setCadastroField(field, formatter) {
    return (event) => {
      const raw = event.target.value;
      const value = formatter ? formatter(raw) : raw;
      setCadastro((current) => ({ ...current, [field]: value }));
    };
  }

  async function entrar(e) {
    e.preventDefault();
    setLoading(true);
    setErro("");
    setAviso("");
    try {
      const data = await api.login(email.trim(), senha);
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

  const isRegister = mode === "register";

  return (
    <div className="login-wrap">
      <form
        className={`login-card ${isRegister ? "login-card-register" : ""}`}
        onSubmit={isRegister ? cadastrar : entrar}
      >
        <div className="login-card-head">
          <div className="login-logo">Lucía</div>
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
        <div className="login-sub">
          {isRegister
            ? "Crie sua conta para acessar o sistema."
            : "Organize solicitações internas entre setores."}
        </div>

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

        {erro && <div className="login-err" role="alert">{erro}</div>}
        {aviso && <div className="login-ok" role="status">{aviso}</div>}

        {!isRegister ? (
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
              <label className="fl" htmlFor="login-password">Senha</label>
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
        ) : (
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
