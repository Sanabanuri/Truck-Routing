import type { ReactNode } from "react";

export function Spinner({ light = false, className = "" }: { light?: boolean; className?: string }) {
  return (
    <span
      className={`inline-block size-3.5 animate-spin rounded-full border-2 ${
        light ? "border-on-ink/35 border-t-on-ink" : "border-line-2 border-t-ink"
      } ${className}`}
    />
  );
}

export function Swatch({ color, className = "" }: { color: string; className?: string }) {
  return <i className={`inline-block size-2 shrink-0 rounded-[2px] ${className}`} style={{ background: color }} />;
}

export function Toggle({
  checked,
  onChange,
  children,
  title,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  children: ReactNode;
  title?: string;
}) {
  return (
    <label title={title} className="inline-flex cursor-pointer select-none items-center gap-2 font-medium text-ink-2">
      <input type="checkbox" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span
        aria-hidden
        className="relative h-[18px] w-8 rounded-full bg-line-2 transition-colors peer-checked:bg-sign peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-amber after:absolute after:left-0.5 after:top-0.5 after:size-3.5 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-3.5"
      />
      {children}
    </label>
  );
}

export const labelCls = "text-[11.5px] font-semibold uppercase tracking-[0.06em] text-ink-2";
export const inputCls =
  "h-10 w-full rounded-lg border border-line-2 bg-card px-3 transition hover:border-muted focus:border-ink focus:outline-none focus:ring-3 focus:ring-amber/35 aria-[invalid=true]:border-danger";
