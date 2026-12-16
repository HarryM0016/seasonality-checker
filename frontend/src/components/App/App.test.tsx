import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { expect, test } from "vitest";
import App from "./App";

test("counter renders correctly", async () => {
  render(<App />);

  const footer = screen.getByRole("contentinfo");

  expect(footer).toHaveTextContent("© 2026 My App");
});
