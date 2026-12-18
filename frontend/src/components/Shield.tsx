/** Highway number drawn like its road sign: Interstate, US route, or state route. */
export function Shield({ road }: { road: string }) {
  const m = road.match(/^(I|US|[A-Z]{2})[\s-]?(\d+[A-Z]?)/);
  if (!m) return <span className="truncate text-[12.5px] text-ink-2">{road}</span>;
  const [, kind, num] = m;
  const wide = num.length > 2;
  const text = "font-display font-bold";

  if (kind === "I") {
    return (
      <svg viewBox="0 0 34 32" width={wide ? 34 : 28} height="22" className="shrink-0" role="img" aria-label={`Interstate ${num}`}>
        <path d="M3 2h28c1 4 2 10 0 16-2 6-8 10-14 12C11 28 5 24 3 18 1 12 2 6 3 2z" fill="#1f4f9c" stroke="#fff" strokeWidth="1.5" />
        <path d="M3.3 2h27.4c.3 1.6.6 3.3.7 5H2.6c.1-1.7.4-3.4.7-5z" fill="#c8322b" />
        <text x="17" y="22" textAnchor="middle" fill="#fff" fontSize={wide ? 11 : 13} className={text}>
          {num}
        </text>
      </svg>
    );
  }
  if (kind === "US") {
    return (
      <svg viewBox="0 0 34 32" width={wide ? 32 : 26} height="22" className="shrink-0" role="img" aria-label={`US Route ${num}`}>
        <path d="M4 2h26l1 6c0 9-6 18-14 22C9 26 3 17 3 8z" fill="#fff" stroke="#1e2321" strokeWidth="2" />
        <text x="17" y="21" textAnchor="middle" fill="#1e2321" fontSize={wide ? 11 : 13} className={text}>
          {num}
        </text>
      </svg>
    );
  }
  return (
    <span className="inline-flex shrink-0 items-baseline gap-0.5 rounded-[9px] border-[1.5px] border-ink bg-white px-1.5 font-display text-[12.5px] font-bold leading-tight">
      <span className="text-[9px] font-semibold">{kind}</span>
      {num}
    </span>
  );
}
