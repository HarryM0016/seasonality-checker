import { describe, test, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import NotFound from "./NotFound";

describe("<NotFound />", () => {
  test("should mount", () => {
    render(<NotFound />);

    // const home = screen.getByTestId('Home');
    const home = screen.getByText("Error 404");

    expect(home).toBeInTheDocument();
  });
});
