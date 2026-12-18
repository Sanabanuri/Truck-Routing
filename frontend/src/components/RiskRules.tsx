import { RISK, RISK_KEYS } from "../lib/format";
import { Swatch } from "./ui";

const ROWS: Array<[string, string[]]> = [
  ["Wind", ["< 25 mph", "25–34", "35–44", "45–54", "≥ 55"]],
  ["Rain", ["< 0.10 in/hr", "0.10–0.25", "0.25–0.50", "0.50–1.00", "> 1.00"]],
  ["Snow", ["< 0.5 in/hr", "0.5–1.0", "1.0–2.0", "2.0–3.0", "> 3.0"]],
];

const cell = "border-b border-line px-[3px] py-1.5 text-left align-top";

export function RiskRules() {
  return (
    <details className="mt-5 border-t border-line pt-3">
      <summary className="cursor-pointer font-semibold text-ink-2">How risk is scored</summary>
      <table className="mt-2.5 w-full border-collapse text-[11.5px] tabular-nums">
        <thead>
          <tr>
            <th className={cell} />
            {RISK_KEYS.map((k) => (
              <th key={k} className={`${cell} whitespace-nowrap font-semibold`}>
                <Swatch color={RISK[k].color} className="mr-1" />
                {RISK[k].label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([name, cells]) => (
            <tr key={name}>
              <th className={`${cell} font-semibold`}>{name}</th>
              {cells.map((c, i) => (
                <td key={i} className={cell}>
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="mt-2.5 list-disc space-y-1 pl-[18px] text-[12.5px] text-ink-2">
        <li>Each checkpoint takes its worst condition, using the forecast for the hour the truck gets there.</li>
        <li>Wind 45–54 mph with a load over 30,000 lb is No Travel. Wind 35–44 mph with a load over 40,000 lb is Severe.</li>
        <li>A checkpoint covers the road halfway to its neighbours, which gives the miles at each level.</li>
        <li>
          Best route: fewest Severe miles, then fewest High miles, then lowest average risk, then shortest time. A route with any No
          Travel miles is never recommended.
        </li>
        <li>Where bands share an edge (rain at 0.25 in/hr), the value counts in the more severe band.</li>
      </ul>
    </details>
  );
}
