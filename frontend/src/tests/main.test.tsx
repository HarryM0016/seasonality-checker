import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import App from "../App";

test("counter renders correctly", () => {
  render(<App />);
  const button = screen.getByRole("button");

  fireEvent.click(button);
  expect(button.textContent).toContain("1");
});
