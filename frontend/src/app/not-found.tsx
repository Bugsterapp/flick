import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4">
      <h1 className="text-4xl font-bold">404</h1>
      <p className="text-dark-500">This page could not be found.</p>
      <Link
        href="/"
        className="text-sm font-medium text-dark-700 underline underline-offset-4 hover:text-dark-900"
      >
        Go back home
      </Link>
    </div>
  );
}
