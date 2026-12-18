import { useEffect, useId, useRef, useState } from "react";
import { api } from "../lib/api";
import type { Place } from "../types";
import { Spinner, inputCls, labelCls } from "./ui";

interface Props {
  label: string;
  marker: "origin" | "destination";
  value: Place | null;
  onChange: (p: Place | null) => void;
  placeholder: string;
}

function placeLabel(p: Place) {
  return p.region ? `${p.name}, ${p.region}` : p.name;
}

export function PlaceInput({ label, marker, value, onChange, placeholder }: Props) {
  const id = useId();
  const [text, setText] = useState(value ? placeLabel(value) : "");
  const [results, setResults] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const typed = useRef(false);

  useEffect(() => {
    setText(value ? placeLabel(value) : "");
  }, [value]);

  useEffect(() => {
    if (!typed.current) return;
    const q = text.trim();
    if (q.length < 2) {
      setResults([]);
      return;
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      setLoading(true);
      api
        .geocode(q, ctrl.signal)
        .then((r) => {
          setResults(r);
          setActive(0);
          setError(r.length ? null : "No matches");
        })
        .catch((e: Error) => e.name !== "AbortError" && setError(e.message))
        .finally(() => setLoading(false));
    }, 220);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [text]);

  const pick = (p: Place) => {
    typed.current = false;
    onChange(p);
    setOpen(false);
    setResults([]);
  };

  const showList = open && (results.length > 0 || error) && text.trim().length >= 2 && !value;

  return (
    <div className="relative flex flex-col gap-1.5">
      <label htmlFor={id} className={labelCls}>
        {label}
      </label>
      <div className="relative flex items-center">
        <span
          aria-hidden
          className={`pointer-events-none absolute left-3 size-2.5 border-[2.5px] border-ink ${
            marker === "origin" ? "rounded-full bg-card" : "rounded-[2px] bg-ink"
          }`}
        />
        <input
          id={id}
          value={text}
          placeholder={placeholder}
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-expanded={!!showList}
          aria-controls={`${id}-list`}
          className={`${inputCls} pl-8 pr-9`}
          onChange={(e) => {
            typed.current = true;
            setText(e.target.value);
            setOpen(true);
            setError(null);
            if (value) onChange(null);
          }}
          onFocus={(e) => {
            e.target.select();
            setOpen(true);
          }}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (!open || !results.length) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((a) => (a + 1) % results.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((a) => (a - 1 + results.length) % results.length);
            } else if (e.key === "Enter") {
              e.preventDefault();
              pick(results[active]);
            } else if (e.key === "Escape") {
              setOpen(false);
            }
          }}
        />
        {loading && <Spinner className="absolute right-3" />}
      </div>
      {showList && (
        <ul
          id={`${id}-list`}
          role="listbox"
          className="absolute inset-x-0 top-full z-20 mt-1 animate-rise rounded-lg border border-line-2 bg-card p-1 shadow-float"
        >
          {results.map((p, i) => (
            <li
              key={`${p.lat},${p.lon}`}
              role="option"
              aria-selected={i === active}
              className={`flex cursor-pointer flex-col rounded-md px-2.5 py-1.5 ${i === active ? "bg-amber-soft" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(p);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <strong className="font-medium">{p.name}</strong>
              <span className="text-[12.5px] text-muted">{p.region}</span>
            </li>
          ))}
          {!results.length && error && <li className="px-2.5 py-1.5 text-muted">{error}</li>}
        </ul>
      )}
    </div>
  );
}
