import { describe, test, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import Home from "./Home";

describe("<Home />", () => {
  test("should mount", () => {
    render(<Home />);

    // const home = screen.getByTestId('Home');
    const home = screen.getByText("Home");

    expect(home).toBeInTheDocument();
  });
});
