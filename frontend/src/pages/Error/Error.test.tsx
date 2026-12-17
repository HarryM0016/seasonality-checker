import { describe, test, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import {
  createMemoryRouter,
  RouterProvider,
  type RouteObject,
} from "react-router";
import App from "../../components/App/App";
import ErrorPage from "./Error";

function ThrowingRoute(): never {
  throw new Error("Intentional test error");
}

describe("<ErrorPage />", () => {
  test("should render on route that throws", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});

    const routes: RouteObject[] = [
      {
        path: "/",
        element: <App />,
        children: [
          {
            errorElement: <ErrorPage />,
            children: [{ path: "test", element: <ThrowingRoute /> }],
          },
        ],
      },
    ];

    const router = createMemoryRouter(routes, {
      initialEntries: ["/test"],
    });
    render(<RouterProvider router={router} />);

    const header = screen.getByRole("banner");
    const heading = screen.getByRole("heading", { name: "Error" });
    const errorMessage = screen.getByText("Intentional test error");

    expect(header).toBeInTheDocument();
    expect(heading).toBeInTheDocument();
    expect(errorMessage).toBeInTheDocument();
  });
});
