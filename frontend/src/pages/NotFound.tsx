import { Link } from "react-router";
import { PlainLayout } from "../components/Layout";
import { Brand } from "../components/ui";

export default function NotFound() {
  return (
    <PlainLayout>
      <Brand />
      <h1 className="mt-12 font-serif text-4xl font-semibold">Nothing here</h1>
      <p className="mt-2 text-muted">That page doesn't exist, or it moved.</p>
      <Link to="/today" className="mt-6 inline-block font-semibold text-sage underline">Go to Today</Link>
    </PlainLayout>
  );
}
