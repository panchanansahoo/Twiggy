import Link from "next/link";
export function Logo() {
  return (
    <Link href="/" aria-label="Twiggy home" className="brand">
      <svg
        width="42"
        height="42"
        viewBox="0 0 44 44"
        fill="currentColor"
        aria-hidden
      >
        <path d="M2 20c0-1.3 1-2.4 2.4-2.4h35.2c1.4 0 2.4 1.2 2.3 2.6C41 32 33.2 40 22 40S3 32 2 20Z" />
        <path
          d="M13 24q9 12 18 0"
          fill="none"
          stroke="white"
          strokeLinecap="round"
          strokeWidth="3.3"
        />
        <path d="M20.5 1c2.1 6 2.8 6.8 8.7 8.5-5.8 1.8-6.7 2.4-8.7 8.5-1.9-6.1-2.8-6.7-8.6-8.5C17.9 7.8 18.5 7 20.5 1ZM33 2l1.5 3.6L38 7l-3.5 1.4L33 12l-1.5-3.6L28 7l3.5-1.4Z" />
        <circle cx="8" cy="12" r="2.3" />
      </svg>
      Twiggy
    </Link>
  );
}
export function Spark({ size = 23 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 28 28"
      fill="currentColor"
      aria-hidden
    >
      <path d="M11.8 3c1.7 7.4 3.5 9.4 10.8 11.2-7.3 2-9.1 4-10.8 11.3C10 18.2 8 16.1 1 14.2 8.2 12.3 10 10.3 11.8 3Z" />
      <path d="M22 0c.9 4 2 5.1 6 6-4 .9-5.1 2-6 6-.9-4-2-5.1-6-6 4-.9 5.1-2 6-6ZM22 19l1.4 3.5L27 24l-3.6 1.3L22 29l-1.4-3.7L17 24l3.6-1.5Z" />
    </svg>
  );
}
