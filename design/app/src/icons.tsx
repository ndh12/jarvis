// design/build.py의 아이콘 경로를 그대로 옮김 (24×24, 선 1.6)
const PATHS = {
  home: "M3 10 12 3 21 10V21H15V14H9V21H3Z",
  chat: "M21 11A9 9 0 0 1 12 20H4L2 22V12A10 10 0 0 1 21 11Z",
  book: "M4 3H17L20 6V21H4ZM8 8H15M8 12H16M8 16H13",
  calendar: "M4 5H20V21H4ZM8 2V8M16 2V8M4 11H20",
  plus: "M12 4V20M4 12H20",
  arrow: "M5 12H19M13 6 19 12 13 18",
  back: "M15 5 8 12 15 19",
  check: "M5 12 10 17 19 7",
  mic: "M9 5A3 3 0 0 1 15 5V12A3 3 0 0 1 9 12ZM5 11V12A7 7 0 0 0 19 12V11M12 19V23",
  save: "M6 3H18V22L12 18 6 22Z",
  menu: "M4 7H20M4 12H16M4 17H20",
  doc: "M6 3H14L19 8V21H6ZM14 3V8H19M9 13H16M9 17H14",
  send: "M12 19V5M6 11 12 5 18 11",
  stop: "M7 7H17V17H7Z",
  box: "M3 7.5 12 3 21 7.5V16.5L12 21 3 16.5ZM3 7.5 12 12 21 7.5M12 12V21",
} as const;

// 할 일 설정 시트 아이콘 (선 2)
const SETTING = {
  tomorrow: "M5 12H19M13 6L19 12L13 18",
  reschedule: "M16 5H9A5 5 0 0 0 9 15H19M14 10L19 15L14 20",
  archive: "M4 4H20V8H4ZM6 8V20H18V8M10 12H14",
  routine: "M19 8A8 8 0 1 0 20 12M8 11L12 15L20 5",
  clock: "M20 12A8 8 0 1 1 4 12A8 8 0 1 1 20 12ZM12 7V12H16",
  timer: "M19 13A7 7 0 1 1 5 13A7 7 0 1 1 19 13ZM12 10V13L15 15M9 3H15M12 3V6",
  subtasks: "M4 6H6M10 6H20M4 12H6M10 12H20M4 18H6M10 18H20",
  memo: "M6 3H18V21H6ZM9 8H15M9 12H15M9 16H15",
  info: "M12 5V5.1M12 10V19",
  close: "M6 6L18 18M18 6L6 18",
} as const;

export type IconName = keyof typeof PATHS;
export type SettingIconName = keyof typeof SETTING;

export function Icon({ name, size = 24, className }: { name: IconName; size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill={name === "stop" ? "currentColor" : "none"} stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      <path d={PATHS[name]} />
    </svg>
  );
}

export function SettingIcon({ name, size = 18 }: { name: SettingIconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
      <path d={SETTING[name]} />
    </svg>
  );
}
