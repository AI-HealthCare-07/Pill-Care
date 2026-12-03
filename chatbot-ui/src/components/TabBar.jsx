import Icon from "../icons.jsx";

// 목업 하단 탭. 이 화면은 상담만 담당하므로 다른 탭은 비활성.
export default function TabBar() {
  return (
    <nav className="tabbar" aria-label="하단 메뉴">
      <button className="tab" type="button" disabled>
        <Icon name="home" />홈
      </button>
      <button className="tab" type="button" disabled>
        <Icon name="pill" />내 약
      </button>
      <button className="tab scan" type="button" disabled>
        <span className="fab">
          <Icon name="scan" size={26} />
        </span>
        <span className="lbl">스캔</span>
      </button>
      <button className="tab" type="button" aria-current="page">
        <Icon name="chat" />상담
      </button>
      <button className="tab" type="button" disabled>
        <Icon name="user" />내 정보
      </button>
    </nav>
  );
}
