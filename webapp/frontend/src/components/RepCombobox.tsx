import React, { useEffect, useMemo, useRef, useState } from "react";
import type { SalesRep } from "../types";

interface RepComboboxProps {
  reps: SalesRep[];
  value: string;
  onChange: (name: string, repId?: string) => void;
  placeholder?: string;
  required?: boolean;
  className?: string;
}

/**
 * Compact, scrollable rep picker.
 * Keeps the dropdown hidden until the user starts typing, then shows only
 * matching names in a small scrollable list (max-h-48).
 */
export const RepCombobox: React.FC<RepComboboxProps> = ({
  reps,
  value,
  onChange,
  placeholder = "Start typing a rep name…",
  required = false,
  className = "",
}) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const matches = useMemo(() => {
    const q = value.trim().toLowerCase();
    if (!q) return [];
    return reps.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        r.rep_id.toLowerCase().includes(q)
    );
  }, [reps, value]);

  const showList = open && value.trim().length > 0 && matches.length > 0;

  return (
    <div ref={wrapRef} className={`relative ${className}`}>
      <input
        type="text"
        required={required}
        value={value}
        onFocus={() => {
          if (value.trim().length > 0) setOpen(true);
        }}
        onChange={(e) => {
          const next = e.target.value;
          const exact = reps.find((r) => r.name.toLowerCase() === next.trim().toLowerCase());
          onChange(next, exact?.rep_id);
          setOpen(next.trim().length > 0);
        }}
        placeholder={placeholder}
        autoComplete="off"
        className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
      />

      {showList && (
        <ul className="absolute z-40 mt-1 max-h-48 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg dark:border-slate-700 dark:bg-slate-900">
          {matches.map((r) => (
            <li key={`${r.name}-${r.rep_id}`}>
              <button
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onChange(r.name, r.rep_id);
                  setOpen(false);
                }}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-blue-50 dark:hover:bg-blue-500/15"
              >
                <span className="font-medium text-slate-900 dark:text-slate-100">{r.name}</span>
                <span className="truncate font-mono text-[11px] text-slate-400">{r.rep_id}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
