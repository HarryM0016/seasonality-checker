import { describe, test, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { createMemoryRouter, RouterProvider } from "react-router";
import { routes } from "../../routes";

describe("<Home />", () => {
  test("should render at '/'", () => {
    const router = createMemoryRouter(routes, {
      initialEntries: ["/"],
    });
    render(<RouterProvider router={router} />);

    const header = screen.getByRole("banner");
    const notFoundMessage = screen.getByText("Home");

    expect(header).toBeInTheDocument();
    expect(notFoundMessage).toBeInTheDocument();
  });
});
