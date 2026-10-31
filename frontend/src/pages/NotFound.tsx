import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { PageHeader } from "../components/UI";

export function NotFound() {
  return <>
    <PageHeader eyebrow="WORKSPACE / 404" title="Page not found" description="This page is not part of the research workspace." />
    <section className="panel not-found-panel">
      <p>Choose a destination from the navigation, or return to your overview.</p>
      <Link className="button button-secondary" to="/"><ArrowLeft size={15} aria-hidden="true" /> Back to overview</Link>
    </section>
  </>;
}
