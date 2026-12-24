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
        className="relative h-[18px] w-8 rounded-full bg-line-2 transition-colors peer-checked:bg-sign peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent after:absolute after:left-0.5 after:top-0.5 after:size-3.5 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-3.5"
      />
      {children}
    </label>
  );
}

export const labelCls = "text-[13px] font-medium text-ink-2";
export const inputCls =
  "h-10 w-full rounded-[10px] border border-line-2 bg-card px-3 text-[15px] transition placeholder:text-muted hover:border-muted focus:border-accent focus:outline-none focus:ring-4 focus:ring-accent/15 aria-[invalid=true]:border-danger";

/**
 * "Karachi → Lahore". The pair is isolated (<bdi>) and takes the direction of the place
 * names themselves, so the arrow always points from the origin to the destination:
 * Latin names in an Urdu page stay left-to-right, Urdu names turn the arrow around.
 */
export function Lane({ from, to }: { from: ReactNode; to: ReactNode }) {
  return (
    <bdi>
      {from} <span className="inline-block [&:dir(rtl)]:-scale-x-100">→</span> {to}
    </bdi>
  );
}
