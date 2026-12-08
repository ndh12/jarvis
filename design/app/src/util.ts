import type { Task } from "./api";

export const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
export const pad = (n: number) => String(n).padStart(2, "0");
export const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parse = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
export const addDays = (s: string, n: number) => {
  const d = parse(s);
  d.setDate(d.getDate() + n);
  return ymd(d);
};
/** 2026-12-05 → 12월 5일 토요일 */
export const longDate = (s: string) => {
  const d = parse(s);
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${WEEK[d.getDay()]}요일`;
};
/** 2026-12-05 → 12.05 */
export const dot = (s: string | null) => (s ? s.slice(5, 10).replace("-", ".") : "");
export const money = (n: number | null | undefined) => (n == null ? "금액 미정" : "₩" + n.toLocaleString("ko-KR"));
export const ROUTINE: Record<string, string> = { daily: "매일", weekdays: "평일", weekly: "매주" };

/** 특정 날짜에 보여줄 할 일: 날짜 미지정(미완료 또는 오늘 완료) + 그날 할 일 + (오늘이면) 밀린 할 일 */
export function tasksFor(tasks: Task[], day: string, today: string) {
  return tasks.filter((t) => {
    if (t.archived || t.deleted_at) return false;
    const doneToday = t.done && (t.done_at || "").slice(0, 10) === today;
    if (!t.due) return !t.done || doneToday;
    if (t.due === day) return true;
    return day === today && t.due < today && (!t.done || doneToday);
  });
}

export function taskDetail(t: Task, today: string) {
  return [
    t.due && t.due !== today ? (t.due < today && !t.done ? `${dot(t.due)} 지남` : dot(t.due)) : "",
    t.reminder ? `알림 ${t.reminder.slice(5).replace("-", ".").replace("T", " ")}` : "",
    t.routine ? ROUTINE[t.routine] : "",
    t.subtasks.length ? `하위 ${t.subtasks.filter((s) => s.done).length}/${t.subtasks.length}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
