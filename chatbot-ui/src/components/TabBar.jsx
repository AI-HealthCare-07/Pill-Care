import Icon from "../icons.jsx";

// v5 하단 메뉴와 같은 순서·이름. 이 화면은 상담만 담당하므로 다른 메뉴는 비활성.
const TABS = [
  { key: "home", label: "홈", icon: "home" },
  { key: "chat", label: "상담", icon: "chat", current: true },
  { key: "result", label: "처방 결과", icon: "pill", center: true },
  { key: "questions", label: "질문지", icon: "doc" },
  { key: "me", label: "내 정보", icon: "user" },
];

export default function TabBar() {
  return (
    <nav className="tabs" aria-label="하단 메뉴">
      {TABS.map((t) => (
        <button
          key={t.key}
          className={`tab${t.center ? " center" : ""}`}
          type="button"
          disabled={!t.current}
          aria-current={t.current ? "page" : undefined}
        >
          <Icon name={t.icon} size={24} className="ic" />
          {t.label}
        </button>
      ))}
    </nav>
  );
}
