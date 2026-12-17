import { describe, test, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { createMemoryRouter, RouterProvider } from "react-router";
import { routes } from "../../routes";
import userEvent from "@testing-library/user-event";

describe("<NotFound />", () => {
  test("should render on unknown route", () => {
    const router = createMemoryRouter(routes, {
      initialEntries: ["/does-not-exist"],
    });
    render(<RouterProvider router={router} />);

    const header = screen.getByRole("banner");
    const notFoundMessage = screen.getByText("404 Not Found");
    const goBack = screen.getByRole("link", { name: /Go back/i });

    expect(header).toBeInTheDocument();
    expect(notFoundMessage).toBeInTheDocument();
    expect(goBack).toBeInTheDocument();
  });

  test("should redirect to home", async () => {
    const user = userEvent.setup();
    const router = createMemoryRouter(routes, {
      initialEntries: ["/does-not-exist"],
    });
    render(<RouterProvider router={router} />);

    const goBack = screen.getByRole("link", { name: /Go back/i });
    await user.click(goBack);

    expect(router.state.location.pathname).toBe("/");
    expect(screen.getByText("Home")).toBeInTheDocument();
  });
});
