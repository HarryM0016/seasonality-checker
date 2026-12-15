import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom/vitest";
import { expect, test } from "vitest";
import App from "./App";

test("counter renders correctly", async () => {
  const user = userEvent.setup();
  render(<App />);

  const button = screen.getByRole("button", { name: /count is 0/i });
  await user.click(button);

  expect(button).toHaveTextContent("Count is 1");
});
