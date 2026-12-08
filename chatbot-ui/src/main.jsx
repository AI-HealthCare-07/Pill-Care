import React from "react";
import { createRoot } from "react-dom/client";

import ChatPage from "./ChatPage.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ChatPage />
  </React.StrictMode>,
);
