import Link from "next/link";

// Not a page view (R13): the tracker skips pages marked data-pv-skip; 404s are counted in the request health report.
export default function NotFound() {
  return (
    <div data-pv-skip className="container-page py-20 text-center">
      <h1 className="text-2xl font-bold">404</h1>
      <p className="mt-3"><Link href="/" className="text-brand-700 hover:underline">PRTHub</Link></p>
    </div>
  );
}
