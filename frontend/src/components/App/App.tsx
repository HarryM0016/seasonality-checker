import { Outlet } from "react-router";
import "./App.css";

export default function App() {
  return (
    <div className="app-container">
      <header>
        <h1>Recipe Seasonality Checker</h1>
      </header>

      <main>
        <Outlet />
      </main>

      <footer>© 2026 My App</footer>
    </div>
  );
}
