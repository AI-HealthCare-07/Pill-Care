// "아모디핀정5밀리그램(암로디핀캄실산염)" → "아모디핀정5밀리그램"
export function shortName(name = "") {
  return name.replace(/\s*\(.*$/, "").trim() || name;
}

// 팀 주의정보 분류체계(DW-01~04) → 칩 색. DW-04(확인 필요)는 안전하다는 뜻이 아니므로 회색으로만 둔다
const TONES = { "DW-01": "danger", "DW-02": "warn", "DW-03": "warn", "DW-04": "mute" };
export function drivingTone(driving_class) {
  return TONES[driving_class] || "mute";
}
