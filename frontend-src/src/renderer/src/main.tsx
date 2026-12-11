import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";

const originalConsoleWarn = console.warn;
console.warn = (...args) => {
  if (typeof args[0] === "string" && args[0].includes("onnxruntime")) {
    return;
  }
  originalConsoleWarn.apply(console, args);
};

// Suppress specific console.error messages from @chatscope/chat-ui-kit-react
const originalConsoleError = console.error;
const errorMessagesToIgnore = ["Warning: Failed"];
console.error = (...args: any[]) => {
  if (typeof args[0] === "string") {
    const shouldIgnore = errorMessagesToIgnore.some((msg) =>
      args[0].startsWith(msg),
    );
    if (shouldIgnore) {
      return;
    }
  }
  originalConsoleError.apply(console, args);
};

if (typeof window !== "undefined") {
  (window as any).__XINJI_APP_MOUNTED__ = true;
  const rootEl = document.getElementById("root");
  if (rootEl) {
    createRoot(rootEl).render(<App />);
  }
}
