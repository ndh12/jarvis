import React from "react";

export type Act = (fn: () => Promise<unknown>, ok?: string) => Promise<boolean>;

export const money = (n: number | null | undefined) => (n == null ? "미정" : "₩ " + n.toLocaleString("ko-KR"));
export const num = (n: number | null | undefined) => (n == null ? "-" : n.toLocaleString("ko-KR"));
/** "12,000원" 같은 입력 → 12000 (빈칸이면 null) */
export const parseMoney = (s: string) => {
  const d = s.replace(/[^\d]/g, "");
  return d ? Number(d) : null;
};
export const dot = (s: string | null | undefined) => (s ? s.slice(5, 10).replace("-", ".") : "");

export function Panel({
  title,
  subtitle,
  children,
  className = "",
  action,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  className?: string;
  action?: React.ReactNode;
}) {
  return (
    <section className={"panel " + className}>
      <div className="panel-head">
        <div>
          <span>{subtitle}</span>
          <h2>{title}</h2>
        </div>
        {action || <span className="corner-mark">⌁</span>}
      </div>
      {children}
      <i className="panel-corner" />
    </section>
  );
}

export function Chips<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="hud-chips" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" className={value === o.id ? "on" : ""} aria-pressed={value === o.id} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
