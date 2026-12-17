import { Link } from "react-router";

export default function NotFound() {
  return (
    <div>
      <h2>404 Not Found</h2>
      <p>This page doesn't exist</p>
      <Link to="/">Go back</Link>
    </div>
  );
}
