import React from "react";
import { createRoot } from "react-dom/client";

// 새봄 님 v5 디자인(frontend_v5)의 토큰·기본·컴포넌트 스타일을 그대로 쓰고, 챗봇 전용 모양만 styles.css에 둡니다.
import "../../frontend_v5/css/tokens.css";
import "../../frontend_v5/css/base.css";
import "../../frontend_v5/css/components.css";
import "../../frontend_v5/css/v2.css";
import "../../frontend_v5/css/v4.css";
import "../../frontend_v5/css/v5.css";
import ChatPage from "./ChatPage.jsx";
import { bootCabin } from "./cabin.js";
import "./styles.css";

bootCabin();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ChatPage />
  </React.StrictMode>,
);
