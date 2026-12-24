import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

// The plan is one request, so steps advance on a timer that roughly matches
// where the backend spends its time. The last step waits for the real answer.
const STEPS = [
  { key: "routes", at: 0 },
  { key: "timing", at: 1400 },
  { key: "forecasts", at: 2800 },
  { key: "scoring", at: 4400 },
] as const;

interface Props {
  from?: string;
  to?: string;
}

function Truck() {
  const wheel = (cx: number) => (
    <g className="origin-center animate-spin transform-fill [animation-duration:0.5s]">
      <circle cx={cx} cy="0" r="6.5" fill="#1e2321" />
      <circle cx={cx} cy="0" r="2.6" fill="#cfc8b8" />
      <path d={`M${cx - 4.5} 0h9M${cx} -4.5v9`} stroke="#4a504c" strokeWidth="1.2" />
    </g>
  );
  return (
    <g transform="translate(96 78)">
      {/* body bobs on its suspension; wheels stay on the road */}
      <g className="animate-bob">
        <rect x="0" y="-38" width="74" height="30" rx="3" fill="#fbfaf6" stroke="#1e2321" strokeWidth="2" />
        <rect x="0" y="-16" width="74" height="4" fill="#f2b632" />
        <text x="37" y="-24" textAnchor="middle" className="fill-ink font-display text-[9px] font-bold tracking-[0.18em]">
          LANECAST
        </text>
        <rect x="74" y="-12" width="6" height="4" fill="#1e2321" />
        <path d="M80 -8V-30a3 3 0 0 1 3-3h13l9 11v14z" fill="#0d6b4e" stroke="#1e2321" strokeWidth="2" strokeLinejoin="round" />
        <path d="M86 -28h9l6 8h-15z" fill="#e3efe8" />
        <rect x="103" y="-14" width="3" height="3" rx="1" fill="#f2b632" />
      </g>
      <g transform="translate(0 -4)">
        {wheel(14)}
        {wheel(58)}
        {wheel(94)}
      </g>
    </g>
  );
}

function Cloud({ delay, y, rain }: { delay: string; y: number; rain?: boolean }) {
  return (
    <g className="animate-drift" style={{ animationDelay: delay }}>
      <g transform={`translate(0 ${y})`}>
        <path d="M8 14a7 7 0 0 1 2-13.6A10 10 0 0 1 29 2a7 7 0 0 1 1 12z" fill="#ffffff" stroke="#cfc8b8" strokeWidth="1.2" />
        {rain &&
          [10, 17, 24].map((x, i) => (
            <line
              key={x}
              x1={x}
              y1="18"
              x2={x - 2}
              y2="24"
              stroke="#4f86b5"
              strokeWidth="1.6"
              strokeLinecap="round"
              className="animate-rain"
              style={{ animationDelay: `${i * 0.18}s` }}
            />
          ))}
      </g>
    </g>
  );
}

export function PlanningLoader({ from, to }: Props) {
  const { t } = useTranslation();
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const start = performance.now();
    const id = setInterval(() => setElapsed(performance.now() - start), 200);
    return () => clearInterval(id);
  }, []);

  const active = STEPS.reduce((acc, s, i) => (elapsed >= s.at ? i : acc), 0);

  return (
    <div className="absolute inset-0 z-20 grid animate-rise place-items-center bg-paper/55 backdrop-blur-[2px]" role="status" aria-live="polite">
      <div className="w-[min(360px,calc(100%-32px))] overflow-hidden rounded-2xl bg-panel shadow-float">
        <svg viewBox="0 0 320 120" className="block w-full bg-[linear-gradient(var(--color-paper),var(--color-sand))]" aria-hidden>
          <Cloud delay="0s" y={16} />
          <Cloud delay="-2.6s" y={8} rain />
          <Cloud delay="-5s" y={22} />
          {/* distant hills */}
          <path d="M0 84 Q50 66 100 80 T200 76 T320 80 V90 H0z" fill="#dfe6d8" />
          {/* road */}
          <rect x="0" y="84" width="320" height="36" fill="#2b302d" />
          <line x1="0" y1="102" x2="320" y2="102" stroke="#f2b632" strokeWidth="2.4" strokeDasharray="16 12" className="animate-road" />
          <line x1="0" y1="86" x2="320" y2="86" stroke="#4a504c" strokeWidth="1" />
          {/* roadside reflector posts sliding past */}
          <line x1="0" y1="80" x2="320" y2="80" stroke="#fbfaf6" strokeWidth="8" strokeDasharray="2.5 61.5" className="animate-posts" />
          <Truck />
        </svg>

        <div className="px-5 pb-5 pt-4">
          <p className="font-display text-[17px] font-semibold leading-tight">{t("loader.title")}</p>
          {from && to && (
            <p className="mt-0.5 truncate text-[12.5px] text-muted">
              {from} <span className="inline-block rtl:-scale-x-100">→</span> {to}
            </p>
          )}

          <ol className="mt-3.5 space-y-2">
            {STEPS.map((s, i) => {
              const state = i < active ? "done" : i === active ? "active" : "todo";
              return (
                <li key={s.key} className={`flex items-center gap-2.5 text-[13px] transition-colors ${state === "todo" ? "text-muted/70" : "text-ink"}`}>
                  <span
                    className={`grid size-[18px] shrink-0 place-items-center rounded-full border-2 transition-colors ${
                      state === "done" ? "border-sign bg-sign text-white" : state === "active" ? "border-amber" : "border-line-2"
                    }`}
                  >
                    {state === "done" && (
                      <svg viewBox="0 0 12 12" width="9" height="9" aria-hidden>
                        <path d="M2 6.5l2.5 2.5L10 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    )}
                    {state === "active" && <span className="size-1.5 animate-pulse rounded-full bg-amber" />}
                  </span>
                  <span className={state === "active" ? "font-medium" : ""}>{t(`loader.${s.key}`)}</span>
                </li>
              );
            })}
          </ol>

          <div className="mt-4 h-1 overflow-hidden rounded-full bg-sand">
            <div className="h-full animate-fill rounded-full bg-ink" />
          </div>
        </div>
      </div>
    </div>
  );
}
