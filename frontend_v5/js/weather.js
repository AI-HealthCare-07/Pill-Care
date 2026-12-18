// 주변 날씨(비·눈·안개·바람)를 3D 배경에 보여 주기 위한 조회. 화면 기능과는 무관한 장식용입니다.
// - 기기 위치(GPS)로 "도시 단위"만 맞춥니다. 좌표는 소수 둘째 자리(약 1km)로 줄여 가장 가까운 도시를 고르고,
//   그 도시의 대표 좌표만 Open-Meteo(무료·키 없음)에 보냅니다. 위치 권한을 거절·미지원이면 서울을 씁니다.
// - 도시와 결과는 이 기기(localStorage)에만 저장하고, 결과는 30분 동안 다시 쓰며, 실패하면 맑음으로 둡니다.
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
const CITY_KEY = "pc-city", GPS_KEY = "pc-gps";
let gpsCity = null; // 이번에 GPS로 찾은 도시 (없으면 null)
export const isGps = () => !!gpsCity;
export function getCity() {
  if (gpsCity) return gpsCity;
  let k = null;
  try { k = localStorage.getItem(CITY_KEY); } catch { /* 무시 */ }
  return CITIES.find((c) => c.key === k) || CITIES[0];
}
export function setCity(key) {
  gpsCity = null; // 직접 고르면 그 도시를 우선
  try { localStorage.setItem(CITY_KEY, key); localStorage.setItem(GPS_KEY, "off"); } catch { /* 무시 */ }
}
const nearest = (lat, lon) => {
  const d = (c) => { const x = (c.lon - lon) * Math.cos(lat * Math.PI / 180), y = c.lat - lat; return x * x + y * y; };
  return CITIES.reduce((a, c) => (d(c) < d(a) ? c : a));
};
// GPS 위치 → 가장 가까운 도시. 권한 거절·시간 초과·미지원이면 null.
export function detectCity() {
  try { if (localStorage.getItem(GPS_KEY) === "off") return Promise.resolve(null); } catch { /* 무시 */ }
  if (!navigator.geolocation) return Promise.resolve(null);
  return new Promise((res) => navigator.geolocation.getCurrentPosition(
    (p) => { gpsCity = nearest(Math.round(p.coords.latitude * 100) / 100, Math.round(p.coords.longitude * 100) / 100); res(gpsCity); },
    () => res(null), { timeout: 8000, maximumAge: 30 * 60 * 1000 }));
}
// 다시 GPS를 쓰고 싶을 때
export function useGps() { try { localStorage.removeItem(GPS_KEY); } catch { /* 무시 */ } return detectCity(); }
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
  if (!gpsCity) await detectCity();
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
