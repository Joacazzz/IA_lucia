import { useMemo } from "react";
import { EMOJI_CATEGORIES } from "./constants";

export default function EmojiPickerPopover({
  activeTab,
  query,
  onTabChange,
  onQueryChange,
  onSelect,
}) {
  const normalized = query
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

  const items = useMemo(() => {
    if (normalized) {
      const seen = new Set();
      const matched = [];
      for (const cat of EMOJI_CATEGORIES) {
        for (const item of cat.items) {
          if (seen.has(item.e)) continue;
          if (item.k.includes(normalized) || item.e.includes(normalized)) {
            seen.add(item.e);
            matched.push(item);
          }
        }
      }
      return matched;
    }
    const cat = EMOJI_CATEGORIES.find((c) => c.id === activeTab) || EMOJI_CATEGORIES[0];
    return cat.items;
  }, [activeTab, normalized]);

  return (
    <div className="emoji-popover" role="dialog" aria-label="Seletor de emojis">
      <div className="emoji-search-wrap">
        <input
          type="search"
          className="input emoji-search-input"
          placeholder="Buscar emoji (ex.: ok, fogo, cafe…)"
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          autoFocus
        />
      </div>
      {!normalized && (
        <div className="emoji-tabs" role="tablist">
          {EMOJI_CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              role="tab"
              aria-selected={activeTab === cat.id}
              className={`emoji-tab ${activeTab === cat.id ? "active" : ""}`}
              title={cat.label}
              onClick={() => onTabChange(cat.id)}
            >
              {cat.icon}
            </button>
          ))}
        </div>
      )}
      <div className="emoji-grid">
        {items.length === 0 ? (
          <div className="emoji-empty">Nenhum emoji encontrado.</div>
        ) : (
          items.map((item, idx) => (
            <button
              key={`${item.e}-${idx}`}
              type="button"
              className="emoji-btn"
              title={item.k.split(" ")[0]}
              onClick={() => onSelect(item.e)}
            >
              {item.e}
            </button>
          ))
        )}
      </div>
    </div>
  );
}
