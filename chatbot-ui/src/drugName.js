// "아모디핀정5밀리그램(암로디핀캄실산염)" → "아모디핀정5밀리그램"
export function shortName(name = "") {
  return name.replace(/\s*\(.*$/, "").trim() || name;
}

// 계기판 4단계(12/17 팀 확정) → 칩 색: 운전 삼가 빨강 / 졸음 주의·집중 주의 노랑(같은 등급) / 주의 없음 녹색.
// 분류가 없는 약은 회색. '주의 없음'은 안전하다는 뜻이 아니라는 고지는 답변에 따로 붙는다 (SAF-002)
const TONES = { "DW-01": "danger", "DW-02": "warn", "DW-03": "warn", "DW-04": "ok" };
export function drivingTone(driving_class) {
  return TONES[driving_class] || "mute";
}
