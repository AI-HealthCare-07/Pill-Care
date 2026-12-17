// 주변 날씨(비·눈·안개·바람)를 3D 배경에 보여 주기 위한 조회. 화면 기능과는 무관한 장식용입니다.
// - 기기 위치(GPS)는 쓰지 않습니다. 위치 권한을 묻지도 않아요. 날씨는 "도시 단위"로만 맞추고,
//   도시는 사용자가 고른 값(기본 서울)입니다. 조회에는 그 도시의 대표 좌표만 Open-Meteo(무료·키 없음)에 보냅니다.
// - 선택한 도시와 결과는 이 기기(localStorage)에만 저장하고, 결과는 30분 동안 다시 쓰며, 실패하면 맑음으로 둡니다.
// - 테스트: 주소 뒤에 ?weather=rain | snow | fog | wind | clear
export const CITIES = [
  { key: "seoul", name: "서울", lat: 37.57, lon: 126.98 }, { key: "incheon", name: "인천", lat: 37.46, lon: 126.71 },
  { key: "suwon", name: "수원", lat: 37.26, lon: 127.03 }, { key: "chuncheon", name: "춘천", lat: 37.88, lon: 127.73 },
  { key: "gangneung", name: "강릉", lat: 37.75, lon: 128.88 }, { key: "daejeon", name: "대전", lat: 36.35, lon: 127.38 },
  { key: "sejong", name: "세종", lat: 36.48, lon: 127.29 }, { key: "cheongju", name: "청주", lat: 36.64, lon: 127.49 },
  { key: "jeonju", name: "전주", lat: 35.82, lon: 127.15 }, { key: "gwangju", name: "광주", lat: 35.16, lon: 126.85 },
  { key: "daegu", name: "대구", lat: 35.87, lon: 128.6 }, { key: "pohang", name: "포항", lat: 36.02, lon: 129.34 },
  { key: "ulsan", name: "울산", lat: 35.54, lon: 129.31 }, { key: "busan", name: "부산", lat: 35.18, lon: 129.08 },
  { key: "changwon", name: "창원", lat: 35.23, lon: 128.68 }, { key: "jeju", name: "제주", lat: 33.5, lon: 126.53 },
];
const CITY_KEY = "pc-city";
export function getCity() {
  let k = null;
  try { k = localStorage.getItem(CITY_KEY); } catch { /* 무시 */ }
  return CITIES.find((c) => c.key === k) || CITIES[0];
}
export function setCity(key) {
  try { localStorage.setItem(CITY_KEY, key); } catch { /* 무시 */ }
}
const KEY = "pc-v3-wx", TTL = 30 * 60 * 1000;
export const WX_LABEL = { clear: "맑음", rain: "비", snow: "눈", fog: "안개", wind: "바람" };

function kindOf(code, wind) {
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "snow";
  if ((code >= 51 && code <= 67) || (code >= 80 && code <= 82) || code >= 95) return "rain";
  if (code === 45 || code === 48) return "fog";
  if (wind >= 8) return "wind"; // 초속 8m 이상
  return "clear";
}

export async function loadWeather() {
  const forced = new URLSearchParams(location.search).get("weather");
  if (forced) return WX_LABEL[forced] ? forced : "clear";
  const city = getCity();
  try { const c = JSON.parse(localStorage.getItem(KEY) || "null"); if (c && c.city === city.key && Date.now() - c.t < TTL) return c.kind; } catch { /* 무시 */ }
  try {
    const r = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${city.lat}&longitude=${city.lon}&current=weather_code,wind_speed_10m&wind_speed_unit=ms`);
    const j = (await r.json()).current;
    const kind = kindOf(j.weather_code, j.wind_speed_10m);
    try { localStorage.setItem(KEY, JSON.stringify({ t: Date.now(), kind, city: city.key })); } catch { /* 무시 */ }
    return kind;
  } catch { return "clear"; }
}
