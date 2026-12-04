export default function ThemeToggle({ theme, onToggle }) {
  const dark = theme === "dark";
  return (
    <button
      className="btn btn-ghost theme-toggle"
      type="button"
      onClick={onToggle}
      aria-pressed={dark}
      aria-label={dark ? "Ativar tema claro" : "Ativar tema escuro"}
    >
      <span aria-hidden="true">{dark ? "☀" : "☾"}</span>
      {dark ? "Tema claro" : "Tema escuro"}
    </button>
  );
}
