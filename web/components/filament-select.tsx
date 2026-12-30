"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Search, X } from "lucide-react";
import type { Material } from "@/lib/types";

export default function FilamentSelect({
  label,
  sourceColor,
  materials,
  value,
  disabled,
  onChange,
}: {
  label: string;
  sourceColor: string;
  materials: Material[];
  value: string;
  disabled?: boolean;
  onChange: (value: string) => Promise<boolean | undefined>;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const focusOnOpen = useRef(false);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [pending, setPending] = useState<string | undefined>();
  const [position, setPosition] = useState<CSSProperties>({});
  const selected = materials.find((m) => m.id === (pending ?? value));
  const filtered = materials.filter((m) =>
    `${m.color} ${m.material}`
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  const locked = disabled || pending !== undefined || !materials.length;

  function close(restoreFocus = false) {
    setOpen(false);
    setQuery("");
    if (restoreFocus) trigger.current?.focus({ preventScroll: true });
  }
  function show(keyboard = false) {
    if (locked) return;
    focusOnOpen.current = keyboard;
    setQuery("");
    setOpen(true);
  }
  async function choose(next: string) {
    if (locked) return;
    close(true);
    if (next === value) return;
    setPending(next);
    try {
      await onChange(next);
    } finally {
      setPending(undefined);
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) {
          trigger.current?.focus({ preventScroll: true });
        }
      });
    }
  }
  function options() {
    return Array.from(
      panel.current?.querySelectorAll<HTMLButtonElement>('[role="option"]') ||
        [],
    );
  }
  function keyboard(event: KeyboardEvent<HTMLDivElement>) {
    const choices = options();
    const input = event.target === search.current;
    const index = choices.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === "Tab") {
      // Resume the page's normal tab order at the originating field.
      close(true);
    } else if (
      ["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) &&
      (!input || event.key.startsWith("Arrow"))
    ) {
      event.preventDefault();
      let next = event.key === "ArrowDown" ? index + 1 : index - 1;
      if (event.key === "Home") next = 0;
      if (event.key === "End" || (event.key === "ArrowUp" && index === -1))
        next = choices.length - 1;
      choices[(next + choices.length) % choices.length]?.focus({
        preventScroll: true,
      });
      choices[(next + choices.length) % choices.length]?.scrollIntoView({
        block: "nearest",
      });
    } else if (
      !input &&
      event.key.length === 1 &&
      !event.ctrlKey &&
      !event.metaKey &&
      event.key !== " "
    ) {
      event.preventDefault();
      setQuery(event.key);
      search.current?.focus({ preventScroll: true });
    }
  }

  useEffect(() => {
    if (!open) return;
    function place() {
      const rect = trigger.current?.getBoundingClientRect();
      if (!rect) return;
      const viewport = window.visualViewport;
      const top = viewport?.offsetTop || 0;
      const bottom = top + (viewport?.height || window.innerHeight);
      const below = bottom - rect.bottom - 20;
      const above = rect.top - top - 20;
      const upwards = below < 280 && above > below;
      const maxHeight = Math.min(
        410,
        Math.max(140, upwards ? above : below),
        bottom - top - 24,
      );
      const width = Math.min(rect.width, window.innerWidth - 24);
      setPosition({
        position: "fixed",
        width,
        left: Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)),
        maxHeight,
        ...(upwards
          ? { bottom: window.innerHeight - rect.top + 8 }
          : {
              top: Math.max(
                top + 12,
                Math.min(rect.bottom + 8, bottom - maxHeight - 12),
              ),
            }),
      });
    }
    function outside(event: PointerEvent) {
      if (
        !panel.current?.contains(event.target as Node) &&
        !trigger.current?.contains(event.target as Node)
      )
        close();
    }
    function scroll(event: Event) {
      if (!panel.current?.contains(event.target as Node)) place();
    }
    place();
    const frame = requestAnimationFrame(() => {
      if (focusOnOpen.current) {
        const choices = options();
        (
          choices.find((b) => b.getAttribute("aria-selected") === "true") ||
          choices[0]
        )?.focus({ preventScroll: true });
      }
    });
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", scroll, true);
    window.visualViewport?.addEventListener("resize", place);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", scroll, true);
      window.visualViewport?.removeEventListener("resize", place);
    };
  }, [open]);

  return (
    <div className="filament-field">
      <span className="filament-source" id={id + "-label"}>
        <span
          className="filament-source-dot"
          style={{ backgroundColor: sourceColor }}
          aria-hidden="true"
        />
        {label}
      </span>
      <button
        ref={trigger}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id + "-list" : undefined}
        aria-labelledby={id + "-label " + id + "-value"}
        aria-busy={pending !== undefined}
        disabled={locked}
        className={`filament-trigger ${open ? "is-open" : ""} ${selected ? "has-selection" : ""}`}
        onClick={(event) => (open ? close() : show(event.detail === 0))}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!open) show(true);
            else {
              const choices = options();
              (event.key === "ArrowUp" ? choices.at(-1) : choices[0])?.focus();
            }
          } else if (event.key === "Escape") close();
        }}
      >
        <span
          className={`filament-chip ${selected ? "" : "is-empty"}`}
          style={selected ? { backgroundColor: selected.hex } : undefined}
          aria-hidden="true"
        />
        <span className="filament-trigger-copy">
          <span id={id + "-value"}>
            {selected?.color || "Choose a filament color"}
          </span>
          <small>
            {pending !== undefined
              ? "Saving color…"
              : selected?.material || "Select a color for this region"}
          </small>
        </span>
        {pending !== undefined ? (
          <span className="filament-saving" aria-hidden="true" />
        ) : (
          <ChevronDown size={17} aria-hidden="true" />
        )}
      </button>
      {open &&
        createPortal(
          <div
            ref={panel}
            className="filament-menu"
            style={position}
            onKeyDown={keyboard}
          >
            <div className="filament-search">
              <Search size={17} aria-hidden="true" />
              <input
                ref={search}
                type="search"
                placeholder="Find a color…"
                aria-label={`Search colors for ${label}`}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              {query && (
                <button
                  type="button"
                  aria-label="Clear color search"
                  onClick={() => {
                    setQuery("");
                    search.current?.focus();
                  }}
                >
                  <X size={15} />
                </button>
              )}
            </div>
            <div className="filament-menu-caption">
              <span>Available colors</span>
              <span>{filtered.length}</span>
            </div>
            <div
              id={id + "-list"}
              role="listbox"
              aria-label={`Colors for ${label}`}
              className="filament-options"
            >
              {filtered.map((m) => (
                <button
                  type="button"
                  role="option"
                  tabIndex={-1}
                  aria-selected={m.id === value}
                  key={m.id}
                  className="filament-choice"
                  onClick={() => void choose(m.id)}
                >
                  <span
                    className="filament-chip"
                    style={{ backgroundColor: m.hex }}
                    aria-hidden="true"
                  />
                  <span className="filament-choice-copy">
                    <span>{m.color}</span>
                    <small>{m.material}</small>
                  </span>
                  {m.id === value && <Check size={17} aria-hidden="true" />}
                </button>
              ))}
            </div>
            {!filtered.length && (
              <p className="filament-no-results" role="status">
                No colors match “{query}”. Try another name.
              </p>
            )}
          </div>,
          document.body,
        )}
    </div>
  );
}
